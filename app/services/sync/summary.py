from __future__ import annotations

from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import DeclineEvent, PageDailyMetric, PropertyConnection, SyncRun
from app.services.decline_detection.engine import deserialize_summary



def dashboard_summary(db: Session, property_connection: PropertyConnection) -> dict:
    events = db.scalars(
        select(DeclineEvent).where(DeclineEvent.property_connection_id == property_connection.id)
    ).all()
    summaries = [deserialize_summary(item.summary_json) for item in events]
    annual_session_loss = sum(max(0.0, s.annual_sessions.baseline - s.annual_sessions.current) for s in summaries)
    annual_click_loss = sum(max(0.0, s.annual_clicks.baseline - s.annual_clicks.current) for s in summaries)
    by_type = defaultdict(int)
    for summary in summaries:
        by_type[summary.decline_type] += 1
    latest_sync = db.scalars(
        select(SyncRun)
        .where(SyncRun.property_connection_id == property_connection.id)
        .order_by(SyncRun.created_at.desc())
        .limit(1)
    ).first()
    return {
        "total_pages": len(summaries),
        "annual_session_loss": round(annual_session_loss, 0),
        "annual_click_loss": round(annual_click_loss, 0),
        "long_term_count": by_type.get("long_term_decline", 0),
        "recent_count": by_type.get("recent_decline", 0),
        "both_count": by_type.get("both", 0),
        "top_pages": summaries[:10],
        "latest_sync": latest_sync,
    }



def sitewide_summary(db: Session, property_connection: PropertyConnection) -> dict:
    metrics = db.scalars(
        select(PageDailyMetric).where(PageDailyMetric.property_connection_id == property_connection.id)
    ).all()
    if not metrics:
        return {}
    from app.services.decline_detection.engine import build_page_summary

    site = build_page_summary("__sitewide__", metrics, max(row.metric_date for row in metrics))
    return site.model_dump()
