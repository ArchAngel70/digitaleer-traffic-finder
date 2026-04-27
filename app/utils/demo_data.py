from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import PageDailyMetric, PropertyConnection



def ensure_demo_metrics(db: Session, property_connection: PropertyConnection) -> None:
    exists = db.query(PageDailyMetric.id).filter(PageDailyMetric.property_connection_id == property_connection.id).first()
    if exists:
        return

    today = date.today()
    pages = [
        ("/blog/seo-audit", 120, 55, 95, 40, 240, 140, Decimal("6.2"), Decimal("9.8")),
        ("/guides/keyword-research", 90, 82, 65, 61, 180, 175, Decimal("4.8"), Decimal("5.4")),
        ("/pricing", 60, 24, 42, 18, 130, 70, Decimal("3.1"), Decimal("7.2")),
    ]
    rows: list[PageDailyMetric] = []
    for index in range(730):
        metric_date = today - timedelta(days=index)
        for page_key, annual_high, annual_low, recent_high, recent_low, imp_high, imp_low, pos_high, pos_low in pages:
            is_recent = index < 90
            is_current_year = index < 365
            sessions = recent_low if is_recent else annual_low if is_current_year else annual_high
            clicks = max(1, int(sessions * 0.7))
            impressions = imp_low if is_current_year else imp_high
            position = pos_low if is_current_year else pos_high
            rows.append(
                PageDailyMetric(
                    property_connection_id=property_connection.id,
                    metric_date=metric_date,
                    page_key=page_key,
                    ga4_sessions=sessions,
                    ga4_page_views=sessions * 2,
                    ga4_engaged_sessions=max(1, int(sessions * 0.8)),
                    gsc_clicks=clicks,
                    gsc_impressions=impressions,
                    gsc_ctr=Decimal(clicks / impressions if impressions else 0).quantize(Decimal("0.0001")),
                    gsc_position=position,
                )
            )
    db.add_all(rows)
    db.commit()
