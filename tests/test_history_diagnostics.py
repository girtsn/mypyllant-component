"""Tests for historical verification coverage and alert thresholds."""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from custom_components.mypyllant.history_diagnostics import (
    compare_profile_correlations,
    discrepancy_severity,
    summarize_day,
    summarize_profiles,
    timing_diagnostics,
)
from custom_components.mypyllant.const import CONTROLLERLESS_ENERGY_NAMES


def _rows(day: date, zone: ZoneInfo) -> list[dict]:
    start = datetime.combine(day, time.min, zone).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time.min, zone).astimezone(
        timezone.utc
    )
    hours = int((end - start).total_seconds() / 3600)
    return [
        {"start": (start + timedelta(hours=i)).timestamp(), "sum": i, "state": i}
        for i in range(hours)
    ]


def test_exact_hour_coverage_and_dst():
    zone = ZoneInfo("Europe/Brussels")
    day = date(2026, 10, 25)
    rows = _rows(day, zone)
    result = summarize_day(day, rows, Decimal("24"), zone)
    assert result["status"] == "verified"
    assert result["expected_hours"] == 25
    rows[3] = dict(rows[2])
    result = summarize_day(day, rows, Decimal("24"), zone)
    assert result["status"] == "hourly_missing"
    assert result["missing_hours"] == 1


def test_alert_requires_absolute_and_relative_deviation():
    assert discrepancy_severity(602, 50000, gas=True, monthly=False) == "none"
    assert discrepancy_severity(602, 10000, gas=True, monthly=False) == "warning"
    assert discrepancy_severity(2500, 10000, gas=True, monthly=False) == ("significant")
    assert discrepancy_severity(51, 0, gas=False, monthly=False) == "warning"


def test_profile_aggregates_do_not_cancel_absolute_difference():
    details = {}
    for day, difference in (("2026-11-01", 100), ("2026-11-02", -100)):
        details[day] = {
            name: {
                "date": day,
                "status": "mismatch",
                "recorded_wh": 1000 + difference,
                "reported_wh": 1000,
                "difference_wh": difference,
            }
            for name in CONTROLLERLESS_ENERGY_NAMES.values()
        }
    result = summarize_profiles(details)["Gas Heating"]
    assert result["net_difference_kwh"] == 0
    assert result["absolute_difference_kwh"] == 0.2
    assert result["compared_days"] == 2


def _timing_rows(differences: list[float | None]) -> list[dict]:
    first = date(2026, 1, 1)
    return [
        {
            "date": (first + timedelta(days=index)).isoformat(),
            "difference_wh": value,
            "reported_wh": 10000,
            "recorded_wh": 10000 + value if value is not None else None,
            "status": "mismatch" if value else "verified",
        }
        for index, value in enumerate(differences)
    ]


def test_bounded_offsetting_differences_are_informational():
    rows = _timing_rows([-550, 550, 0, -600, 100, 100, 100, 100, 200])
    result = timing_diagnostics(rows, gas=True)
    assert result["classification"] == "timing_difference"
    assert result["net_to_absolute_ratio"] == 0
    assert result["max_cumulative_kwh"] == 0.6
    assert result["series"][-1]["cumulative_kwh"] == 0
    assert result["series"][0]["rolling_2day_kwh"] is None
    assert result["series"][1]["rolling_2day_kwh"] == 0
    details = {
        row["date"]: {profile: row for profile in CONTROLLERLESS_ENERGY_NAMES.values()}
        for row in rows
    }
    assert summarize_profiles(details)["Gas Hot Water"]["severity"] == "none"
    assert compare_profile_correlations(details)["Gas Heating / Gas Hot Water"] == 1


def test_persistent_drift_even_if_daily_values_are_small():
    rows = _timing_rows([200] * 14 + [-200] * 14)
    result = timing_diagnostics(rows, gas=True)
    assert result["classification"] == "persistent_difference"
    assert result["max_rolling_7day_kwh"] == 1.4
    assert result["net_to_absolute_ratio"] == 0


def test_large_discrepancies_and_incomplete_periods_not_downgraded():
    assert (
        timing_diagnostics(_timing_rows([-2500, 2500, 0, 0, 0, 0, 0]), gas=True)[
            "classification"
        ]
        != "timing_difference"
    )
    result = timing_diagnostics(
        _timing_rows([-550, 550, 0, None, 0, 0, 0, 0]), gas=True
    )
    assert result["classification"] == "incomplete"
    assert result["series"][-1]["rolling_7day_kwh"] is None
    assert result["series"][-1]["cumulative_kwh"] is None
    assert (
        timing_diagnostics(_timing_rows([-550, 550]), gas=True)["classification"]
        != "timing_difference"
    )
