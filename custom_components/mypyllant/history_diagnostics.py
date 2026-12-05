"""Read-only reconciliation of yearly Vaillant reports with hourly Recorder data.

The annual endpoint contains DAILY values, not true historical hourly buckets.
No statistic values, IDs or Energy dashboard configuration are ever modified.
"""

from __future__ import annotations

import asyncio
import csv
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from io import StringIO
import logging
from zoneinfo import ZoneInfo
from typing import Any

from aiohttp import ClientResponseError
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.components.sensor import SensorEntity
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store

from .connectivity_diagnostics import device_info
from .const import CONTROLLERLESS_ENERGY_NAMES, DOMAIN

_LOGGER = logging.getLogger(__name__)

REPORT_COLUMNS = (
    "ConsumedPrimaryEnergy:Heating",
    "ConsumedPrimaryEnergy:DomesticHotWater",
    "ConsumedElectricalEnergy:Heating",
    "ConsumedElectricalEnergy:DomesticHotWater",
)
PROFILE_ORDER = tuple(CONTROLLERLESS_ENERGY_NAMES)
MAX_RANGE_DAYS = 31
MAX_CSV_SIZE = 2_000_000
MAX_SAVED_CHECKS = 60


def parse_annual_report(content: str, year: int) -> dict[date, tuple[Decimal, ...]]:
    """Validate the proven probe CSV format, excluding report identifiers."""
    if not isinstance(content, str) or len(content) > MAX_CSV_SIZE:
        raise ValueError("report_invalid")
    cleaned = "\n".join(
        line
        for line in content.lstrip("\ufeff").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    )
    reader = csv.DictReader(StringIO(cleaned), delimiter=";")
    if reader.fieldnames != ["DateTime", *REPORT_COLUMNS]:
        raise ValueError("report_columns_changed")
    days: dict[date, tuple[Decimal, ...]] = {}
    for row in reader:
        try:
            day = date.fromisoformat(row["DateTime"].strip()[:10])
            values = tuple(Decimal(row[key].strip()) for key in REPORT_COLUMNS)
        except (
            KeyError,
            TypeError,
            AttributeError,
            ValueError,
            InvalidOperation,
        ) as err:
            raise ValueError("report_invalid") from err
        if (
            day.year != year
            or day in days
            or any(not value.is_finite() or value < 0 for value in values)
        ):
            raise ValueError("report_invalid")
        days[day] = values
    if not days:
        raise ValueError("report_empty")
    return days


def summarize_day(
    day: date,
    hourly_rows: list[Any],
    reported_wh: Decimal | None,
    zone: ZoneInfo,
) -> dict:
    """Classify a complete local day, including 23/25-hour DST dates."""
    start = datetime.combine(day, time.min, zone)
    end = datetime.combine(day + timedelta(days=1), time.min, zone)
    start_ts = start.astimezone(timezone.utc).timestamp()
    end_ts = end.astimezone(timezone.utc).timestamp()
    expected = round((end_ts - start_ts) / 3600)
    rows = sorted(
        (row for row in hourly_rows if start_ts <= row["start"] < end_ts),
        key=lambda row: row["start"],
    )
    expected_starts = {start_ts + hour * 3600 for hour in range(expected)}
    actual_starts = {row["start"] for row in rows}
    result: dict[str, Any] = {
        "date": day.isoformat(),
        "expected_hours": expected,
        "recorded_hours": len(rows),
        "difference_wh": None,
        "reported_wh": float(reported_wh) if reported_wh is not None else None,
        "recorded_wh": None,
        "missing_hours": len(expected_starts - actual_starts),
        "unexpected_hours": len(actual_starts - expected_starts),
    }
    if reported_wh is None:
        result["status"] = "report_missing"
    elif len(rows) != expected or actual_starts != expected_starts:
        result["status"] = "hourly_missing"
    elif any(
        previous.get("sum") is None
        or current.get("sum") is None
        or current["sum"] < previous["sum"] - 0.01
        for previous, current in zip(rows, rows[1:])
    ):
        result["status"] = "counter_discontinuity"
    elif not rows or rows[-1].get("state") is None:
        result["status"] = "hourly_state_missing"
    else:
        # The Recorder hourly state is cumulative from local midnight; sum is
        # cumulative across days. Checking sum additionally catches reset bugs.
        first, last = rows[0], rows[-1]
        if (
            first.get("sum") is None
            or first.get("state") is None
            or last.get("sum") is None
            or abs((last["sum"] - first["sum"] + first["state"]) - last["state"]) > 1
        ):
            result["status"] = "counter_discontinuity"
        else:
            diff = Decimal(str(last["state"])) - reported_wh
            result["difference_wh"] = float(diff)
            result["recorded_wh"] = float(last["state"])
            tolerance = max(Decimal("10"), reported_wh * Decimal("0.01"))
            result["status"] = "verified" if abs(diff) <= tolerance else "mismatch"
    return result


def discrepancy_severity(
    difference_wh: float, reported_wh: float, *, gas: bool, monthly: bool
) -> str:
    """Distinguish strict comparison from actionable energy deviations.

    Both absolute and relative limits must be exceeded. A nonzero difference
    against a zero report exceeds the relative threshold automatically.
    """
    if monthly:
        warning, significant = (2000, 10000) if gas else (200, 1000)
        warning_pct, significant_pct = 0.01, 0.03
    else:
        warning, significant = (500, 2000) if gas else (50, 200)
        warning_pct, significant_pct = 0.02, 0.05
    difference = abs(difference_wh)
    if difference > significant and difference > reported_wh * significant_pct:
        return "significant"
    if difference > warning and difference > reported_wh * warning_pct:
        return "warning"
    return "none"


def summarize_profiles(
    details: dict[str, dict[str, dict[str, Any]]],
) -> dict[str, dict[str, Any]]:
    """Aggregate only comparable days; never silently treat missing as zero."""
    totals: dict[str, dict[str, Any]] = {}
    for profile in CONTROLLERLESS_ENERGY_NAMES.values():
        records = [day[profile] for day in details.values()]
        comparable = [row for row in records if row["difference_wh"] is not None]
        recorded = sum(row["recorded_wh"] for row in comparable)
        reported = sum(row["reported_wh"] for row in comparable)
        difference = recorded - reported
        absolute = sum(abs(row["difference_wh"]) for row in comparable)
        severity = "none"
        for row in comparable:
            daily_severity = discrepancy_severity(
                row["difference_wh"],
                row["reported_wh"],
                gas=profile.startswith("Gas"),
                monthly=False,
            )
            if daily_severity == "significant" or (
                daily_severity == "warning" and severity == "none"
            ):
                severity = daily_severity
        aggregate = discrepancy_severity(
            difference, reported, gas=profile.startswith("Gas"), monthly=True
        )
        if aggregate == "significant" or (
            aggregate == "warning" and severity == "none"
        ):
            severity = aggregate
        totals[profile] = {
            "compared_days": len(comparable),
            "total_days": len(records),
            "recorded_kwh": round(recorded / 1000, 3) if comparable else None,
            "reported_kwh": round(reported / 1000, 3) if comparable else None,
            "net_difference_kwh": (round(difference / 1000, 3) if comparable else None),
            "absolute_difference_kwh": (
                round(absolute / 1000, 3) if comparable else None
            ),
            "difference_percent": (
                round(difference / reported * 100, 3) if reported else None
            ),
            "severity": severity,
        }
    return totals


class HistoricalReconciliation:
    """Monthly report retrieval plus manually requested read-only comparison."""

    def __init__(self, hass: HomeAssistant, entry_id: str, system, stats_manager):
        self.hass = hass
        self.entry_id = entry_id
        self.system = system
        self.stats_manager = stats_manager
        self.store: Store[dict] = Store(
            hass, 1, f"mypyllant.history_diagnostics_{entry_id}"
        )
        self.zone = ZoneInfo(hass.config.time_zone or "Europe/Brussels")
        self.cache: dict[str, dict[str, list[str]]] = {}
        self.report_fetches: dict[str, str] = {}
        self.last_checked_month: str | None = None
        self.result: dict = {"status": "not_checked"}
        self.checks: dict[str, dict] = {}
        self.monthly_retry: str | None = None
        self.monthly_error: str | None = None
        self._lock = asyncio.Lock()
        self._unsub: CALLBACK_TYPE | None = None
        self._listeners: set = set()
        self._tasks: set[asyncio.Task] = set()

    async def async_start(self) -> None:
        saved = await self.store.async_load() or {}
        self.cache = saved.get("years", {})
        self.report_fetches = saved.get("fetched", {})
        self.last_checked_month = saved.get("last_checked_month")
        self.result = saved.get("result", {"status": "not_checked"})
        self.checks = saved.get("checks", {})
        self.monthly_retry = saved.get("monthly_retry")
        self.monthly_error = saved.get("monthly_error")
        self._unsub = async_track_time_change(
            self.hass, self._daily_callback, hour=3, minute=17, second=0
        )
        # Catch an installation/restart after the scheduled day, but only
        # once per month, including after restarts.
        if datetime.now(self.zone).day >= 3:
            self._schedule()

    async def async_stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None
        if self._tasks:
            await asyncio.gather(*tuple(self._tasks), return_exceptions=True)

    @callback
    def async_add_listener(self, listener):
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def _notify(self) -> None:
        for listener in tuple(self._listeners):
            listener()

    @callback
    def _daily_callback(self, now: datetime) -> None:
        if now.astimezone(self.zone).day >= 3:
            self._schedule()

    @callback
    def _schedule(self) -> None:
        task = self.hass.async_create_task(self.async_monthly_check())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _save(self) -> None:
        await self.store.async_save(
            {
                "years": self.cache,
                "fetched": self.report_fetches,
                "last_checked_month": self.last_checked_month,
                "result": self.result,
                "checks": self.checks,
                "monthly_retry": self.monthly_retry,
                "monthly_error": self.monthly_error,
            }
        )

    def _single_system(self):
        systems = self.system.data or []
        if len(systems) != 1:
            raise ValueError("requires_one_system")
        return systems[0]

    async def _get_report(self, system, year: int, refresh: bool):
        key = str(year)
        if key in self.cache and not refresh:
            return {
                date.fromisoformat(day): tuple(Decimal(v) for v in values)
                for day, values in self.cache[key].items()
            }
        # Use the authenticated myPyllant client and existing session.
        # Never retry quota/auth failures automatically.
        await self.system._refresh_session()
        reports = [
            report async for report in self.system.api.get_yearly_reports(system, year)
        ]
        if len(reports) != 1:
            raise ValueError("unexpected_report_count")
        values = parse_annual_report(reports[0].file_content, year)
        self.cache[key] = {
            day.isoformat(): [str(value) for value in row]
            for day, row in values.items()
        }
        self.report_fetches[key] = datetime.now(timezone.utc).isoformat()
        await self._save()
        return values

    async def async_reconcile(
        self,
        start: date,
        end: date,
        *,
        refresh_report: bool = False,
    ) -> dict:
        async with self._lock:
            return await self._run(start, end, refresh_report)

    async def _run(self, start: date, end: date, refresh_report: bool) -> dict:
        today = datetime.now(self.zone).date()
        if start > end or end >= today or (end - start).days >= MAX_RANGE_DAYS:
            return {"status": "invalid_range", "statistics_modified": False}
        try:
            system = self._single_system()
            ids = self.stats_manager.profile_statistics()
            if set(ids) != set(PROFILE_ORDER):
                raise ValueError("energy_profiles_not_discovered")

            daily: dict[date, tuple[Decimal, ...]] = {}
            for year in range(start.year, end.year + 1):
                # Only fetch completed years from cache; the current year is
                # refreshed monthly (or on an explicit user request).
                year_values = await self._get_report(system, year, refresh_report)
                daily.update(year_values)

            begin = datetime.combine(start, time.min, self.zone).astimezone(
                timezone.utc
            )
            finish = datetime.combine(
                end + timedelta(days=1), time.min, self.zone
            ).astimezone(timezone.utc)
            rows = await get_instance(self.hass).async_add_executor_job(
                statistics_during_period,
                self.hass,
                begin,
                finish,
                set(ids.values()),
                "hour",
                None,
                {"sum", "state"},
            )
            mismatched: set[str] = set()
            incomplete: set[str] = set()
            verified: set[str] = set()
            total_missing_hours = 0
            largest_diff_wh = 0.0
            date_results: dict[str, dict[str, str]] = {}
            daily_details: dict[str, dict[str, dict[str, Any]]] = {}
            for offset in range((end - start).days + 1):
                day = start + timedelta(days=offset)
                statuses: dict[str, str] = {}
                details: dict[str, dict[str, Any]] = {}
                for index, profile in enumerate(PROFILE_ORDER):
                    source = daily.get(day)
                    compared = summarize_day(
                        day,
                        rows.get(ids[profile], []),
                        source[index] if source is not None else None,
                        self.zone,
                    )
                    label = CONTROLLERLESS_ENERGY_NAMES[profile]
                    statuses[label] = compared["status"]
                    details[label] = compared
                    if compared["status"] == "mismatch":
                        mismatched.add(day.isoformat())
                    elif compared["status"] != "verified":
                        incomplete.add(day.isoformat())
                    total_missing_hours += compared["missing_hours"]
                    if compared["difference_wh"] is not None:
                        largest_diff_wh = max(
                            largest_diff_wh, abs(compared["difference_wh"])
                        )
                if all(value == "verified" for value in statuses.values()):
                    verified.add(day.isoformat())
                date_results[day.isoformat()] = statuses
                daily_details[day.isoformat()] = details

            profile_totals = summarize_profiles(daily_details)
            severities = {row["severity"] for row in profile_totals.values()}
            severity = (
                "significant"
                if "significant" in severities or incomplete
                else "warning"
                if "warning" in severities
                else "minor"
                if mismatched
                else "none"
            )
            state = (
                "incomplete"
                if incomplete
                else "mismatch"
                if severity in {"warning", "significant"}
                else "minor_difference"
                if mismatched
                else "verified"
            )
            self.result = {
                "status": state,
                "severity": severity,
                "strict_status": (
                    "mismatch"
                    if mismatched
                    else "incomplete"
                    if incomplete
                    else "verified"
                ),
                "profile_totals": profile_totals,
                "report_fetched_at": {
                    str(year): self.report_fetches.get(str(year))
                    for year in range(start.year, end.year + 1)
                },
                "daily_details": daily_details,
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "verified_days": len(verified),
                "mismatch_days": len(mismatched),
                "incomplete_days": len(incomplete),
                "missing_hour_rows": total_missing_hours,
                "largest_difference_kwh": round(largest_diff_wh / 1000, 3),
                "last_verified_day": max(verified) if verified else None,
                "checked_report_years": list(range(start.year, end.year + 1)),
                "daily_statuses": date_results,
                "statistics_modified": False,
            }
        except ClientResponseError as err:
            status = getattr(err, "status", 0)
            reason = (
                "rate_limited"
                if status == 429
                else "authentication"
                if status == 401
                else "forbidden_or_quota"
                if status == 403
                else "report_request_failed"
            )
            self.result = {"status": "error", "reason": reason}
        except TimeoutError, OSError:
            self.result = {"status": "error", "reason": "api_unavailable"}
        except ValueError as err:
            # Only known sanitized validation codes, never full API bodies.
            reason = str(err)
            allowed = {
                "requires_one_system",
                "energy_profiles_not_discovered",
                "unexpected_report_count",
                "report_invalid",
                "report_columns_changed",
                "report_empty",
            }
            self.result = {
                "status": "error",
                "reason": reason if reason in allowed else "report_invalid",
            }
        if "daily_details" in self.result:
            self.checks[f"{start.isoformat()}:{end.isoformat()}"] = self.result
            if len(self.checks) > MAX_SAVED_CHECKS:
                oldest = min(
                    self.checks, key=lambda key: self.checks[key]["checked_at"]
                )
                del self.checks[oldest]
        await self._save()
        self._notify()
        return self.result

    async def async_monthly_check(self) -> None:
        now = datetime.now(self.zone)
        if now.day < 3:
            return
        period = now.strftime("%Y-%m")
        async with self._lock:
            if self.last_checked_month == period:
                # A transient failure gets one retry, no earlier than day 7.
                # Auth/permission/quota failures require manual intervention.
                if (
                    now.day < 7
                    or self.monthly_retry == period
                    or self.monthly_error != "api_unavailable"
                ):
                    return
                self.monthly_retry = period
            else:
                self.monthly_error = None
            # Persist the attempt BEFORE making a cloud request so that
            # repeated HA restarts never hammer a rate-limited endpoint.
            self.last_checked_month = period
            await self._save()
            first_this_month = date(now.year, now.month, 1)
            end = first_this_month - timedelta(days=1)
            start = date(end.year, end.month, 1)
            result = await self._run(start, end, refresh_report=True)
            self.monthly_error = result.get("reason")
            await self._save()


class HistoricalQualitySensor(SensorEntity):
    """Read-only diagnostic for the most recent historical comparison."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:chart-timeline-variant"

    def __init__(
        self,
        system_id: str,
        device_uuid: str,
        diagnostics: HistoricalReconciliation,
    ) -> None:
        self.diagnostics = diagnostics
        self._attr_name = "Vaillant Historical Energy Quality"
        self._attr_unique_id = (
            f"{DOMAIN}_{system_id}_{device_uuid}_historical_energy_quality"
        )
        self._attr_device_info = device_info(system_id, device_uuid)

    @property
    def native_value(self) -> str:
        return self.diagnostics.result.get("status", "not_checked")

    @property
    def extra_state_attributes(self) -> dict:
        return {
            key: value
            for key, value in self.diagnostics.result.items()
            if key not in {"status", "statistics_modified", "daily_details"}
        }

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            self.diagnostics.async_add_listener(self.async_write_ha_state)
        )


def create_history_sensors(
    hass: HomeAssistant, entry_id: str
) -> list[HistoricalQualitySensor]:
    entry = hass.data[DOMAIN][entry_id]
    diagnostics: HistoricalReconciliation = entry["historical_diagnostics"]
    return [
        HistoricalQualitySensor(system.id, system.devices[0].device_uuid, diagnostics)
        for system in entry["system_coordinator"].data or []
        if system.devices
    ]
