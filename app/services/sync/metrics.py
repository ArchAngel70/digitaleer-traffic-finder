from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PageDailyMetric, PropertyConnection
from app.utils.url_normalization import normalize_page_key



def _gsc_ctr(clicks: int, impressions: int, ctr: float | None) -> Decimal | None:
    if ctr is not None:
        return Decimal(str(ctr)).quantize(Decimal("0.0001"))
    if impressions <= 0:
        return None
    return Decimal(clicks / impressions).quantize(Decimal("0.0001"))



def upsert_page_metrics(
    db: Session,
    property_connection: PropertyConnection,
    gsc_rows: list[dict],
    ga4_rows: list[dict],
) -> int:
    merged: dict[tuple[datetime.date, str], dict] = {}

    for row in gsc_rows:
        page_url, metric_date = row["keys"]
        page_key = normalize_page_key(page_url)
        key = (datetime.strptime(metric_date, "%Y-%m-%d").date(), page_key)
        bucket = merged.setdefault(key, {})
        bucket.update(
            {
                "gsc_clicks": int(float(row.get("clicks", 0))),
                "gsc_impressions": int(float(row.get("impressions", 0))),
                "gsc_ctr": _gsc_ctr(int(float(row.get("clicks", 0))), int(float(row.get("impressions", 0))), row.get("ctr")),
                "gsc_position": Decimal(str(row.get("position", 0))).quantize(Decimal("0.0001")) if row.get("position") is not None else None,
            }
        )

    for row in ga4_rows:
        dimensions = row.get("dimensionValues", [])
        metrics = row.get("metricValues", [])
        metric_date = datetime.strptime(dimensions[0]["value"], "%Y%m%d").date()
        page_key = normalize_page_key(dimensions[1]["value"])
        key = (metric_date, page_key)
        bucket = merged.setdefault(key, {})
        bucket.update(
            {
                "ga4_sessions": int(metrics[0]["value"]),
                "ga4_page_views": int(metrics[1]["value"]),
                "ga4_engaged_sessions": int(metrics[2]["value"]),
            }
        )

    if not merged:
        return 0

    dates = [metric_date for metric_date, _ in merged]
    existing = db.scalars(
        select(PageDailyMetric).where(
            PageDailyMetric.property_connection_id == property_connection.id,
            PageDailyMetric.metric_date >= min(dates),
            PageDailyMetric.metric_date <= max(dates),
        )
    ).all()
    existing_map = {(row.metric_date, row.page_key): row for row in existing}

    for (metric_date, page_key), payload in merged.items():
        row = existing_map.get((metric_date, page_key))
        if row is None:
            row = PageDailyMetric(
                property_connection_id=property_connection.id,
                metric_date=metric_date,
                page_key=page_key,
            )
            db.add(row)
        row.ga4_sessions = payload.get("ga4_sessions", row.ga4_sessions or 0)
        row.ga4_page_views = payload.get("ga4_page_views", row.ga4_page_views or 0)
        row.ga4_engaged_sessions = payload.get("ga4_engaged_sessions", row.ga4_engaged_sessions or 0)
        row.gsc_clicks = payload.get("gsc_clicks", row.gsc_clicks or 0)
        row.gsc_impressions = payload.get("gsc_impressions", row.gsc_impressions or 0)
        row.gsc_ctr = payload.get("gsc_ctr", row.gsc_ctr)
        row.gsc_position = payload.get("gsc_position", row.gsc_position)

    db.commit()
    return len(merged)
