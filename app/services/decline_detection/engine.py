from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from statistics import mean
from typing import Iterable

from app.models import PageDailyMetric
from app.schemas.decline import DeclineSummary, MetricComparison
from app.utils.date_windows import annual_window, rolling_90_window

MIN_ANNUAL_BASELINE = 100
MIN_RECENT_BASELINE = 30
DECLINE_THRESHOLD = -20.0


@dataclass(frozen=True)
class AggregatedMetrics:
    sessions_annual: MetricComparison
    sessions_recent: MetricComparison
    clicks_annual: MetricComparison
    clicks_recent: MetricComparison
    impressions_annual: MetricComparison
    impressions_recent: MetricComparison
    position_change: float | None


@dataclass(frozen=True)
class DeclineRecord:
    page_key: str
    first_detected_at: date
    last_evaluated_at: date
    decline_type: str
    diagnosis_label: str
    severity_score: Decimal
    annual_sessions_current: int
    annual_sessions_baseline: int
    annual_session_change_pct: Decimal | None
    ninety_day_sessions_current: int
    ninety_day_sessions_baseline: int
    ninety_day_session_change_pct: Decimal | None
    annual_clicks_current: int
    annual_clicks_baseline: int
    annual_click_change_pct: Decimal | None
    ninety_day_clicks_current: int
    ninety_day_clicks_baseline: int
    ninety_day_click_change_pct: Decimal | None
    annual_impressions_current: int
    annual_impressions_baseline: int
    ninety_day_impressions_current: int
    ninety_day_impressions_baseline: int
    avg_position_current: Decimal | None
    avg_position_baseline: Decimal | None
    avg_position_delta: Decimal | None



def _sum_metric(rows: list[PageDailyMetric], field: str, start: date, end: date) -> float:
    return float(sum(getattr(row, field) or 0 for row in rows if start <= row.metric_date <= end))



def _avg_metric(rows: list[PageDailyMetric], field: str, start: date, end: date) -> float | None:
    values = [float(getattr(row, field)) for row in rows if start <= row.metric_date <= end and getattr(row, field) is not None]
    return mean(values) if values else None



def _comparison(current: float, baseline: float) -> MetricComparison:
    change_pct = None if baseline <= 0 else ((current - baseline) / baseline) * 100
    return MetricComparison(
        current=current,
        baseline=baseline,
        change_pct=change_pct,
        absolute_change=current - baseline,
    )



def build_page_summary(page_key: str, rows: list[PageDailyMetric], anchor_date: date) -> DeclineSummary:
    annual = annual_window(anchor_date)
    recent = rolling_90_window(anchor_date)

    annual_sessions = _comparison(
        _sum_metric(rows, "ga4_sessions", annual.current_start, annual.current_end),
        _sum_metric(rows, "ga4_sessions", annual.baseline_start, annual.baseline_end),
    )
    recent_sessions = _comparison(
        _sum_metric(rows, "ga4_sessions", recent.current_start, recent.current_end),
        _sum_metric(rows, "ga4_sessions", recent.baseline_start, recent.baseline_end),
    )
    annual_clicks = _comparison(
        _sum_metric(rows, "gsc_clicks", annual.current_start, annual.current_end),
        _sum_metric(rows, "gsc_clicks", annual.baseline_start, annual.baseline_end),
    )
    recent_clicks = _comparison(
        _sum_metric(rows, "gsc_clicks", recent.current_start, recent.current_end),
        _sum_metric(rows, "gsc_clicks", recent.baseline_start, recent.baseline_end),
    )
    annual_impressions = _comparison(
        _sum_metric(rows, "gsc_impressions", annual.current_start, annual.current_end),
        _sum_metric(rows, "gsc_impressions", annual.baseline_start, annual.baseline_end),
    )
    recent_impressions = _comparison(
        _sum_metric(rows, "gsc_impressions", recent.current_start, recent.current_end),
        _sum_metric(rows, "gsc_impressions", recent.baseline_start, recent.baseline_end),
    )

    annual_position = _avg_metric(rows, "gsc_position", annual.current_start, annual.current_end)
    baseline_position = _avg_metric(rows, "gsc_position", annual.baseline_start, annual.baseline_end)
    position_change = None if annual_position is None or baseline_position is None else annual_position - baseline_position

    severity = calculate_severity_score(
        annual_sessions,
        recent_sessions,
        annual_clicks,
        annual_impressions,
        position_change,
    )
    decline_type = classify_decline_type(annual_sessions, recent_sessions)
    diagnosis = diagnosis_label(annual_sessions, recent_sessions, annual_clicks, annual_impressions, position_change, decline_type)
    confidence_score = calculate_confidence_score(annual_sessions, recent_sessions, annual_clicks, annual_impressions, position_change)
    confidence = confidence_label(confidence_score)
    explanation_summary = build_explanation_summary(
        annual_sessions,
        recent_sessions,
        annual_clicks,
        annual_impressions,
        position_change,
        decline_type,
        diagnosis,
    )
    contributing_factors = build_contributing_factors(
        annual_sessions,
        recent_sessions,
        annual_clicks,
        annual_impressions,
        position_change,
    )
    recommended_actions = build_recommended_actions(diagnosis, decline_type)
    primary_recommendation = recommended_actions[0]
    recovery_potential = calculate_recovery_potential(annual_sessions, recent_sessions, annual_clicks, annual_impressions, position_change)

    return DeclineSummary(
        page_key=page_key,
        first_detected_date=anchor_date,
        decline_type=decline_type,
        diagnosis_label=diagnosis,
        confidence_label=confidence,
        confidence_score=confidence_score,
        primary_recommendation=primary_recommendation,
        recovery_potential=recovery_potential,
        explanation_summary=explanation_summary,
        contributing_factors=contributing_factors,
        recommended_actions=recommended_actions,
        severity_score=severity,
        annual_sessions=annual_sessions,
        recent_sessions=recent_sessions,
        annual_clicks=annual_clicks,
        recent_clicks=recent_clicks,
        annual_impressions=annual_impressions,
        recent_impressions=recent_impressions,
        position_change=position_change,
    )



def classify_decline_type(annual_sessions: MetricComparison, recent_sessions: MetricComparison) -> str:
    annual_decline = (annual_sessions.change_pct or 0) <= DECLINE_THRESHOLD and annual_sessions.baseline >= MIN_ANNUAL_BASELINE
    recent_decline = (recent_sessions.change_pct or 0) <= DECLINE_THRESHOLD and recent_sessions.baseline >= MIN_RECENT_BASELINE
    if annual_decline and recent_decline:
        return "both"
    if annual_decline:
        return "long_term_decline"
    if recent_decline:
        return "recent_decline"
    if annual_sessions.baseline < MIN_ANNUAL_BASELINE:
        return "low_volume"
    return "stable"



def diagnosis_label(
    annual_sessions: MetricComparison,
    recent_sessions: MetricComparison,
    annual_clicks: MetricComparison,
    annual_impressions: MetricComparison,
    position_change: float | None,
    decline_type: str,
) -> str:
    if annual_sessions.baseline < MIN_ANNUAL_BASELINE:
        return "low volume"
    clicks_down = (annual_clicks.change_pct or 0) <= DECLINE_THRESHOLD
    impressions_down = (annual_impressions.change_pct or 0) <= -10
    position_worse = (position_change or 0) >= 0.5
    if decline_type == "both":
        return "recent acceleration of decline"
    if clicks_down and impressions_down and position_worse:
        return "visibility drop likely"
    if clicks_down and not impressions_down and not position_worse:
        return "ctr drop likely"
    if (annual_sessions.change_pct or 0) <= DECLINE_THRESHOLD and (annual_clicks.change_pct or 0) > -10:
        return "analytics mismatch possible"
    if decline_type == "long_term_decline":
        return "sustained long-term erosion"
    if decline_type == "recent_decline":
        return "recent drop without strong annual signal"
    return "low confidence"


def build_explanation_summary(
    annual_sessions: MetricComparison,
    recent_sessions: MetricComparison,
    annual_clicks: MetricComparison,
    annual_impressions: MetricComparison,
    position_change: float | None,
    decline_type: str,
    diagnosis: str,
) -> str:
    if diagnosis == "visibility drop likely":
        return "Organic traffic is down and Search Console signals suggest the page is being shown less often and ranking worse."
    if diagnosis == "ctr drop likely":
        return "Traffic loss looks more like a click-through-rate problem than a visibility problem because clicks fell faster than impressions."
    if diagnosis == "analytics mismatch possible":
        return "GA4 sessions are down more than Search Console clicks, so tracking or landing-page attribution may be contributing to the drop."
    if diagnosis == "recent acceleration of decline":
        return "The page was already slipping over the long term and the last 90 days show a sharper drop, suggesting the decline is speeding up."
    if diagnosis == "sustained long-term erosion":
        return "The page shows a meaningful year-over-year decline, but the recent 90-day trend is not much worse than the long-term pattern."
    if diagnosis == "low volume":
        return "This page does not have enough baseline traffic to support a high-confidence diagnosis."

    annual_drop = round(annual_sessions.change_pct or 0, 1)
    recent_drop = round(recent_sessions.change_pct or 0, 1)
    click_drop = round(annual_clicks.change_pct or 0, 1)
    impression_drop = round(annual_impressions.change_pct or 0, 1)
    position_note = ""
    if position_change is not None and position_change >= 0.5:
        position_note = " Average position also worsened."
    return (
        f"GA4 sessions are {annual_drop}% versus the annual comparison and {recent_drop}% in the last 90 days. "
        f"GSC clicks are {click_drop}% and impressions are {impression_drop}% over the annual view.{position_note}"
    )


def build_contributing_factors(
    annual_sessions: MetricComparison,
    recent_sessions: MetricComparison,
    annual_clicks: MetricComparison,
    annual_impressions: MetricComparison,
    position_change: float | None,
) -> list[str]:
    factors: list[str] = []
    if (annual_sessions.change_pct or 0) <= DECLINE_THRESHOLD:
        factors.append(f"Annual organic sessions are down {annual_sessions.change_pct:.1f}% versus the comparison period.")
    if (recent_sessions.change_pct or 0) <= DECLINE_THRESHOLD:
        factors.append(f"Recent 90-day sessions are down {recent_sessions.change_pct:.1f}%, showing current pressure on traffic.")
    if (annual_clicks.change_pct or 0) <= DECLINE_THRESHOLD:
        factors.append(f"Annual Search Console clicks are down {annual_clicks.change_pct:.1f}%.")
    if (annual_impressions.change_pct or 0) <= -10:
        factors.append(f"Annual impressions are down {annual_impressions.change_pct:.1f}%, suggesting weaker visibility.")
    if (position_change or 0) >= 0.5:
        factors.append(f"Average position worsened by {position_change:.1f}, which can reduce visibility and clicks.")
    if not factors:
        factors.append("Signals are mixed, so this page should be reviewed manually before acting.")
    return factors


def build_recommended_actions(diagnosis: str, decline_type: str) -> list[str]:
    if diagnosis == "visibility drop likely":
        return [
            "Check whether rankings or indexing changed for this page and its target queries.",
            "Compare the page against current search results to see if the content needs a refresh.",
            "Review internal links pointing to this page and make sure important links still exist.",
        ]
    if diagnosis == "ctr drop likely":
        return [
            "Review the title tag and meta description to improve click-through rate.",
            "Compare search snippets against competing pages for the same queries.",
            "Check whether rich results or SERP features changed and reduced clicks.",
        ]
    if diagnosis == "analytics mismatch possible":
        return [
            "Verify GA4 tracking is firing correctly on the page and template.",
            "Check landing-page URLs, redirects, and canonical behavior for attribution issues.",
            "Compare GA4 sessions against Search Console clicks for the same date range.",
        ]
    if diagnosis == "recent acceleration of decline":
        return [
            "Prioritize this page for investigation because the decline has worsened recently.",
            "Review recent content, technical, and template changes affecting this page.",
            "Check whether rankings, impressions, and clicks dropped at the same time in the last 90 days.",
        ]
    if diagnosis == "sustained long-term erosion":
        return [
            "Treat this as a refresh candidate and review whether the page still matches search intent.",
            "Check whether newer competing pages have replaced this page in the results.",
            "Audit internal linking and supporting content around this topic.",
        ]
    return [
        "Review query-level data in Search Console for pages and terms that dropped most.",
        "Inspect rankings, snippet quality, and technical health before making changes.",
        "Compare this page with top-performing pages in the same section of the site.",
    ]


def calculate_confidence_score(
    annual_sessions: MetricComparison,
    recent_sessions: MetricComparison,
    annual_clicks: MetricComparison,
    annual_impressions: MetricComparison,
    position_change: float | None,
) -> float:
    score = 0.35
    if annual_sessions.baseline >= MIN_ANNUAL_BASELINE:
        score += 0.2
    if (annual_sessions.change_pct or 0) <= DECLINE_THRESHOLD:
        score += 0.15
    if (annual_clicks.change_pct or 0) <= DECLINE_THRESHOLD:
        score += 0.15
    if (annual_impressions.change_pct or 0) <= -10:
        score += 0.1
    if (position_change or 0) >= 0.5:
        score += 0.1
    if (recent_sessions.change_pct or 0) <= DECLINE_THRESHOLD:
        score += 0.05
    return round(min(score, 1.0), 2)


def confidence_label(score: float) -> str:
    if score >= 0.8:
        return "high"
    if score >= 0.6:
        return "medium"
    return "low"


def calculate_recovery_potential(
    annual_sessions: MetricComparison,
    recent_sessions: MetricComparison,
    annual_clicks: MetricComparison,
    annual_impressions: MetricComparison,
    position_change: float | None,
) -> float:
    visibility_gap = max(0.0, annual_impressions.baseline - annual_impressions.current)
    click_gap = max(0.0, annual_clicks.baseline - annual_clicks.current)
    momentum_bonus = 1.1 if (recent_sessions.change_pct or 0) <= DECLINE_THRESHOLD else 1.0
    position_bonus = 1.15 if (position_change or 0) >= 0.5 else 1.0
    potential = ((visibility_gap * 0.03) + click_gap) * momentum_bonus * position_bonus
    return round(potential, 2)



def calculate_severity_score(
    annual_sessions: MetricComparison,
    recent_sessions: MetricComparison,
    annual_clicks: MetricComparison,
    annual_impressions: MetricComparison,
    position_change: float | None,
) -> float:
    session_loss = max(0.0, annual_sessions.baseline - annual_sessions.current)
    click_loss = max(0.0, annual_clicks.baseline - annual_clicks.current)
    score = session_loss * 0.6 + click_loss * 0.4
    if (recent_sessions.change_pct or 0) <= DECLINE_THRESHOLD:
        score *= 1.15
    if (annual_impressions.change_pct or 0) <= -10:
        score *= 1.1
    if (position_change or 0) >= 0.5:
        score *= 1.1
    if (annual_sessions.change_pct or 0) <= DECLINE_THRESHOLD and (annual_clicks.change_pct or 0) <= DECLINE_THRESHOLD:
        score *= 1.15
    return round(score, 2)



def detect_declines(rows: Iterable[PageDailyMetric], anchor_date: date | None = None) -> list[DeclineSummary]:
    rows = list(rows)
    if not rows:
        return []
    anchor = anchor_date or max(row.metric_date for row in rows)
    by_page: dict[str, list[PageDailyMetric]] = defaultdict(list)
    for row in rows:
        by_page[row.page_key].append(row)

    summaries = [build_page_summary(page_key, page_rows, anchor) for page_key, page_rows in by_page.items()]
    filtered = [summary for summary in summaries if summary.decline_type not in {"stable", "low_volume"}]
    filtered.sort(key=lambda item: item.severity_score, reverse=True)
    return filtered


def evaluate_declines(rows: Iterable[PageDailyMetric], anchor_date: date | None = None) -> list[DeclineRecord]:
    summaries = detect_declines(rows, anchor_date)
    annual = annual_window(anchor_date or max(row.metric_date for row in rows))
    recent = rolling_90_window(anchor_date or max(row.metric_date for row in rows))
    by_page: dict[str, list[PageDailyMetric]] = defaultdict(list)
    for row in rows:
        by_page[row.page_key].append(row)

    records: list[DeclineRecord] = []
    for summary in summaries:
        page_rows = by_page[summary.page_key]
        current_position = _avg_metric(page_rows, "gsc_position", annual.current_start, annual.current_end)
        baseline_position = _avg_metric(page_rows, "gsc_position", annual.baseline_start, annual.baseline_end)
        position_delta = None if current_position is None or baseline_position is None else current_position - baseline_position
        records.append(
            DeclineRecord(
                page_key=summary.page_key,
                first_detected_at=summary.first_detected_date,
                last_evaluated_at=summary.first_detected_date,
                decline_type=summary.decline_type,
                diagnosis_label=summary.diagnosis_label,
                severity_score=Decimal(str(summary.severity_score)).quantize(Decimal("0.01")),
                annual_sessions_current=int(summary.annual_sessions.current),
                annual_sessions_baseline=int(summary.annual_sessions.baseline),
                annual_session_change_pct=_decimal_pct(summary.annual_sessions.change_pct),
                ninety_day_sessions_current=int(summary.recent_sessions.current),
                ninety_day_sessions_baseline=int(summary.recent_sessions.baseline),
                ninety_day_session_change_pct=_decimal_pct(summary.recent_sessions.change_pct),
                annual_clicks_current=int(summary.annual_clicks.current),
                annual_clicks_baseline=int(summary.annual_clicks.baseline),
                annual_click_change_pct=_decimal_pct(summary.annual_clicks.change_pct),
                ninety_day_clicks_current=int(summary.recent_clicks.current),
                ninety_day_clicks_baseline=int(summary.recent_clicks.baseline),
                ninety_day_click_change_pct=_decimal_pct(summary.recent_clicks.change_pct),
                annual_impressions_current=int(summary.annual_impressions.current),
                annual_impressions_baseline=int(summary.annual_impressions.baseline),
                ninety_day_impressions_current=int(summary.recent_impressions.current),
                ninety_day_impressions_baseline=int(summary.recent_impressions.baseline),
                avg_position_current=_decimal_value(current_position),
                avg_position_baseline=_decimal_value(baseline_position),
                avg_position_delta=_decimal_value(position_delta),
            )
        )
    return records



def serialize_summary(summary: DeclineSummary) -> str:
    return summary.model_dump_json()



def deserialize_summary(payload: str) -> DeclineSummary:
    return DeclineSummary.model_validate(json.loads(payload))


def _decimal_pct(value: float | None) -> Decimal | None:
    if value is None:
        return None
    return (Decimal(str(value)) / Decimal("100")).quantize(Decimal("0.0001"))


def _decimal_value(value: float | None) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(round(value, 4))).quantize(Decimal("0.0001"))
