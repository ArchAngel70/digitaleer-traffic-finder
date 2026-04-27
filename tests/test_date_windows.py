from datetime import date

from app.utils.date_windows import annual_window, rolling_90_window


def test_annual_window_has_365_day_ranges() -> None:
    window = annual_window(date(2026, 4, 9))
    assert (window.current_end - window.current_start).days == 364
    assert (window.baseline_end - window.baseline_start).days == 364


def test_recent_window_has_90_day_ranges() -> None:
    window = rolling_90_window(date(2026, 4, 9))
    assert (window.current_end - window.current_start).days == 89
    assert (window.baseline_end - window.baseline_start).days == 89
