"""Local, administrator-only Vaillant Recorder analysis; no cloud requests."""

from datetime import date, datetime, time, timedelta
import json
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CONTROLLERLESS_ENERGY_NAMES, DOMAIN

PANEL = "vaillant-boiler-monitor"
VERSION = json.loads((Path(__file__).parent / "manifest.json").read_text())["version"]
ASSET = f"/{DOMAIN}/assets/{VERSION}/analysis-panel.js"


def _frontend_ready(hass: HomeAssistant) -> bool:
    """The optional UI must never prevent headless monitoring from starting."""
    return {"frontend", "http", "websocket_api"} <= hass.config.components


async def async_setup_export(hass: HomeAssistant) -> None:
    if not _frontend_ready(hass):
        return
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                ASSET,
                str(Path(__file__).parent / "www" / "analysis-panel.js"),
                cache_headers=False,
            )
        ]
    )
    websocket_api.async_register_command(hass, ws_export)


async def async_register_export_panel(hass: HomeAssistant) -> None:
    if _frontend_ready(hass) and not frontend.async_panel_exists(hass, PANEL):
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL,
            webcomponent_name="vaillant-boiler-monitor-" + VERSION.replace(".", "-"),
            sidebar_title="Vaillant Boiler Monitor",
            sidebar_icon="mdi:water-boiler",
            module_url=ASSET,
            config={"integration_version": VERSION},
            require_admin=True,
        )


def async_remove_export_panel(hass: HomeAssistant) -> None:
    if _frontend_ready(hass) and frontend.async_panel_exists(hass, PANEL):
        frontend.async_remove_panel(hass, PANEL)


def export_bounds(
    first: str, last: str, now: datetime
) -> tuple[datetime, datetime, datetime]:
    """Inclusive civil dates and a capped observed end, preserving DST."""
    start_date, end_date = date.fromisoformat(first), date.fromisoformat(last)
    if (
        start_date > end_date
        or end_date > now.date()
        or (end_date - start_date).days > 1098
    ):
        raise ValueError("Select up to three years of dates, no later than today.")
    start = datetime.combine(start_date, time.min, now.tzinfo)
    end = datetime.combine(end_date + timedelta(days=1), time.min, now.tzinfo)
    observed = min(end, now)
    if observed <= start:
        raise ValueError("No elapsed time in the selected period.")
    return start, end, observed


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/analysis_export",
        vol.Required("start_date"): str,
        vol.Required("end_date"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_export(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    entries = hass.data.get(DOMAIN, {})
    if not entries:
        connection.send_error(msg["id"], "not_ready", "Vaillant is not loaded")
        return
    now = datetime.now(ZoneInfo(hass.config.time_zone))
    try:
        start, end, observed = export_bounds(msg["start_date"], msg["end_date"], now)
    except ValueError as exc:
        connection.send_error(msg["id"], "invalid_dates", str(exc))
        return
    days = (end.date() - start.date()).days
    period = (
        "hour"
        if days <= 31
        else "day"
        if days <= 180
        else "week"
        if days <= 550
        else "month"
    )
    registry = er.async_get(hass)
    entities: dict[str, Any] = {}
    current: dict[str, Any] = {}
    quality: list[dict[str, Any]] = []
    quality_history: list[dict[str, Any]] = []
    measurements: list[str] = []
    totals: list[str] = []
    categorical: list[str] = []
    for entry_id, data in entries.items():
        manager = data.get("hourly_statistics_manager")
        if manager is not None:
            for profile, stat_id in manager.profile_statistics().items():
                entities[stat_id] = {
                    "entity_id": stat_id,
                    "name": CONTROLLERLESS_ENERGY_NAMES.get(profile, "Vaillant energy"),
                    "unit": "kWh",
                    "source": "external_hourly_statistic",
                }
                totals.append(stat_id)
        history = data.get("historical_diagnostics")
        if history is not None:
            quality.append(dict(history.result))
            for check in history.checks.values():
                if (
                    check["start_date"] < end.date().isoformat()
                    and check["end_date"] >= start.date().isoformat()
                ):
                    selected_days = {
                        day: values
                        for day, values in check["daily_details"].items()
                        if start.date().isoformat() <= day < end.date().isoformat()
                    }
                    quality_history.append(
                        {
                            "checked_at": check["checked_at"],
                            "check_start_date": check["start_date"],
                            "check_end_date": check["end_date"],
                            "report_fetched_at": check["report_fetched_at"],
                            "daily_details": selected_days,
                            "check_profile_totals": check.get("profile_totals", {}),
                            "check_profile_correlations": check.get(
                                "profile_correlations", {}
                            ),
                            "timing_series": {
                                profile: [
                                    point
                                    for point in points
                                    if point["date"] in selected_days
                                ]
                                for profile, points in check.get(
                                    "timing_series", {}
                                ).items()
                            },
                        }
                    )
        for entry in er.async_entries_for_config_entry(registry, entry_id):
            entity_id = entry.entity_id
            if entry.disabled_by or not entity_id.startswith(
                ("sensor.", "binary_sensor.")
            ):
                continue
            if any(
                word in entity_id.lower()
                for word in (
                    "password",
                    "token",
                    "serial",
                    "username",
                    "ip_address",
                    "mac_address",
                )
            ):
                continue
            state = hass.states.get(entity_id)
            if state is None:
                continue
            attrs = state.attributes
            state_class = attrs.get("state_class")
            entities[entity_id] = {
                "entity_id": entity_id,
                "name": attrs.get("friendly_name", entity_id),
                "unit": attrs.get("unit_of_measurement"),
                "state_class": state_class,
            }
            current[entity_id] = {
                "state": state.state,
                "last_updated": state.last_updated.isoformat(),
            }
            if "reported_fault_codes" in attrs:
                current[entity_id]["reported_fault_codes"] = attrs[
                    "reported_fault_codes"
                ]
            if state_class == "measurement":
                measurements.append(entity_id)
            elif state_class in ("total", "total_increasing"):
                totals.append(entity_id)
            else:
                categorical.append(entity_id)
    statistics: dict[str, Any] = {}
    errors: list[str] = []
    for ids, types in (
        (measurements, ["mean", "min", "max"]),
        (totals, ["change"]),
    ):
        if not ids:
            continue
        try:
            result = await hass.services.async_call(
                "recorder",
                "get_statistics",
                {
                    "statistic_ids": list(dict.fromkeys(ids)),
                    "start_time": start.isoformat(),
                    "end_time": observed.isoformat(),
                    "period": period,
                    "types": types,
                },
                blocking=True,
                return_response=True,
                context=Context(user_id=connection.user.id),
            )
            if result is not None:
                rows = result.get("statistics", {})
                if isinstance(rows, dict):
                    statistics.update(rows)
        except Exception:
            errors.append("Recorder statistics unavailable for " + ", ".join(ids))
    connection.send_result(
        msg["id"],
        {
            "schema_version": 1,
            "integration": DOMAIN,
            "integration_version": VERSION,
            "exported_at": now.isoformat(),
            "timezone": hass.config.time_zone,
            "period": {
                "start": start.isoformat(),
                "end_exclusive": end.isoformat(),
                "observed_end_exclusive": observed.isoformat(),
                "resolution": period,
            },
            "entities": list(entities.values()),
            "statistics": statistics,
            "current_state": current,
            "categorical_ids": categorical if days <= 31 else [],
            "quality_latest_snapshot": quality,
            "quality_history": quality_history,
            "coverage": {
                "statistic_rows": {
                    entity: len(statistics.get(entity) or [])
                    for entity in measurements + totals
                },
                "errors": errors,
            },
            "limitations": [
                "Existing Recorder statistics only; no cloud requests or backfill.",
                "Vaillant gas energy is a cloud estimate, not a physical meter.",
                "Quality history contains saved comparisons only, not a new check.",
                "Raw state history is limited to 31-day selections and Recorder retention.",
            ],
        },
    )
