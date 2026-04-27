from __future__ import annotations

from pydantic import BaseModel


class PropertyOption(BaseModel):
    id: str
    label: str


class DashboardSummary(BaseModel):
    total_pages_with_declines: int
    estimated_total_annual_session_loss: int
    estimated_total_annual_click_loss: int
    long_term_count: int
    recent_count: int
    both_count: int
