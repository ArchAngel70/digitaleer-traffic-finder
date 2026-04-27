from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class ComparisonWindow:
    current_start: date
    current_end: date
    baseline_start: date
    baseline_end: date



def annual_window(anchor_date: date) -> ComparisonWindow:
    current_end = anchor_date
    current_start = anchor_date - timedelta(days=364)
    baseline_end = current_start - timedelta(days=1)
    baseline_start = baseline_end - timedelta(days=364)
    return ComparisonWindow(current_start, current_end, baseline_start, baseline_end)



def rolling_90_window(anchor_date: date) -> ComparisonWindow:
    current_end = anchor_date
    current_start = anchor_date - timedelta(days=89)
    baseline_end = current_start - timedelta(days=1)
    baseline_start = baseline_end - timedelta(days=89)
    return ComparisonWindow(current_start, current_end, baseline_start, baseline_end)
