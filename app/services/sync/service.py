from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.decline_event import DeclineEvent
from app.models.google_connection import GoogleConnection
from app.models.page_daily_metric import PageDailyMetric
from app.models.page_query_daily_metric import PageQueryDailyMetric
from app.models.property_connection import PropertyConnection
from app.models.sync_run import SyncRun
from app.services.decline_detection.engine import evaluate_declines
from app.services.decline_detection.windows import historical_sync_window, recent_sync_window
from app.services.google.ga4 import GA4Row, GA4Service
from app.services.google.search_console import SearchConsoleQueryRow, SearchConsoleRow, SearchConsoleService
from app.utils.url_normalization import normalize_page_key


@dataclass
class SyncOutcome:
    sync_run_id: int
    records_processed: int
    decline_count: int


def update_sync_run(
    db: Session,
    sync_run: SyncRun,
    *,
    message: str,
    records_processed: int | None = None,
    status: str | None = None,
) -> None:
    sync_run.message = message
    if records_processed is not None:
        sync_run.records_processed = records_processed
    if status is not None:
        sync_run.status = status
    db.add(sync_run)
    db.commit()
    db.refresh(sync_run)


async def initial_sync(db: Session, property_connection_id: int) -> SyncOutcome:
    return await _run_sync(db, property_connection_id, "initial", *historical_sync_window(date.today()))


async def incremental_sync(db: Session, property_connection_id: int) -> SyncOutcome:
    return await _run_sync(db, property_connection_id, "incremental", *recent_sync_window(date.today()))


async def _run_sync(db: Session, property_connection_id: int, run_type: str, start_date: date, end_date: date) -> SyncOutcome:
    property_connection = db.get(PropertyConnection, property_connection_id)
    if not property_connection:
        raise ValueError(f"Property connection {property_connection_id} was not found.")

    sync_run = SyncRun(property_connection_id=property_connection_id, run_type=run_type, status="running", message=f"Preparing sync for {start_date} to {end_date}")
    db.add(sync_run)
    db.commit()
    db.refresh(sync_run)

    try:
        google_connection = db.get(GoogleConnection, property_connection.google_connection_id)
        if not google_connection:
            raise ValueError("No Google connection attached to property connection.")

        gsc_service = SearchConsoleService(db, google_connection)
        update_sync_run(
            db,
            sync_run,
            message=f"Fetching Search Console page data for {start_date} to {end_date}...",
            records_processed=0,
        )
        gsc_rows = await gsc_service.fetch_page_daily_metrics(
            property_connection.gsc_property_id,
            start_date,
            end_date,
            progress_callback=lambda total_rows, batch_number: update_sync_run(
                db,
                sync_run,
                message=(
                    f"Fetching Search Console page data for {start_date} to {end_date}... "
                    f"{total_rows:,} rows loaded across {batch_number:,} batch"
                    f"{'' if batch_number == 1 else 'es'}."
                ),
                records_processed=total_rows,
            ),
        )
        update_sync_run(
            db,
            sync_run,
            message=f"Fetched {len(gsc_rows):,} Search Console page rows. Fetching query-level Search Console data...",
            records_processed=len(gsc_rows),
        )
        gsc_query_rows = await gsc_service.fetch_page_query_daily_metrics(
            property_connection.gsc_property_id,
            start_date,
            end_date,
            progress_callback=lambda total_rows, batch_number: update_sync_run(
                db,
                sync_run,
                message=(
                    "Fetching query-level Search Console data... "
                    f"{total_rows:,} rows loaded across {batch_number:,} batch"
                    f"{'' if batch_number == 1 else 'es'}."
                ),
                records_processed=len(gsc_rows) + total_rows,
            ),
        )
        update_sync_run(
            db,
            sync_run,
            message=f"Fetched {len(gsc_query_rows):,} Search Console query rows. Fetching GA4 landing page data...",
            records_processed=len(gsc_rows) + len(gsc_query_rows),
        )
        ga4_rows = await GA4Service(db, google_connection).fetch_page_daily_metrics(property_connection.ga4_property_id, start_date, end_date)
        update_sync_run(
            db,
            sync_run,
            message=f"Fetched {len(ga4_rows):,} GA4 rows. Saving page-level metrics...",
            records_processed=len(gsc_rows) + len(gsc_query_rows) + len(ga4_rows),
        )
        page_metric_rows = upsert_metrics(db, property_connection_id, gsc_rows, ga4_rows, start_date, end_date)
        update_sync_run(
            db,
            sync_run,
            message=f"Saved {page_metric_rows:,} page-day records. Saving query-level metrics...",
            records_processed=page_metric_rows,
        )
        query_metric_rows = upsert_query_metrics(db, property_connection_id, gsc_query_rows, start_date, end_date)
        update_sync_run(
            db,
            sync_run,
            message=f"Saved {query_metric_rows:,} query-day records. Computing decline events...",
            records_processed=page_metric_rows + query_metric_rows,
        )
        records_processed = page_metric_rows + query_metric_rows
        declines = recompute_declines(db, property_connection_id)

        sync_run.status = "completed"
        sync_run.finished_at = datetime.now(timezone.utc)
        sync_run.records_processed = records_processed
        sync_run.message = (
            f"Loaded {page_metric_rows:,} page rows and {query_metric_rows:,} query rows, "
            f"then computed {len(declines):,} declines."
        )
        db.add(sync_run)
        db.commit()
        return SyncOutcome(sync_run.id, records_processed, len(declines))
    except Exception as exc:
        sync_run.status = "failed"
        sync_run.finished_at = datetime.now(timezone.utc)
        sync_run.error = str(exc)
        db.add(sync_run)
        db.commit()
        raise


def upsert_metrics(
    db: Session,
    property_connection_id: int,
    gsc_rows: list[SearchConsoleRow],
    ga4_rows: list[GA4Row],
    start_date: date,
    end_date: date,
) -> int:
    existing = db.scalars(
        select(PageDailyMetric).where(
            PageDailyMetric.property_connection_id == property_connection_id,
            PageDailyMetric.metric_date >= start_date,
            PageDailyMetric.metric_date <= end_date,
        )
    ).all()
    by_key = {(row.metric_date, row.page_key): row for row in existing}

    merged: dict[tuple[date, str], dict[str, int | Decimal | None | str]] = defaultdict(
        lambda: {
            "source_page_url": None,
            "ga4_sessions": 0,
            "ga4_page_views": 0,
            "ga4_engaged_sessions": 0,
            "gsc_clicks": 0,
            "gsc_impressions": 0,
            "gsc_ctr": None,
            "gsc_position": None,
        }
    )

    for row in gsc_rows:
        page_key = normalize_page_key(row.page_url)
        bucket = merged[(row.metric_date, page_key)]
        bucket["source_page_url"] = row.page_url
        bucket["gsc_clicks"] = int(bucket["gsc_clicks"]) + row.clicks
        bucket["gsc_impressions"] = int(bucket["gsc_impressions"]) + row.impressions
        bucket["gsc_ctr"] = row.ctr
        bucket["gsc_position"] = row.position

    for row in ga4_rows:
        page_key = normalize_page_key(row.landing_page)
        bucket = merged[(row.metric_date, page_key)]
        bucket["ga4_sessions"] = int(bucket["ga4_sessions"]) + row.sessions
        bucket["ga4_page_views"] = int(bucket["ga4_page_views"]) + row.page_views
        bucket["ga4_engaged_sessions"] = int(bucket["ga4_engaged_sessions"]) + row.engaged_sessions
        bucket["source_page_url"] = bucket["source_page_url"] or page_key

    touched_rows = 0
    for (metric_date, page_key), payload in merged.items():
        row = by_key.get((metric_date, page_key))
        if not row:
            row = PageDailyMetric(property_connection_id=property_connection_id, metric_date=metric_date, page_key=page_key)
            db.add(row)
        row.source_page_url = str(payload["source_page_url"]) if payload["source_page_url"] else row.source_page_url
        row.ga4_sessions = int(payload["ga4_sessions"])
        row.ga4_page_views = int(payload["ga4_page_views"])
        row.ga4_engaged_sessions = int(payload["ga4_engaged_sessions"])
        row.gsc_clicks = int(payload["gsc_clicks"])
        row.gsc_impressions = int(payload["gsc_impressions"])
        row.gsc_ctr = payload["gsc_ctr"]
        row.gsc_position = payload["gsc_position"]
        touched_rows += 1

    db.commit()
    return touched_rows


def recompute_declines(db: Session, property_connection_id: int) -> list[DeclineEvent]:
    metrics = db.scalars(select(PageDailyMetric).where(PageDailyMetric.property_connection_id == property_connection_id)).all()
    evaluated = evaluate_declines(metrics, date.today())
    existing = {
        event.page_key: event
        for event in db.scalars(select(DeclineEvent).where(DeclineEvent.property_connection_id == property_connection_id)).all()
    }
    keep_pages = {record.page_key for record in evaluated}
    if existing:
        db.execute(delete(DeclineEvent).where(DeclineEvent.property_connection_id == property_connection_id, DeclineEvent.page_key.not_in(keep_pages)))

    saved: list[DeclineEvent] = []
    for record in evaluated:
        row = existing.get(record.page_key)
        if not row:
            row = DeclineEvent(property_connection_id=property_connection_id, page_key=record.page_key, first_detected_at=record.first_detected_at)
            db.add(row)
        row.last_evaluated_at = record.last_evaluated_at
        row.decline_type = record.decline_type
        row.diagnosis_label = record.diagnosis_label
        row.severity_score = record.severity_score
        row.annual_sessions_current = record.annual_sessions_current
        row.annual_sessions_baseline = record.annual_sessions_baseline
        row.annual_session_change_pct = record.annual_session_change_pct
        row.ninety_day_sessions_current = record.ninety_day_sessions_current
        row.ninety_day_sessions_baseline = record.ninety_day_sessions_baseline
        row.ninety_day_session_change_pct = record.ninety_day_session_change_pct
        row.annual_clicks_current = record.annual_clicks_current
        row.annual_clicks_baseline = record.annual_clicks_baseline
        row.annual_click_change_pct = record.annual_click_change_pct
        row.ninety_day_clicks_current = record.ninety_day_clicks_current
        row.ninety_day_clicks_baseline = record.ninety_day_clicks_baseline
        row.ninety_day_click_change_pct = record.ninety_day_click_change_pct
        row.annual_impressions_current = record.annual_impressions_current
        row.annual_impressions_baseline = record.annual_impressions_baseline
        row.ninety_day_impressions_current = record.ninety_day_impressions_current
        row.ninety_day_impressions_baseline = record.ninety_day_impressions_baseline
        row.avg_position_current = record.avg_position_current
        row.avg_position_baseline = record.avg_position_baseline
        row.avg_position_delta = record.avg_position_delta
        saved.append(row)

    db.commit()
    return saved


def upsert_query_metrics(
    db: Session,
    property_connection_id: int,
    query_rows: list[SearchConsoleQueryRow],
    start_date: date,
    end_date: date,
) -> int:
    db.execute(
        delete(PageQueryDailyMetric).where(
            PageQueryDailyMetric.property_connection_id == property_connection_id,
            PageQueryDailyMetric.metric_date >= start_date,
            PageQueryDailyMetric.metric_date <= end_date,
        )
    )

    merged: dict[tuple[date, str, str], dict[str, int | Decimal | str | None]] = defaultdict(
        lambda: {
            "gsc_clicks": 0,
            "gsc_impressions": 0,
            "gsc_ctr": None,
            "gsc_position": None,
        }
    )

    for row in query_rows:
        query = row.query.strip()
        if not query:
            continue
        page_key = normalize_page_key(row.page_url)
        bucket = merged[(row.metric_date, page_key, query)]
        bucket["gsc_clicks"] = int(bucket["gsc_clicks"]) + row.clicks
        bucket["gsc_impressions"] = int(bucket["gsc_impressions"]) + row.impressions
        bucket["gsc_ctr"] = row.ctr
        bucket["gsc_position"] = row.position

    for (metric_date, page_key, query), payload in merged.items():
        db.add(
            PageQueryDailyMetric(
                property_connection_id=property_connection_id,
                metric_date=metric_date,
                page_key=page_key,
                query=query,
                gsc_clicks=int(payload["gsc_clicks"]),
                gsc_impressions=int(payload["gsc_impressions"]),
                gsc_ctr=payload["gsc_ctr"],
                gsc_position=payload["gsc_position"],
            )
        )

    db.commit()
    return len(merged)
