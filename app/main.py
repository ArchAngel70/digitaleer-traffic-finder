from __future__ import annotations

from collections import defaultdict
from contextlib import asynccontextmanager
import csv
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from io import StringIO
from pathlib import Path
from statistics import mean
from urllib.parse import quote_plus, unquote

from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.db.base import Base
from app.db.session import SessionLocal, engine, get_db
from app.models.change_annotation import ChangeAnnotation
from app.models.decline_event import DeclineEvent
from app.models.google_connection import GoogleConnection
from app.models.page_daily_metric import PageDailyMetric
from app.models.page_query_daily_metric import PageQueryDailyMetric
from app.models.property_connection import PropertyConnection
from app.models.saved_view import SavedView
from app.models.sync_run import SyncRun
from app.models.user import User
from app.models.watchlist_item import WatchlistItem
from app.models.workflow_note import WorkflowNote
from app.services.clickup import ClickUpListOption, ClickUpService, ClickUpSyncError, ClickUpUserOption
from app.services.decline_detection.engine import build_page_summary, detect_declines
from app.services.google.ga4 import GA4Service
from app.services.google.oauth import complete_google_oauth, start_google_oauth
from app.services.google.search_console import SearchConsoleService
from app.services.query_analysis.cannibalization import (
    build_cannibalization_records,
    build_page_pair_detail,
    build_page_pair_records,
    build_query_clusters,
    build_query_detail,
)
from app.services.sync.demo_seed import ensure_demo_connection
from app.services.sync.service import incremental_sync, initial_sync, recompute_declines
from app.utils.branding import classify_query_segment, parse_brand_terms
from app.utils.date_windows import annual_window, rolling_90_window

settings = get_settings()
DECISION_STATUS_OPTIONS = [
    "investigate",
    "refresh_content",
    "improve_ctr",
    "consolidate_pages",
    "split_intent",
    "monitor",
    "keep_separate",
]
TASK_STAGE_OPTIONS = ["not_started", "in_progress", "waiting", "done", "wont_fix"]
CHANGE_TYPE_OPTIONS = [
    "content_refresh",
    "title_meta_update",
    "redirect_added",
    "page_merged",
    "internal_links_updated",
    "new_page_published",
]
OPEN_TASK_STAGES = {"not_started", "in_progress", "waiting"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=settings.session_secret)
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def pct_filter(value: Decimal | None) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:.1f}%"


def num_filter(value: int | float | Decimal | None) -> str:
    if value is None:
        return "n/a"
    return f"{int(value):,}"


def share_filter(value: int | float | Decimal | None) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.1f}%"


def decline_type_filter(value: str | None) -> str:
    if not value:
        return ""
    mapping = {
        "long_term_decline": "Long-term decline",
        "recent_decline": "Recent decline",
        "both": "Long-term and recent decline",
        "low_volume": "Low volume",
        "stable": "Stable",
    }
    return mapping.get(value, value.replace("_", " ").title())


def quote_query_filter(value: str | None) -> str:
    if not value:
        return ""
    return quote_plus(value)


def split_terms(value: str | None) -> list[str]:
    if not value:
        return []
    normalized = value.replace("\n", ",")
    return [term.strip().lower() for term in normalized.split(",") if term.strip()]


def query_matches_term_filters(query: str, included_terms: list[str] | None = None, excluded_terms: list[str] | None = None) -> bool:
    normalized_query = query.lower()
    include_match = not included_terms or any(term in normalized_query for term in included_terms)
    exclude_match = bool(excluded_terms) and any(term in normalized_query for term in excluded_terms)
    return include_match and not exclude_match


def get_saved_views(db: Session, user_id: int, property_connection_id: int, report_type: str) -> list[SavedView]:
    return db.scalars(
        select(SavedView)
        .where(
            SavedView.user_id == user_id,
            SavedView.property_connection_id == property_connection_id,
            SavedView.report_type == report_type,
        )
        .order_by(SavedView.name)
    ).all()


def get_watchlist_items(db: Session, user_id: int, property_connection_id: int) -> list[WatchlistItem]:
    return db.scalars(
        select(WatchlistItem).where(
            WatchlistItem.user_id == user_id,
            WatchlistItem.property_connection_id == property_connection_id,
        ).order_by(WatchlistItem.created_at.desc(), WatchlistItem.id.desc())
    ).all()


def get_watchlist_item(
    db: Session,
    user_id: int,
    property_connection_id: int,
    *,
    subject_type: str,
    subject_key: str,
) -> WatchlistItem | None:
    return db.scalar(
        select(WatchlistItem).where(
            WatchlistItem.user_id == user_id,
            WatchlistItem.property_connection_id == property_connection_id,
            WatchlistItem.subject_type == subject_type,
            WatchlistItem.subject_key == subject_key,
        )
    )


def encode_page_pair_key(page_a: str, page_b: str) -> str:
    ordered = sorted((page_a, page_b))
    return f"{ordered[0]}||{ordered[1]}"


def decode_page_pair_key(subject_key: str) -> tuple[str, str]:
    page_a, page_b = subject_key.split("||", 1)
    return page_a, page_b


def get_workflow_note(
    db: Session,
    user_id: int,
    property_connection_id: int,
    *,
    subject_type: str,
    subject_key: str,
) -> WorkflowNote | None:
    return db.scalar(
        select(WorkflowNote).where(
            WorkflowNote.user_id == user_id,
            WorkflowNote.property_connection_id == property_connection_id,
            WorkflowNote.subject_type == subject_type,
            WorkflowNote.subject_key == subject_key,
        )
    )


def get_workflow_notes_map(db: Session, user_id: int, property_connection_id: int) -> dict[tuple[str, str], WorkflowNote]:
    notes = db.scalars(
        select(WorkflowNote).where(
            WorkflowNote.user_id == user_id,
            WorkflowNote.property_connection_id == property_connection_id,
        )
    ).all()
    return {(note.subject_type, note.subject_key): note for note in notes}


def get_change_annotations(
    db: Session,
    user_id: int,
    property_connection_id: int,
    *,
    subject_type: str,
    subject_key: str,
) -> list[ChangeAnnotation]:
    return db.scalars(
        select(ChangeAnnotation).where(
            ChangeAnnotation.user_id == user_id,
            ChangeAnnotation.property_connection_id == property_connection_id,
            ChangeAnnotation.subject_type == subject_type,
            ChangeAnnotation.subject_key == subject_key,
        ).order_by(desc(ChangeAnnotation.effective_date), desc(ChangeAnnotation.id))
    ).all()


def get_brand_terms_for_connection(connection: PropertyConnection) -> list[str]:
    return parse_brand_terms(connection.brand_terms, connection.gsc_property_label, connection.ga4_property_label)


def task_stage_or_default(note: WorkflowNote | None) -> str:
    return note.task_stage if note and note.task_stage else "not_started"


def build_watchlist_entries(db: Session, user_id: int, connection: PropertyConnection) -> list[dict[str, object]]:
    watchlist_items = get_watchlist_items(db, user_id, connection.id)
    if not watchlist_items:
        return []

    notes_map = get_workflow_notes_map(db, user_id, connection.id)
    metrics = db.scalars(
        select(PageDailyMetric).where(PageDailyMetric.property_connection_id == connection.id).order_by(PageDailyMetric.metric_date)
    ).all()
    decline_summaries = detect_declines(metrics) if metrics else []
    decline_map = {summary.page_key: summary for summary in decline_summaries}

    cannibalization_records, _anchor_date = get_cannibalization_records(db, connection.id, lens="recent", limit=None)
    cannibalization_map = {record.query: record for record in cannibalization_records}
    page_pair_records = build_page_pair_records(cannibalization_records)
    page_pair_map = {encode_page_pair_key(pair.page_a, pair.page_b): pair for pair in page_pair_records}

    change_summary = build_sync_change_summary(db, connection)
    new_declines = {item.page_key for item in (change_summary["new_declines"] if change_summary else [])}
    worsened_declines = {item.page_key for item in (change_summary["worsened_declines"] if change_summary else [])}
    resolved_declines = {item.page_key for item in (change_summary["resolved_declines"] if change_summary else [])}
    new_cannibalization = {item.query for item in (change_summary["new_cannibalization"] if change_summary else [])}
    resolved_cannibalization = {item.query for item in (change_summary["resolved_cannibalization"] if change_summary else [])}

    entries: list[dict[str, object]] = []
    for item in watchlist_items:
        note = notes_map.get((item.subject_type, item.subject_key))
        watch_entry: dict[str, object] = {
            "id": item.id,
            "subject_type": item.subject_type,
            "subject_key": item.subject_key,
            "title": item.title,
            "detail_url": item.detail_url,
            "decision_status": note.decision_status if note and note.decision_status else "unreviewed",
            "task_stage": task_stage_or_default(note),
            "note_text": note.note_text if note else None,
            "created_at": item.created_at,
            "send_to_clickup": item.send_to_clickup,
            "clickup_list_id": item.clickup_list_id,
            "clickup_assignee_id": item.clickup_assignee_id,
            "clickup_due_date": item.clickup_due_date.isoformat() if item.clickup_due_date else None,
            "clickup_sync_status": item.clickup_sync_status or "pending",
            "clickup_last_error": item.clickup_last_error,
            "clickup_task_id": item.clickup_task_id,
        }

        if item.subject_type == "page":
            summary = decline_map.get(item.subject_key)
            if item.subject_key in new_declines:
                change_state = "new"
            elif item.subject_key in worsened_declines:
                change_state = "worsening"
            elif item.subject_key in resolved_declines:
                change_state = "resolved"
            elif summary:
                change_state = "active"
            else:
                change_state = "monitoring"

            watch_entry.update(
                {
                    "item_type": "Page decline",
                    "change_state": change_state,
                    "score": round(float(summary.severity_score), 1) if summary else 0.0,
                    "primary_recommendation": summary.primary_recommendation if summary else "Monitor this page.",
                    "summary": summary.explanation_summary if summary else "This watched page is not currently flagged as a decline, but it remains on the watchlist for monitoring.",
                    "meta": [
                        f"Decline type: {decline_type_filter(summary.decline_type)}" if summary else "No current decline flag",
                        f"Confidence: {summary.confidence_label.title()}" if summary else "Confidence: low",
                        (
                            f"Annual session loss: {max(0, int(summary.annual_sessions.baseline - summary.annual_sessions.current)):,}"
                            if summary
                            else "Annual session loss: 0"
                        ),
                        f"Diagnosis: {summary.diagnosis_label}" if summary else "Diagnosis: monitoring only",
                    ],
                }
            )
        elif item.subject_type == "cannibalization_query":
            record = cannibalization_map.get(item.subject_key)
            if item.subject_key in new_cannibalization:
                change_state = "new"
            elif item.subject_key in resolved_cannibalization:
                change_state = "resolved"
            elif record:
                change_state = "active"
            else:
                change_state = "monitoring"

            watch_entry.update(
                {
                    "item_type": "Cannibalization query",
                    "change_state": change_state,
                    "score": round(float(record.risk_score), 1) if record else 0.0,
                    "primary_recommendation": "Consolidate or differentiate competing pages for this query." if record else "Monitor this query.",
                    "summary": (
                        f"{record.page_count} pages are still sharing this query in the recent 90-day lens."
                        if record
                        else "This watched query is not currently a recent cannibalization candidate, but it remains tracked."
                    ),
                    "meta": [
                        f"Competing pages: {record.page_count}" if record else "Competing pages: 0",
                        f"Total clicks: {record.total_clicks:,}" if record else "Total clicks: 0",
                        f"Leading page share: {record.dominant_share_pct:.1f}%" if record else "Leading page share: n/a",
                    ],
                }
            )
        elif item.subject_type == "cannibalization_pair":
            pair = page_pair_map.get(item.subject_key)
            if pair:
                page_a, page_b = decode_page_pair_key(item.subject_key)
                change_state = "active"
                watch_entry.update(
                    {
                        "item_type": "Page pair",
                        "change_state": change_state,
                        "score": round(float(pair.avg_risk_score), 1),
                        "primary_recommendation": "Review whether these pages should merge, redirect, or target separate intent.",
                        "summary": f"{page_a} and {page_b} are still sharing overlapping queries in the recent 90-day lens.",
                        "meta": [
                            f"Shared queries: {pair.shared_query_count}",
                            f"Shared clicks: {pair.shared_clicks:,}",
                            f"Average risk: {pair.avg_risk_score:.1f}",
                        ],
                    }
                )
            else:
                watch_entry.update(
                    {
                        "item_type": "Page pair",
                        "change_state": "resolved",
                        "score": 0.0,
                        "primary_recommendation": "No current action needed.",
                        "summary": "This watched page pair is not currently showing overlap in the recent 90-day cannibalization lens.",
                        "meta": ["Shared queries: 0", "Shared clicks: 0", "Average risk: 0.0"],
                    }
                )

        entries.append(watch_entry)

    def watch_sort_key(entry: dict[str, object]) -> tuple[int, float]:
        order = {"new": 0, "worsening": 1, "active": 2, "monitoring": 3, "resolved": 4}
        return (order.get(str(entry["change_state"]), 5), -float(entry["score"]))

    entries.sort(key=watch_sort_key)
    return entries


templates.env.filters["pct"] = pct_filter
templates.env.filters["num"] = num_filter
templates.env.filters["share"] = share_filter
templates.env.filters["decline_type_label"] = decline_type_filter
templates.env.filters["quote_query"] = quote_query_filter


_cannibalization_cache: dict[tuple[int, str, str], list] = {}


def current_user(request: Request, db: Session) -> User | None:
    user_id = request.session.get("user_id")
    if user_id:
        return db.get(User, user_id)
    if not settings.google_oauth_enabled:
        property_connection = ensure_demo_connection(db)
        request.session["user_id"] = property_connection.user_id
        return db.get(User, property_connection.user_id)
    return None


def require_user(request: Request, db: Session) -> User:
    user = current_user(request, db)
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in first.")
    return user


def sitewide_summary(db: Session, property_connection_id: int) -> dict[str, int]:
    declines = db.scalars(select(DeclineEvent).where(DeclineEvent.property_connection_id == property_connection_id)).all()
    return {
        "total_pages_with_declines": len(declines),
        "estimated_total_annual_session_loss": sum(max(0, d.annual_sessions_baseline - d.annual_sessions_current) for d in declines),
        "estimated_total_annual_click_loss": sum(max(0, d.annual_clicks_baseline - d.annual_clicks_current) for d in declines),
        "long_term_count": sum(1 for d in declines if d.decline_type == "long_term_decline"),
        "recent_count": sum(1 for d in declines if d.decline_type == "recent_decline"),
        "both_count": sum(1 for d in declines if d.decline_type == "both"),
    }


def get_filtered_decline_summaries(
    db: Session,
    connection: PropertyConnection,
    *,
    decline_type: str | None,
    diagnosis: str | None,
    sort: str,
):
    metrics = db.scalars(select(PageDailyMetric).where(PageDailyMetric.property_connection_id == connection.id)).all()
    summaries = detect_declines(metrics) if metrics else []
    if decline_type:
        summaries = [item for item in summaries if item.decline_type == decline_type]
    if diagnosis:
        summaries = [item for item in summaries if item.diagnosis_label == diagnosis]
    if sort == "annual_sessions":
        summaries.sort(key=lambda item: item.annual_sessions.baseline - item.annual_sessions.current, reverse=True)
    elif sort == "annual_clicks":
        summaries.sort(key=lambda item: item.annual_clicks.baseline - item.annual_clicks.current, reverse=True)
    else:
        summaries.sort(key=lambda item: item.severity_score, reverse=True)
    return summaries


async def run_sync_in_background(property_connection_id: int, run_type: str) -> None:
    db = SessionLocal()
    try:
        if run_type == "initial":
            await initial_sync(db, property_connection_id)
        else:
            await incremental_sync(db, property_connection_id)
    finally:
        db.close()


def get_running_sync(db: Session, property_connection_id: int) -> SyncRun | None:
    return db.scalars(
        select(SyncRun)
        .where(SyncRun.property_connection_id == property_connection_id, SyncRun.status == "running")
        .order_by(desc(SyncRun.id))
        .limit(1)
    ).first()


def _sum_query_metric(rows: list[PageQueryDailyMetric], field: str, start_date, end_date) -> int:
    return int(sum(getattr(row, field) or 0 for row in rows if start_date <= row.metric_date <= end_date))


def _avg_query_position(rows: list[PageQueryDailyMetric], start_date, end_date) -> float | None:
    values = [float(row.gsc_position) for row in rows if start_date <= row.metric_date <= end_date and row.gsc_position is not None]
    return mean(values) if values else None


def _pct_change(current: int, comparison: int) -> float | None:
    if comparison <= 0:
        return None
    return ((current - comparison) / comparison) * 100


def get_top_losing_queries(
    db: Session,
    property_connection_id: int,
    page_key: str,
    anchor_date,
    *,
    limit: int | None = 10,
) -> list[dict[str, object]]:
    rows = db.scalars(
        select(PageQueryDailyMetric).where(
            PageQueryDailyMetric.property_connection_id == property_connection_id,
            PageQueryDailyMetric.page_key == page_key,
        )
    ).all()
    if not rows:
        return []

    annual = annual_window(anchor_date)
    recent = rolling_90_window(anchor_date)
    by_query: dict[str, list[PageQueryDailyMetric]] = defaultdict(list)
    for row in rows:
        by_query[row.query].append(row)

    losing_queries: list[dict[str, object]] = []
    for query, query_rows in by_query.items():
        annual_clicks_current = _sum_query_metric(query_rows, "gsc_clicks", annual.current_start, annual.current_end)
        annual_clicks_comparison = _sum_query_metric(query_rows, "gsc_clicks", annual.baseline_start, annual.baseline_end)
        recent_clicks_current = _sum_query_metric(query_rows, "gsc_clicks", recent.current_start, recent.current_end)
        recent_clicks_comparison = _sum_query_metric(query_rows, "gsc_clicks", recent.baseline_start, recent.baseline_end)
        annual_impressions_current = _sum_query_metric(query_rows, "gsc_impressions", annual.current_start, annual.current_end)
        annual_impressions_comparison = _sum_query_metric(query_rows, "gsc_impressions", annual.baseline_start, annual.baseline_end)
        current_position = _avg_query_position(query_rows, annual.current_start, annual.current_end)
        comparison_position = _avg_query_position(query_rows, annual.baseline_start, annual.baseline_end)
        position_delta = None if current_position is None or comparison_position is None else current_position - comparison_position

        annual_loss = annual_clicks_comparison - annual_clicks_current
        recent_loss = recent_clicks_comparison - recent_clicks_current
        if annual_clicks_current == 0 and annual_clicks_comparison == 0 and recent_clicks_current == 0 and recent_clicks_comparison == 0:
            continue
        if annual_loss <= 0 and recent_loss <= 0:
            continue

        losing_queries.append(
            {
                "query": query,
                "annual_clicks_current": annual_clicks_current,
                "annual_clicks_comparison": annual_clicks_comparison,
                "annual_click_change_pct": _pct_change(annual_clicks_current, annual_clicks_comparison),
                "annual_click_loss": annual_loss,
                "recent_clicks_current": recent_clicks_current,
                "recent_clicks_comparison": recent_clicks_comparison,
                "recent_click_change_pct": _pct_change(recent_clicks_current, recent_clicks_comparison),
                "recent_click_loss": recent_loss,
                "annual_impressions_current": annual_impressions_current,
                "annual_impressions_comparison": annual_impressions_comparison,
                "annual_impression_change_pct": _pct_change(annual_impressions_current, annual_impressions_comparison),
                "position_delta": position_delta,
            }
        )

    losing_queries.sort(
        key=lambda item: (
            int(item["annual_click_loss"]),
            int(item["recent_click_loss"]),
            int(item["annual_impressions_comparison"]) - int(item["annual_impressions_current"]),
        ),
        reverse=True,
    )
    if limit is None:
        return losing_queries
    return losing_queries[:limit]


def build_query_opportunity_buckets(
    query_rows: list[dict[str, object]],
    brand_terms: list[str],
) -> dict[str, list[dict[str, object]]]:
    branded = [row for row in query_rows if classify_query_segment(str(row["query"]), brand_terms) == "brand"]
    non_brand = [row for row in query_rows if classify_query_segment(str(row["query"]), brand_terms) == "non_brand"]
    easiest_recovery = sorted(
        [row for row in non_brand if (row["annual_impressions_comparison"] or 0) >= 50 and (row["position_delta"] or 0) > 0],
        key=lambda row: ((row["annual_impressions_comparison"] or 0), -abs(row["position_delta"] or 0)),
        reverse=True,
    )[:5]
    ctr_opportunities = sorted(
        [row for row in query_rows if (row["annual_impression_change_pct"] or 0) > -5 and (row["annual_click_change_pct"] or 0) <= -20],
        key=lambda row: (abs(row["annual_click_change_pct"] or 0), row["annual_click_loss"]),
        reverse=True,
    )[:5]
    position_loss = sorted(
        [row for row in query_rows if row["position_delta"] is not None and row["position_delta"] > 0],
        key=lambda row: (row["position_delta"], row["annual_click_loss"]),
        reverse=True,
    )[:5]
    strongest = sorted(
        [row for row in query_rows if (row["annual_clicks_current"] or 0) > 0],
        key=lambda row: (row["annual_clicks_current"], row["annual_impressions_current"]),
        reverse=True,
    )[:5]
    return {
        "biggest_losses": query_rows[:5],
        "easiest_recovery": easiest_recovery,
        "ctr_opportunities": ctr_opportunities,
        "position_losses": position_loss,
        "still_strong": strongest,
        "brand_losses": branded[:5],
        "non_brand_losses": non_brand[:5],
    }


def build_query_segment_summary(query_rows: list[dict[str, object]], brand_terms: list[str]) -> dict[str, dict[str, float]]:
    summary = {
        "brand": {"queries": 0, "annual_loss": 0.0, "recent_loss": 0.0},
        "non_brand": {"queries": 0, "annual_loss": 0.0, "recent_loss": 0.0},
    }
    for row in query_rows:
        segment = classify_query_segment(str(row["query"]), brand_terms)
        summary[segment]["queries"] += 1
        summary[segment]["annual_loss"] += float(row["annual_click_loss"] or 0)
        summary[segment]["recent_loss"] += float(row["recent_click_loss"] or 0)
    return summary


def build_annotation_impact(rows: list[PageDailyMetric], annotations: list[ChangeAnnotation]) -> dict[str, object] | None:
    if not rows or not annotations:
        return None
    latest = annotations[0]
    before_start = latest.effective_date.fromordinal(latest.effective_date.toordinal() - 28)
    before_end = latest.effective_date.fromordinal(latest.effective_date.toordinal() - 1)
    after_start = latest.effective_date
    after_end = latest.effective_date.fromordinal(latest.effective_date.toordinal() + 27)
    before_sessions = sum(row.ga4_sessions for row in rows if before_start <= row.metric_date <= before_end)
    after_sessions = sum(row.ga4_sessions for row in rows if after_start <= row.metric_date <= after_end)
    before_clicks = sum(row.gsc_clicks for row in rows if before_start <= row.metric_date <= before_end)
    after_clicks = sum(row.gsc_clicks for row in rows if after_start <= row.metric_date <= after_end)
    return {
        "latest_annotation": latest,
        "before_sessions": before_sessions,
        "after_sessions": after_sessions,
        "before_clicks": before_clicks,
        "after_clicks": after_clicks,
        "session_change_pct": _pct_change(after_sessions, before_sessions),
        "click_change_pct": _pct_change(after_clicks, before_clicks),
    }


def get_cannibalization_records(
    db: Session,
    property_connection_id: int,
    *,
    lens: str = "recent",
    limit: int | None = 50,
    included_terms: list[str] | None = None,
    excluded_terms: list[str] | None = None,
):
    anchor_date = db.scalar(
        select(func.max(PageQueryDailyMetric.metric_date)).where(PageQueryDailyMetric.property_connection_id == property_connection_id)
    )
    if not anchor_date:
        return [], None

    window = annual_window(anchor_date) if lens == "annual" else rolling_90_window(anchor_date)
    cache_key = (property_connection_id, lens, anchor_date.isoformat())
    records = _cannibalization_cache.get(cache_key)
    if records is None:
        rows = db.scalars(
            select(PageQueryDailyMetric).where(
                PageQueryDailyMetric.property_connection_id == property_connection_id,
                PageQueryDailyMetric.metric_date >= window.current_start,
                PageQueryDailyMetric.metric_date <= window.current_end,
            )
        ).all()
        records = build_cannibalization_records(rows, anchor_date, lens=lens)
        _cannibalization_cache.clear()
        _cannibalization_cache[cache_key] = records

    filtered_records = [
        record for record in records
        if query_matches_term_filters(record.query, included_terms, excluded_terms)
    ]
    if limit is None:
        return filtered_records, anchor_date
    return filtered_records[:limit], anchor_date


def get_cannibalization_query_detail(
    db: Session,
    property_connection_id: int,
    *,
    query: str,
    lens: str = "recent",
):
    anchor_date = db.scalar(
        select(func.max(PageQueryDailyMetric.metric_date)).where(PageQueryDailyMetric.property_connection_id == property_connection_id)
    )
    if not anchor_date:
        return None
    window = annual_window(anchor_date) if lens == "annual" else rolling_90_window(anchor_date)
    rows = db.scalars(
        select(PageQueryDailyMetric).where(
            PageQueryDailyMetric.property_connection_id == property_connection_id,
            PageQueryDailyMetric.metric_date >= window.current_start,
            PageQueryDailyMetric.metric_date <= window.current_end,
            PageQueryDailyMetric.query == query,
        )
    ).all()
    if not rows:
        return None
    return build_query_detail(rows, anchor_date, query=query, lens=lens)


def infer_business_value(text: str) -> float:
    normalized = text.lower()
    high_intent_terms = ["loan", "service", "pricing", "cost", "near me", "quote", "contact", "apply", "warranty"]
    medium_intent_terms = ["guide", "how", "best", "review", "compare"]
    if any(term in normalized for term in high_intent_terms):
        return 1.25
    if any(term in normalized for term in medium_intent_terms):
        return 1.1
    return 1.0


def infer_effort_level(diagnosis_label: str, decline_type: str) -> str:
    normalized = f"{diagnosis_label} {decline_type}".lower()
    if "analytics mismatch" in normalized:
        return "low"
    if "ctr" in normalized or "recent" in normalized:
        return "medium"
    return "high"


def compute_priority_score(
    *,
    base_score: float,
    confidence_score: float,
    recovery_potential: float,
    business_value: float,
    effort_level: str,
) -> float:
    effort_multiplier = {"low": 1.15, "medium": 1.0, "high": 0.9}.get(effort_level, 1.0)
    return round((base_score * (0.65 + (confidence_score * 0.35)) + (recovery_potential * 0.1)) * business_value * effort_multiplier, 2)


def build_opportunity_items(db: Session, user_id: int, connection: PropertyConnection) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    notes_map = get_workflow_notes_map(db, user_id, connection.id)
    brand_terms = get_brand_terms_for_connection(connection)

    metrics = db.scalars(
        select(PageDailyMetric).where(PageDailyMetric.property_connection_id == connection.id).order_by(PageDailyMetric.metric_date)
    ).all()
    decline_summaries = detect_declines(metrics) if metrics else []
    for summary in decline_summaries:
        note = notes_map.get(("page", summary.page_key))
        annual_session_loss = max(0, int(summary.annual_sessions.baseline - summary.annual_sessions.current))
        annual_click_loss = max(0, int(summary.annual_clicks.baseline - summary.annual_clicks.current))
        business_value = infer_business_value(summary.page_key)
        effort_level = infer_effort_level(summary.diagnosis_label, summary.decline_type)
        priority_score = compute_priority_score(
            base_score=float(summary.severity_score),
            confidence_score=summary.confidence_score,
            recovery_potential=summary.recovery_potential,
            business_value=business_value,
            effort_level=effort_level,
        )
        items.append(
            {
                "item_type": "decline",
                "title": summary.page_key,
                "subtitle": summary.diagnosis_label,
                "score": round(priority_score, 1),
                "status": task_stage_or_default(note),
                "decision_status": note.decision_status if note and note.decision_status else summary.primary_recommendation.lower().replace(" ", "_"),
                "confidence": summary.confidence_label,
                "effort_level": effort_level,
                "business_value": business_value,
                "note_text": note.note_text if note else None,
                "summary": summary.explanation_summary,
                "detail_url": f"/pages{summary.page_key}",
                "stats": [
                    f"Annual session loss: {annual_session_loss:,}",
                    f"Annual click loss: {annual_click_loss:,}",
                    f"Decline type: {decline_type_filter(summary.decline_type)}",
                    f"Primary recommendation: {summary.primary_recommendation}",
                ],
            }
        )

    cannibalization_records, _anchor_date = get_cannibalization_records(db, connection.id, lens="recent", limit=None)
    for record in cannibalization_records:
        note = notes_map.get(("cannibalization_query", record.query))
        business_value = infer_business_value(record.query)
        effort_level = "medium" if record.page_count < 4 else "high"
        priority_score = compute_priority_score(
            base_score=float(record.risk_score),
            confidence_score=0.75,
            recovery_potential=float(record.total_clicks),
            business_value=business_value,
            effort_level=effort_level,
        )
        segment = classify_query_segment(record.query, brand_terms)
        items.append(
            {
                "item_type": "cannibalization",
                "title": record.query,
                "subtitle": f"{record.page_count} pages competing",
                "score": round(priority_score, 1),
                "status": task_stage_or_default(note),
                "decision_status": note.decision_status if note and note.decision_status else "consolidate_pages",
                "confidence": "medium",
                "effort_level": effort_level,
                "business_value": business_value,
                "note_text": note.note_text if note else None,
                "summary": (
                    f"{record.page_count} pages shared {record.total_clicks:,} clicks in the recent 90-day lens. "
                    f"The leading page currently owns {record.dominant_share_pct:.1f}% of those clicks."
                ),
                "detail_url": f"/cannibalization/query?query={quote_plus(record.query)}&lens=recent",
                "stats": [
                    f"Total clicks: {record.total_clicks:,}",
                    f"Leading page share: {record.dominant_share_pct:.1f}%",
                    f"Dominant page: {record.dominant_page}",
                    f"Segment: {segment.replace('_', ' ').title()}",
                ],
            }
        )

    def opportunity_sort_key(item: dict[str, object]) -> tuple[int, float]:
        status_rank = 0 if str(item["status"]) in OPEN_TASK_STAGES else 1
        return (status_rank, -float(item["score"]))

    items.sort(key=opportunity_sort_key)
    return items


def sync_watchlist_item_to_clickup(
    db: Session,
    user_id: int,
    connection: PropertyConnection,
    watch_item: WatchlistItem,
) -> None:
    service = ClickUpService()
    if not service.enabled:
        watch_item.clickup_sync_status = "disabled"
        watch_item.clickup_last_error = None
        db.add(watch_item)
        db.commit()
        return
    if not watch_item.send_to_clickup:
        watch_item.clickup_sync_status = "paused"
        watch_item.clickup_last_error = None
        db.add(watch_item)
        db.commit()
        return
    if not (watch_item.clickup_list_id or service.default_list_id):
        watch_item.clickup_sync_status = "needs_list"
        watch_item.clickup_last_error = None
        db.add(watch_item)
        db.commit()
        return

    entries = build_watchlist_entries(db, user_id, connection)
    entry = next((entry for entry in entries if int(entry["id"]) == watch_item.id), None)
    if not entry:
        return

    try:
        service.sync_watchlist_item(
            watch_item,
            item_type=str(entry["item_type"]),
            summary=str(entry["summary"]),
            change_state=str(entry["change_state"]),
            decision_status=str(entry["decision_status"]),
            meta=[str(item) for item in entry["meta"]],
            note_text=str(entry["note_text"]) if entry["note_text"] else None,
        )
    except ClickUpSyncError as exc:
        service.mark_sync_error(watch_item, exc)

    db.add(watch_item)
    db.commit()


def get_cannibalization_records_for_anchor(
    db: Session,
    property_connection_id: int,
    *,
    lens: str,
    anchor_date: date,
):
    window = annual_window(anchor_date) if lens == "annual" else rolling_90_window(anchor_date)
    rows = db.scalars(
        select(PageQueryDailyMetric).where(
            PageQueryDailyMetric.property_connection_id == property_connection_id,
            PageQueryDailyMetric.metric_date >= window.current_start,
            PageQueryDailyMetric.metric_date <= window.current_end,
        )
    ).all()
    return build_cannibalization_records(rows, anchor_date, lens=lens)


def build_sync_change_summary(db: Session, connection: PropertyConnection) -> dict[str, object] | None:
    completed_syncs = db.scalars(
        select(SyncRun)
        .where(SyncRun.property_connection_id == connection.id, SyncRun.status == "completed")
        .order_by(desc(SyncRun.finished_at), desc(SyncRun.id))
        .limit(2)
    ).all()
    if len(completed_syncs) < 2 or not completed_syncs[0].finished_at or not completed_syncs[1].finished_at:
        return None

    latest_anchor = completed_syncs[0].finished_at.date()
    previous_anchor = completed_syncs[1].finished_at.date()
    page_rows = db.scalars(
        select(PageDailyMetric).where(
            PageDailyMetric.property_connection_id == connection.id,
            PageDailyMetric.metric_date <= latest_anchor,
        )
    ).all()
    latest_declines = detect_declines(page_rows, latest_anchor)
    previous_declines = detect_declines(page_rows, previous_anchor)
    latest_decline_map = {item.page_key: item for item in latest_declines}
    previous_decline_map = {item.page_key: item for item in previous_declines}

    latest_cann = get_cannibalization_records_for_anchor(db, connection.id, lens="recent", anchor_date=latest_anchor)
    previous_cann = get_cannibalization_records_for_anchor(db, connection.id, lens="recent", anchor_date=previous_anchor)
    latest_cann_map = {item.query: item for item in latest_cann}
    previous_cann_map = {item.query: item for item in previous_cann}

    return {
        "latest_sync": completed_syncs[0],
        "previous_sync": completed_syncs[1],
        "new_declines": [latest_decline_map[key] for key in latest_decline_map.keys() - previous_decline_map.keys()][:10],
        "resolved_declines": [previous_decline_map[key] for key in previous_decline_map.keys() - latest_decline_map.keys()][:10],
        "worsened_declines": [
            latest_decline_map[key]
            for key in latest_decline_map.keys() & previous_decline_map.keys()
            if latest_decline_map[key].severity_score > previous_decline_map[key].severity_score
        ][:10],
        "new_cannibalization": [latest_cann_map[key] for key in latest_cann_map.keys() - previous_cann_map.keys()][:10],
        "resolved_cannibalization": [previous_cann_map[key] for key in previous_cann_map.keys() - latest_cann_map.keys()][:10],
    }


@app.get("/")
def home(request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    if not user:
        return RedirectResponse(url="/setup")
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup")
    recompute_declines(db, connection.id)
    return RedirectResponse(url="/dashboard")


@app.get("/robots.txt")
def robots_txt() -> FileResponse:
    return FileResponse(STATIC_DIR / "robots.txt", media_type="text/plain")


@app.get("/favicon.ico")
def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/setup")
async def setup_page(request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    property_connections = db.scalars(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc())).all() if user else []
    connection = property_connections[0] if property_connections else None
    google_connection = db.scalar(select(GoogleConnection).where(GoogleConnection.user_id == user.id)) if user else None
    setup_error = None
    if not settings.google_oauth_enabled:
        sc_properties = [{"id": "sc-domain:demo.example.com", "label": "demo.example.com"}]
        ga4_properties = [{"id": "123456789", "label": "Demo GA4 Property"}]
    elif google_connection:
        try:
            sc_properties = [option.model_dump() for option in await SearchConsoleService(db, google_connection).list_properties()]
            ga4_properties = [option.model_dump() for option in await GA4Service(db, google_connection).list_properties()]
        except Exception as exc:
            sc_properties = []
            ga4_properties = []
            setup_error = str(exc)
    else:
        sc_properties = []
        ga4_properties = []
    return templates.TemplateResponse(
        request,
        "setup.html",
        {
            "user": user,
            "google_enabled": settings.google_oauth_enabled,
            "oauth_ready": settings.google_oauth_enabled,
            "google_connection": google_connection,
            "property_connection": connection,
            "property_connections": property_connections,
            "sc_properties": sc_properties,
            "ga4_properties": ga4_properties,
            "setup_error": setup_error,
            "demo_mode": not settings.google_oauth_enabled,
        },
    )


@app.get("/dashboard")
def dashboard_page(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup")
    metrics = db.scalars(select(PageDailyMetric).where(PageDailyMetric.property_connection_id == connection.id).order_by(PageDailyMetric.metric_date)).all()
    summaries = detect_declines(metrics) if metrics else []
    latest_sync = db.scalars(select(SyncRun).where(SyncRun.property_connection_id == connection.id).order_by(desc(SyncRun.id)).limit(1)).first()
    summary = {
        "total_pages": len(summaries),
        "annual_session_loss": round(sum(max(0.0, s.annual_sessions.baseline - s.annual_sessions.current) for s in summaries), 0),
        "annual_click_loss": round(sum(max(0.0, s.annual_clicks.baseline - s.annual_clicks.current) for s in summaries), 0),
        "long_term_count": sum(1 for s in summaries if s.decline_type == "long_term_decline"),
        "recent_count": sum(1 for s in summaries if s.decline_type == "recent_decline"),
        "both_count": sum(1 for s in summaries if s.decline_type == "both"),
        "top_pages": summaries[:10],
        "latest_sync": latest_sync,
    }
    sitewide = build_page_summary("__sitewide__", metrics, max(row.metric_date for row in metrics)) if metrics else None
    brand_terms = get_brand_terms_for_connection(connection)
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "summary": summary,
            "sitewide": sitewide,
            "connection": connection,
            "brand_terms": brand_terms,
            "notice": request.query_params.get("notice"),
        },
    )


@app.get("/watchlist")
def watchlist_page(
    request: Request,
    item_type: str = Query(default="all"),
    change_state: str = Query(default="all"),
    load_clickup_lists: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup")

    clickup_list_options: list[ClickUpListOption] = []
    clickup_user_options: list[ClickUpUserOption] = []
    items = build_watchlist_entries(db, user.id, connection)
    if settings.clickup_enabled and load_clickup_lists:
        try:
            clickup_service = ClickUpService()
            clickup_list_options = clickup_service.list_options()
            clickup_user_options = clickup_service.list_users()
        except ClickUpSyncError:
            clickup_list_options = []
            clickup_user_options = []
    option_label_map = {option.id: option.label for option in clickup_list_options}
    user_label_map = {option.id: option.label for option in clickup_user_options}
    for item in items:
        item["clickup_list_label"] = option_label_map.get(str(item["clickup_list_id"])) if item["clickup_list_id"] else None
        item["clickup_assignee_label"] = user_label_map.get(str(item["clickup_assignee_id"])) if item["clickup_assignee_id"] else None
    all_change_states = sorted({str(item["change_state"]) for item in items})

    if item_type != "all":
        items = [item for item in items if str(item["subject_type"]) == item_type]
    if change_state != "all":
        items = [item for item in items if str(item["change_state"]) == change_state]

    summary = {
        "total_items": len(items),
        "new_items": sum(1 for item in items if item["change_state"] == "new"),
        "worsening_items": sum(1 for item in items if item["change_state"] == "worsening"),
        "active_items": sum(1 for item in items if item["change_state"] == "active"),
        "resolved_items": sum(1 for item in items if item["change_state"] == "resolved"),
    }

    return templates.TemplateResponse(
        request,
        "watchlist.html",
        {
            "connection": connection,
            "items": items,
            "summary": summary,
            "selected_item_type": item_type,
            "selected_change_state": change_state,
            "change_state_options": all_change_states,
            "clickup_enabled": settings.clickup_enabled,
            "clickup_list_options": clickup_list_options,
            "clickup_user_options": clickup_user_options,
            "clickup_lists_loaded": load_clickup_lists,
        },
    )


@app.get("/opportunities")
def opportunities_page(
    request: Request,
    item_type: str = Query(default="all"),
    status: str = Query(default="open"),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup")

    items = build_opportunity_items(db, user.id, connection)
    all_statuses = sorted({str(item["status"]) for item in items})

    if item_type != "all":
        items = [item for item in items if item["item_type"] == item_type]
    if status == "open":
        items = [item for item in items if str(item["status"]) in OPEN_TASK_STAGES]
    elif status != "all":
        items = [item for item in items if item["status"] == status]

    summary = {
        "total_items": len(items),
        "decline_items": sum(1 for item in items if item["item_type"] == "decline"),
        "cannibalization_items": sum(1 for item in items if item["item_type"] == "cannibalization"),
        "open_items": sum(1 for item in items if str(item["status"]) in OPEN_TASK_STAGES),
    }
    return templates.TemplateResponse(
        request,
        "opportunities.html",
        {
            "connection": connection,
            "items": items,
            "summary": summary,
            "selected_item_type": item_type,
            "selected_status": status,
            "status_options": all_statuses,
        },
    )


@app.get("/weekly-summary")
def weekly_summary_page(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup")

    change_summary = build_sync_change_summary(db, connection)
    queue_items = build_opportunity_items(db, user.id, connection)
    open_items = [item for item in queue_items if str(item["status"]) in OPEN_TASK_STAGES][:10]
    watchlist_items = get_watchlist_items(db, user.id, connection.id)
    clickup_linked = sum(1 for item in watchlist_items if item.clickup_task_id)
    current_cannibalization, anchor_date = get_cannibalization_records(db, connection.id, lens="recent", limit=5)
    brand_terms = get_brand_terms_for_connection(connection)
    brand_cannibalization = sum(1 for item in current_cannibalization if classify_query_segment(item.query, brand_terms) == "brand")
    non_brand_cannibalization = len(current_cannibalization) - brand_cannibalization
    return templates.TemplateResponse(
        request,
        "weekly_summary.html",
        {
            "connection": connection,
            "change_summary": change_summary,
            "open_items": open_items,
            "clickup_linked": clickup_linked,
            "top_cannibalization": current_cannibalization,
            "cannibalization_anchor_date": anchor_date,
            "brand_cannibalization": brand_cannibalization,
            "non_brand_cannibalization": non_brand_cannibalization,
        },
    )


@app.get("/sync-changes")
def sync_changes_page(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup")

    change_summary = build_sync_change_summary(db, connection)
    return templates.TemplateResponse(
        request,
        "sync_changes.html",
        {
            "connection": connection,
            "change_summary": change_summary,
        },
    )


@app.get("/query-clusters")
def query_clusters_page(
    request: Request,
    lens: str = Query(default="recent"),
    include_terms: str = Query(default=""),
    exclude_terms: str = Query(default=""),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup")

    selected_lens = lens if lens in {"recent", "annual"} else "recent"
    records, anchor_date = get_cannibalization_records(
        db,
        connection.id,
        lens=selected_lens,
        limit=None,
        included_terms=split_terms(include_terms),
        excluded_terms=split_terms(exclude_terms),
    )
    clusters = build_query_clusters(records)
    return templates.TemplateResponse(
        request,
        "query_clusters.html",
        {
            "connection": connection,
            "clusters": clusters,
            "selected_lens": selected_lens,
            "include_terms": include_terms,
            "exclude_terms": exclude_terms,
            "anchor_date": anchor_date,
        },
    )


@app.get("/cannibalization/pairs")
def cannibalization_pairs_page(
    request: Request,
    lens: str = Query(default="recent"),
    include_terms: str = Query(default=""),
    exclude_terms: str = Query(default=""),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup")

    selected_lens = lens if lens in {"recent", "annual"} else "recent"
    records, anchor_date = get_cannibalization_records(
        db,
        connection.id,
        lens=selected_lens,
        limit=None,
        included_terms=split_terms(include_terms),
        excluded_terms=split_terms(exclude_terms),
    )
    pairs = build_page_pair_records(records)
    return templates.TemplateResponse(
        request,
        "cannibalization_pairs.html",
        {
            "connection": connection,
            "pairs": pairs,
            "selected_lens": selected_lens,
            "include_terms": include_terms,
            "exclude_terms": exclude_terms,
            "anchor_date": anchor_date,
        },
    )


@app.get("/cannibalization/pairs/detail")
def cannibalization_pair_detail_page(
    request: Request,
    page_a: str = Query(...),
    page_b: str = Query(...),
    lens: str = Query(default="recent"),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup")

    selected_lens = lens if lens in {"recent", "annual"} else "recent"
    records, anchor_date = get_cannibalization_records(db, connection.id, lens=selected_lens, limit=None)
    shared_records = build_page_pair_detail(records, page_a, page_b)
    pair_key = encode_page_pair_key(page_a, page_b)
    watchlist_item = get_watchlist_item(
        db,
        user.id,
        connection.id,
        subject_type="cannibalization_pair",
        subject_key=pair_key,
    )
    return templates.TemplateResponse(
        request,
        "cannibalization_pair_detail.html",
        {
            "connection": connection,
            "page_a": page_a,
            "page_b": page_b,
            "selected_lens": selected_lens,
            "shared_records": shared_records,
            "anchor_date": anchor_date,
            "watchlist_item": watchlist_item,
            "watch_subject_key": pair_key,
        },
    )


@app.get("/declines")
def declines_page(
    request: Request,
    decline_type: str | None = None,
    diagnosis: str | None = None,
    sort: str = "severity_score",
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup")
    summaries = get_filtered_decline_summaries(db, connection, decline_type=decline_type, diagnosis=diagnosis, sort=sort)
    diagnoses = sorted({item.diagnosis_label for item in summaries})
    return templates.TemplateResponse(request, "declines.html", {"summaries": summaries, "diagnoses": diagnoses, "selected_decline_type": decline_type, "selected_diagnosis": diagnosis, "sort": sort})


@app.get("/cannibalization")
def cannibalization_page(
    request: Request,
    lens: str = Query(default="recent"),
    limit: str = Query(default="50"),
    include_terms: str = Query(default=""),
    exclude_terms: str = Query(default=""),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup")

    selected_lens = lens if lens in {"recent", "annual"} else "recent"
    allowed_limits = {"25": 25, "50": 50, "100": 100, "all": None}
    selected_limit = limit if limit in allowed_limits else "50"
    included_term_list = split_terms(include_terms)
    excluded_term_list = split_terms(exclude_terms)
    all_records, anchor_date = get_cannibalization_records(
        db,
        connection.id,
        lens=selected_lens,
        limit=None,
        included_terms=included_term_list,
        excluded_terms=excluded_term_list,
    )
    records = all_records[: allowed_limits[selected_limit]] if allowed_limits[selected_limit] is not None else all_records
    saved_views = get_saved_views(db, user.id, connection.id, "cannibalization")
    return templates.TemplateResponse(
        request,
        "cannibalization.html",
        {
            "connection": connection,
            "records": records,
            "selected_lens": selected_lens,
            "selected_limit": selected_limit,
            "limit_options": ["25", "50", "100", "all"],
            "total_count": len(all_records),
            "anchor_date": anchor_date,
            "include_terms": include_terms,
            "exclude_terms": exclude_terms,
            "saved_views": saved_views,
        },
    )


@app.get("/cannibalization/query")
def cannibalization_query_detail_page(
    request: Request,
    query: str = Query(...),
    lens: str = Query(default="recent"),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup")

    selected_lens = lens if lens in {"recent", "annual"} else "recent"
    detail = get_cannibalization_query_detail(db, connection.id, query=query, lens=selected_lens)
    if not detail:
        raise HTTPException(status_code=404, detail="No cannibalization detail found for that query.")
    workflow_note = get_workflow_note(
        db,
        user.id,
        connection.id,
        subject_type="cannibalization_query",
        subject_key=query,
    )
    watchlist_item = get_watchlist_item(
        db,
        user.id,
        connection.id,
        subject_type="cannibalization_query",
        subject_key=query,
    )
    brand_terms = get_brand_terms_for_connection(connection)

    return templates.TemplateResponse(
        request,
        "cannibalization_detail.html",
        {
            "connection": connection,
            "query": query,
            "selected_lens": selected_lens,
            "detail": detail,
            "workflow_note": workflow_note,
            "watchlist_item": watchlist_item,
            "decision_status_options": DECISION_STATUS_OPTIONS,
            "task_stage_options": TASK_STAGE_OPTIONS,
            "query_segment": classify_query_segment(query, brand_terms),
            "chart_data": json.dumps(
                {
                    "labels": detail.series.labels,
                    "datasets": detail.series.datasets,
                }
            ),
        },
    )


@app.get("/cannibalization/export")
def export_cannibalization_csv(
    request: Request,
    lens: str = Query(default="recent"),
    include_terms: str = Query(default=""),
    exclude_terms: str = Query(default=""),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        raise HTTPException(status_code=404, detail="No property connection found.")

    selected_lens = lens if lens in {"recent", "annual"} else "recent"
    records, _anchor_date = get_cannibalization_records(
        db,
        connection.id,
        lens=selected_lens,
        limit=None,
        included_terms=split_terms(include_terms),
        excluded_terms=split_terms(exclude_terms),
    )
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "query",
            "lens",
            "page_count",
            "total_clicks",
            "total_impressions",
            "dominant_page",
            "dominant_share_pct",
            "risk_score",
            "competing_pages",
        ]
    )
    for item in records:
        writer.writerow(
            [
                item.query,
                item.lens,
                item.page_count,
                item.total_clicks,
                item.total_impressions,
                item.dominant_page,
                round(item.dominant_share_pct, 1),
                item.risk_score,
                " | ".join(f"{page.page_key} ({page.clicks} clicks, {page.share_pct:.1f}% share)" for page in item.pages),
            ]
        )

    filename = f"traffic_finder_cannibalization_{selected_lens}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/cannibalization/saved-views")
def create_saved_cannibalization_view(
    request: Request,
    name: str = Form(...),
    lens: str = Form(...),
    limit_value: str = Form(...),
    include_terms: str = Form(""),
    exclude_terms: str = Form(""),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup", status_code=303)

    clean_name = name.strip()
    if clean_name:
        existing = db.scalar(
            select(SavedView).where(
                SavedView.user_id == user.id,
                SavedView.property_connection_id == connection.id,
                SavedView.report_type == "cannibalization",
                SavedView.name == clean_name,
            )
        )
        if existing:
            existing.lens = lens
            existing.limit_value = limit_value
            existing.include_terms = include_terms
            existing.exclude_terms = exclude_terms
            db.add(existing)
        else:
            db.add(
                SavedView(
                    user_id=user.id,
                    property_connection_id=connection.id,
                    report_type="cannibalization",
                    name=clean_name,
                    lens=lens,
                    include_terms=include_terms,
                    exclude_terms=exclude_terms,
                    limit_value=limit_value,
                )
            )
        db.commit()

    return RedirectResponse(
        url=(
            f"/cannibalization?lens={quote_plus(lens)}&limit={quote_plus(limit_value)}"
            f"&include_terms={quote_plus(include_terms)}&exclude_terms={quote_plus(exclude_terms)}"
        ),
        status_code=303,
    )


@app.post("/cannibalization/saved-views/{saved_view_id}/delete")
def delete_saved_cannibalization_view(saved_view_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    saved_view = db.scalar(select(SavedView).where(SavedView.id == saved_view_id, SavedView.user_id == user.id))
    if saved_view:
        db.delete(saved_view)
        db.commit()
    return RedirectResponse(url="/cannibalization", status_code=303)


@app.post("/watchlist/toggle")
def toggle_watchlist_item(
    request: Request,
    subject_type: str = Form(...),
    subject_key: str = Form(...),
    title: str = Form(...),
    detail_url: str = Form(...),
    redirect_to: str = Form(...),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup", status_code=303)

    existing = get_watchlist_item(
        db,
        user.id,
        connection.id,
        subject_type=subject_type,
        subject_key=subject_key,
    )
    if existing:
        db.delete(existing)
        db.commit()
    else:
        watch_item = WatchlistItem(
            user_id=user.id,
            property_connection_id=connection.id,
            subject_type=subject_type,
            subject_key=subject_key,
            title=title.strip() or subject_key,
            detail_url=detail_url,
        )
        db.add(watch_item)
        db.commit()
        db.refresh(watch_item)
        sync_watchlist_item_to_clickup(db, user.id, connection, watch_item)
    return RedirectResponse(url=redirect_to, status_code=303)


@app.post("/watchlist/{watchlist_item_id}/clickup-toggle")
def toggle_watchlist_clickup_sync(
    watchlist_item_id: int,
    request: Request,
    redirect_to: str = Form(...),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup", status_code=303)

    watch_item = db.scalar(
        select(WatchlistItem).where(
            WatchlistItem.id == watchlist_item_id,
            WatchlistItem.user_id == user.id,
            WatchlistItem.property_connection_id == connection.id,
        )
    )
    if not watch_item:
        return RedirectResponse(url=redirect_to, status_code=303)

    watch_item.send_to_clickup = not watch_item.send_to_clickup
    if not watch_item.send_to_clickup:
        watch_item.clickup_sync_status = "paused"
        watch_item.clickup_last_error = None
        db.add(watch_item)
        db.commit()
    else:
        db.add(watch_item)
        db.commit()
        sync_watchlist_item_to_clickup(db, user.id, connection, watch_item)

    return RedirectResponse(url=redirect_to, status_code=303)


@app.post("/watchlist/{watchlist_item_id}/clickup-sync")
def sync_watchlist_clickup_now(
    watchlist_item_id: int,
    request: Request,
    redirect_to: str = Form(...),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup", status_code=303)

    watch_item = db.scalar(
        select(WatchlistItem).where(
            WatchlistItem.id == watchlist_item_id,
            WatchlistItem.user_id == user.id,
            WatchlistItem.property_connection_id == connection.id,
        )
    )
    if not watch_item:
        return RedirectResponse(url=redirect_to, status_code=303)

    sync_watchlist_item_to_clickup(db, user.id, connection, watch_item)
    return RedirectResponse(url=redirect_to, status_code=303)


@app.post("/watchlist/{watchlist_item_id}/clickup-list")
def update_watchlist_clickup_list(
    watchlist_item_id: int,
    request: Request,
    clickup_list_id: str = Form(""),
    clickup_assignee_id: str = Form(""),
    clickup_due_date: str = Form(""),
    redirect_to: str = Form(...),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup", status_code=303)

    watch_item = db.scalar(
        select(WatchlistItem).where(
            WatchlistItem.id == watchlist_item_id,
            WatchlistItem.user_id == user.id,
            WatchlistItem.property_connection_id == connection.id,
        )
    )
    if not watch_item:
        return RedirectResponse(url=redirect_to, status_code=303)

    watch_item.clickup_list_id = clickup_list_id.strip() or None
    watch_item.clickup_assignee_id = clickup_assignee_id.strip() or None
    parsed_due_date: date | None = None
    if clickup_due_date.strip():
        try:
            parsed_due_date = date.fromisoformat(clickup_due_date.strip())
        except ValueError:
            watch_item.clickup_sync_status = "error"
            watch_item.clickup_last_error = "Due date must use YYYY-MM-DD format."
            db.add(watch_item)
            db.commit()
            return RedirectResponse(url=redirect_to, status_code=303)
    watch_item.clickup_due_date = parsed_due_date
    if watch_item.clickup_sync_status == "error" and watch_item.clickup_last_error == "Due date must use YYYY-MM-DD format.":
        watch_item.clickup_last_error = None
    db.add(watch_item)
    db.commit()
    if watch_item.send_to_clickup and watch_item.clickup_list_id:
        sync_watchlist_item_to_clickup(db, user.id, connection, watch_item)
    return RedirectResponse(url=redirect_to, status_code=303)


@app.post("/workflow-notes")
def upsert_workflow_note(
    request: Request,
    subject_type: str = Form(...),
    subject_key: str = Form(...),
    decision_status: str = Form(""),
    task_stage: str = Form(""),
    note_text: str = Form(""),
    redirect_to: str = Form(...),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup", status_code=303)

    note = get_workflow_note(
        db,
        user.id,
        connection.id,
        subject_type=subject_type,
        subject_key=subject_key,
    )
    if not note:
        note = WorkflowNote(
            user_id=user.id,
            property_connection_id=connection.id,
            subject_type=subject_type,
            subject_key=subject_key,
        )
        db.add(note)

    note.decision_status = decision_status or None
    note.task_stage = task_stage or None
    note.note_text = note_text.strip() or None
    db.add(note)
    db.commit()

    watch_item = get_watchlist_item(
        db,
        user.id,
        connection.id,
        subject_type=subject_type,
        subject_key=subject_key,
    )
    if watch_item:
        sync_watchlist_item_to_clickup(db, user.id, connection, watch_item)

    return RedirectResponse(url=redirect_to, status_code=303)


@app.post("/change-annotations")
def create_change_annotation(
    request: Request,
    subject_type: str = Form(...),
    subject_key: str = Form(...),
    change_type: str = Form(...),
    effective_date: str = Form(...),
    details: str = Form(""),
    redirect_to: str = Form(...),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup", status_code=303)

    try:
        parsed_date = date.fromisoformat(effective_date)
    except ValueError:
        return RedirectResponse(url=f"{redirect_to}?notice=Invalid+annotation+date.", status_code=303)

    annotation = ChangeAnnotation(
        user_id=user.id,
        property_connection_id=connection.id,
        subject_type=subject_type,
        subject_key=subject_key,
        change_type=change_type,
        details=details.strip() or None,
        effective_date=parsed_date,
    )
    db.add(annotation)
    db.commit()
    return RedirectResponse(url=redirect_to, status_code=303)


@app.post("/property-connections/{property_connection_id}/brand-terms")
def update_brand_terms(
    property_connection_id: int,
    request: Request,
    brand_terms: str = Form(""),
    redirect_to: str = Form("/dashboard"),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(
        select(PropertyConnection).where(
            PropertyConnection.id == property_connection_id,
            PropertyConnection.user_id == user.id,
        )
    )
    if not connection:
        return RedirectResponse(url="/setup", status_code=303)
    connection.brand_terms = brand_terms.strip() or None
    db.add(connection)
    db.commit()
    return RedirectResponse(url=redirect_to, status_code=303)


@app.get("/declines/export")
def export_declines_csv(
    request: Request,
    decline_type: str | None = None,
    diagnosis: str | None = None,
    sort: str = "severity",
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        raise HTTPException(status_code=404, detail="No property connection found.")

    summaries = get_filtered_decline_summaries(db, connection, decline_type=decline_type, diagnosis=diagnosis, sort=sort)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "page",
            "annual_sessions_current",
            "annual_sessions_comparison",
            "annual_sessions_change_pct",
            "ninety_day_sessions_current",
            "ninety_day_sessions_comparison",
            "ninety_day_sessions_change_pct",
            "annual_clicks_current",
            "annual_clicks_comparison",
            "annual_clicks_change_pct",
            "ninety_day_clicks_current",
            "ninety_day_clicks_comparison",
                "severity_score",
                "decline_type",
                "diagnosis_label",
                "explanation_summary",
                "recommended_actions",
                "first_detected_date",
            ]
        )
    for item in summaries:
        writer.writerow(
            [
                item.page_key,
                int(item.annual_sessions.current),
                int(item.annual_sessions.baseline),
                round(item.annual_sessions.change_pct or 0, 1),
                int(item.recent_sessions.current),
                int(item.recent_sessions.baseline),
                round(item.recent_sessions.change_pct or 0, 1),
                int(item.annual_clicks.current),
                int(item.annual_clicks.baseline),
                round(item.annual_clicks.change_pct or 0, 1),
                int(item.recent_clicks.current),
                int(item.recent_clicks.baseline),
                round(item.severity_score, 2),
                item.decline_type,
                item.diagnosis_label,
                item.explanation_summary,
                " | ".join(item.recommended_actions),
                item.first_detected_date.isoformat(),
            ]
        )

    filename = "traffic_finder_declines.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/pages/{page_key:path}")
def page_detail_page(
    page_key: str,
    request: Request,
    query_limit: str = Query(default="10"),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        return RedirectResponse(url="/setup")
    decoded_page = "/" + unquote(page_key).lstrip("/")
    rows = db.scalars(
        select(PageDailyMetric).where(PageDailyMetric.property_connection_id == connection.id, PageDailyMetric.page_key == decoded_page).order_by(PageDailyMetric.metric_date)
    ).all()
    summary = build_page_summary(decoded_page, rows, max(row.metric_date for row in rows)) if rows else None
    anchor_date = max(row.metric_date for row in rows) if rows else None
    brand_terms = get_brand_terms_for_connection(connection)
    allowed_query_limits = {"10": 10, "25": 25, "50": 50, "all": None}
    selected_query_limit = query_limit if query_limit in allowed_query_limits else "10"
    all_losing_queries = get_top_losing_queries(db, connection.id, decoded_page, anchor_date, limit=None) if anchor_date else []
    top_queries = all_losing_queries[: allowed_query_limits[selected_query_limit]] if allowed_query_limits[selected_query_limit] is not None else all_losing_queries
    query_buckets = build_query_opportunity_buckets(all_losing_queries, brand_terms) if all_losing_queries else {}
    query_segment_summary = build_query_segment_summary(all_losing_queries, brand_terms) if all_losing_queries else {}
    chart_data = json.dumps({
        "labels": [row.metric_date.isoformat() for row in rows],
        "sessions": [row.ga4_sessions for row in rows],
        "clicks": [row.gsc_clicks for row in rows],
        "impressions": [row.gsc_impressions for row in rows],
        "position": [float(row.gsc_position) if row.gsc_position is not None else None for row in rows],
    })
    monthly_rollup: dict[str, dict[str, int]] = defaultdict(lambda: {"sessions": 0, "clicks": 0})
    for row in rows:
        month_key = row.metric_date.strftime("%Y-%m")
        monthly_rollup[month_key]["sessions"] += row.ga4_sessions
        monthly_rollup[month_key]["clicks"] += row.gsc_clicks
    monthly_breakdown = [(month, values["sessions"], values["clicks"]) for month, values in sorted(monthly_rollup.items())]
    workflow_note = get_workflow_note(
        db,
        user.id,
        connection.id,
        subject_type="page",
        subject_key=decoded_page,
    )
    annotations = get_change_annotations(
        db,
        user.id,
        connection.id,
        subject_type="page",
        subject_key=decoded_page,
    )
    annotation_impact = build_annotation_impact(rows, annotations)
    watchlist_item = get_watchlist_item(
        db,
        user.id,
        connection.id,
        subject_type="page",
        subject_key=decoded_page,
    )
    return templates.TemplateResponse(
        request,
        "page_detail.html",
        {
            "page_key": decoded_page,
            "summary": summary,
            "chart_data": chart_data,
            "monthly_breakdown": monthly_breakdown,
            "top_queries": top_queries,
            "query_limit": selected_query_limit,
            "query_limit_options": ["10", "25", "50", "all"],
            "total_query_count": len(all_losing_queries),
            "workflow_note": workflow_note,
            "decision_status_options": DECISION_STATUS_OPTIONS,
            "task_stage_options": TASK_STAGE_OPTIONS,
            "watchlist_item": watchlist_item,
            "brand_terms": brand_terms,
            "query_segment_summary": query_segment_summary,
            "query_buckets": query_buckets,
            "change_annotations": annotations,
            "annotation_impact": annotation_impact,
            "change_type_options": CHANGE_TYPE_OPTIONS,
        },
    )


@app.get("/auth/google/login")
async def google_login(request: Request):
    return await start_google_oauth(request)


@app.get("/auth/google/callback")
async def google_callback(request: Request, db: Session = Depends(get_db)):
    user = await complete_google_oauth(request, db)
    request.session["user_id"] = user.id
    return RedirectResponse(url="/setup", status_code=302)


@app.post("/demo/bootstrap")
def demo_bootstrap(request: Request, db: Session = Depends(get_db)):
    property_connection = ensure_demo_connection(db)
    recompute_declines(db, property_connection.id)
    request.session["user_id"] = property_connection.user_id
    return RedirectResponse(url="/dashboard", status_code=302)


@app.get("/api/google/search-console-properties")
async def list_gsc_properties(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    if not settings.google_oauth_enabled:
        return [{"id": "sc-domain:demo.example.com", "label": "demo.example.com"}]
    connection = db.scalar(select(GoogleConnection).where(GoogleConnection.user_id == user.id))
    return [option.model_dump() for option in await SearchConsoleService(db, connection).list_properties()]


@app.get("/api/google/ga4-properties")
async def list_ga4_properties(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    if not settings.google_oauth_enabled:
        return [{"id": "123456789", "label": "Demo GA4 Property"}]
    connection = db.scalar(select(GoogleConnection).where(GoogleConnection.user_id == user.id))
    return [option.model_dump() for option in await GA4Service(db, connection).list_properties()]


@app.post("/api/property-connections")
def create_property_connection(
    request: Request,
    gsc_property_id: str = Form(...),
    gsc_property_label: str = Form(...),
    ga4_property_id: str = Form(...),
    ga4_property_label: str = Form(...),
    name: str = Form("Primary Property Pair"),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    google_connection = db.scalar(select(GoogleConnection).where(GoogleConnection.user_id == user.id))
    if not google_connection:
        property_connection = ensure_demo_connection(db)
        request.session["user_id"] = property_connection.user_id
        return RedirectResponse(url="/dashboard", status_code=302)
    property_connection = PropertyConnection(
        user_id=user.id,
        google_connection_id=google_connection.id,
        name=name,
        gsc_property_id=gsc_property_id,
        gsc_property_label=gsc_property_label,
        ga4_property_id=ga4_property_id,
        ga4_property_label=ga4_property_label,
    )
    db.add(property_connection)
    db.commit()
    return RedirectResponse(url="/dashboard", status_code=302)


@app.post("/api/property-connections/{property_connection_id}/initial-sync")
async def start_initial_sync(property_connection_id: int, db: Session = Depends(get_db)):
    outcome = await initial_sync(db, property_connection_id)
    return JSONResponse({"sync_run_id": outcome.sync_run_id, "records_processed": outcome.records_processed, "decline_count": outcome.decline_count})


@app.post("/api/property-connections/{property_connection_id}/incremental-sync")
async def start_incremental_sync(property_connection_id: int, db: Session = Depends(get_db)):
    outcome = await incremental_sync(db, property_connection_id)
    return JSONResponse({"sync_run_id": outcome.sync_run_id, "records_processed": outcome.records_processed, "decline_count": outcome.decline_count})


@app.post("/property-connections/{property_connection_id}/initial-sync")
async def start_initial_sync_html(property_connection_id: int, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    running_sync = get_running_sync(db, property_connection_id)
    if running_sync:
        return RedirectResponse(url="/dashboard?notice=A+sync+is+already+running+for+this+property.", status_code=303)
    background_tasks.add_task(run_sync_in_background, property_connection_id, "initial")
    return RedirectResponse(
        url="/dashboard?notice=Initial+sync+started.+This+can+take+several+minutes+for+larger+sites.",
        status_code=303,
    )


@app.post("/property-connections/{property_connection_id}/incremental-sync")
async def start_incremental_sync_html(property_connection_id: int, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    running_sync = get_running_sync(db, property_connection_id)
    if running_sync:
        return RedirectResponse(url="/dashboard?notice=A+sync+is+already+running+for+this+property.", status_code=303)
    background_tasks.add_task(run_sync_in_background, property_connection_id, "incremental")
    return RedirectResponse(url="/dashboard?notice=Incremental+sync+started.", status_code=303)


@app.post("/property-connections/{property_connection_id}/reset-sync")
def reset_running_sync(property_connection_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    connection = db.scalar(
        select(PropertyConnection).where(
            PropertyConnection.id == property_connection_id,
            PropertyConnection.user_id == user.id,
        )
    )
    if not connection:
        raise HTTPException(status_code=404, detail="Property connection not found.")

    running_sync = get_running_sync(db, property_connection_id)
    if not running_sync:
        return RedirectResponse(url="/dashboard?notice=There+was+no+running+sync+to+reset.", status_code=303)

    running_sync.status = "failed"
    running_sync.finished_at = datetime.now(timezone.utc)
    running_sync.error = "Manually reset from the dashboard."
    running_sync.message = "Sync was manually reset so a new sync can be started."
    db.add(running_sync)
    db.commit()

    return RedirectResponse(url="/dashboard?notice=Running+sync+was+reset.+You+can+start+a+new+sync+now.", status_code=303)


@app.get("/api/dashboard-summary")
def get_dashboard_summary(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    if not connection:
        raise HTTPException(status_code=404, detail="No property connection found.")
    return sitewide_summary(db, connection.id)


@app.get("/api/declines")
def get_declines(
    request: Request,
    decline_type: str | None = Query(default=None),
    diagnosis: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    query = select(DeclineEvent).where(DeclineEvent.property_connection_id == connection.id)
    if decline_type:
        query = query.where(DeclineEvent.decline_type == decline_type)
    if diagnosis:
        query = query.where(DeclineEvent.diagnosis_label == diagnosis)
    rows = db.scalars(query.order_by(desc(DeclineEvent.severity_score))).all()
    return [
        {
            "page_key": row.page_key,
            "severity_score": float(row.severity_score),
            "decline_type": row.decline_type,
            "diagnosis_label": row.diagnosis_label,
            "annual_sessions_current": row.annual_sessions_current,
            "annual_sessions_baseline": row.annual_sessions_baseline,
            "annual_session_change_pct": float(row.annual_session_change_pct or 0),
        }
        for row in rows
    ]


@app.get("/api/pages/{page_key:path}")
def get_page_detail(page_key: str, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id).order_by(PropertyConnection.id.desc()))
    decoded_page = "/" + unquote(page_key).lstrip("/")
    rows = db.scalars(
        select(PageDailyMetric).where(PageDailyMetric.property_connection_id == connection.id, PageDailyMetric.page_key == decoded_page).order_by(PageDailyMetric.metric_date)
    ).all()
    anchor_date = max(row.metric_date for row in rows) if rows else None
    return {
        "page_key": decoded_page,
        "top_queries": get_top_losing_queries(db, connection.id, decoded_page, anchor_date) if anchor_date else [],
        "rows": [
            {
                "date": row.metric_date.isoformat(),
                "ga4_sessions": row.ga4_sessions,
                "gsc_clicks": row.gsc_clicks,
                "gsc_impressions": row.gsc_impressions,
                "gsc_position": float(row.gsc_position or 0),
            }
            for row in rows
        ],
    }
