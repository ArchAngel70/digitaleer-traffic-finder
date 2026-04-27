from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class MetricComparison(BaseModel):
    current: float
    baseline: float
    change_pct: float | None
    absolute_change: float


class DeclineSummary(BaseModel):
    page_key: str
    first_detected_date: date
    decline_type: str
    diagnosis_label: str
    confidence_label: str
    confidence_score: float
    primary_recommendation: str
    recovery_potential: float
    explanation_summary: str
    contributing_factors: list[str]
    recommended_actions: list[str]
    severity_score: float
    annual_sessions: MetricComparison
    recent_sessions: MetricComparison
    annual_clicks: MetricComparison
    recent_clicks: MetricComparison
    annual_impressions: MetricComparison
    recent_impressions: MetricComparison
    position_change: float | None
