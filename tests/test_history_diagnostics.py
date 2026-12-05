"""Tests for historical verification coverage and alert thresholds."""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from custom_components.mypyllant.history_diagnostics import (
    discrepancy_severity,
    summarize_day,
    summarize_profiles,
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
    assert discrepancy_severity(2500, 10000, gas=True, monthly=False) == (
        "significant"
    )
    assert discrepancy_severity(51, 0, gas=False, monthly=False) == "warning"


def test_profile_aggregates_do_not_cancel_absolute_difference():
    details = {}
    for day, difference in (("2026-11-01", 100), ("2026-11-02", -100)):
        details[day] = {
            name: {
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
