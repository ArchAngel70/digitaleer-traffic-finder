from __future__ import annotations

from datetime import date, timedelta

from app.utils.date_windows import ComparisonWindow, annual_window, rolling_90_window


ANNUAL_DAYS = 365
ROLLING_DAYS = 90
RECENT_SYNC_DAYS = 14
HISTORICAL_DAYS = 730


def historical_sync_window(reference_date: date) -> tuple[date, date]:
    return reference_date - timedelta(days=HISTORICAL_DAYS - 1), reference_date


def recent_sync_window(reference_date: date) -> tuple[date, date]:
    return reference_date - timedelta(days=RECENT_SYNC_DAYS - 1), reference_date


def annual_comparison_window(reference_date: date) -> ComparisonWindow:
    return annual_window(reference_date)


def rolling_90d_comparison_window(reference_date: date) -> ComparisonWindow:
    return rolling_90_window(reference_date)
