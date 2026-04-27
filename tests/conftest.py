from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.models.page_daily_metric import PageDailyMetric


@pytest.fixture
def make_page_rows():
    def _make(
        page_key: str = "/page",
        baseline_sessions: int = 100,
        current_sessions: int = 70,
        baseline_clicks: int = 80,
        current_clicks: int = 50,
        baseline_impressions: int = 160,
        current_impressions: int = 120,
        baseline_position: Decimal = Decimal("3.0"),
        current_position: Decimal = Decimal("4.0"),
    ) -> list[PageDailyMetric]:
        today = date(2026, 4, 9)
        rows: list[PageDailyMetric] = []
        for offset in range(730):
            metric_date = today - timedelta(days=offset)
            in_current_year = offset < 365
            in_recent = offset < 90
            sessions = current_sessions if in_current_year else baseline_sessions
            clicks = current_clicks if in_current_year else baseline_clicks
            impressions = current_impressions if in_current_year else baseline_impressions
            position = current_position if in_current_year else baseline_position
            if in_recent:
                sessions = min(current_sessions, max(1, current_sessions - 10))
            rows.append(
                PageDailyMetric(
                    property_connection_id=1,
                    metric_date=metric_date,
                    page_key=page_key,
                    ga4_sessions=sessions,
                    ga4_page_views=sessions * 2,
                    ga4_engaged_sessions=sessions,
                    gsc_clicks=clicks,
                    gsc_impressions=impressions,
                    gsc_ctr=Decimal(clicks / impressions).quantize(Decimal("0.0001")),
                    gsc_position=position,
                )
            )
        return rows

    return _make
