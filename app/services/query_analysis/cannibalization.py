from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re
from statistics import mean

from app.models.page_query_daily_metric import PageQueryDailyMetric
from app.utils.date_windows import annual_window, rolling_90_window


@dataclass(frozen=True)
class CannibalizationPageStat:
    page_key: str
    clicks: int
    impressions: int
    avg_position: float | None
    share_pct: float


@dataclass(frozen=True)
class CannibalizationRecord:
    query: str
    lens: str
    page_count: int
    total_clicks: int
    total_impressions: int
    dominant_page: str
    dominant_share_pct: float
    risk_score: float
    pages: list[CannibalizationPageStat]


@dataclass(frozen=True)
class CannibalizationTimeSeries:
    labels: list[str]
    datasets: list[dict[str, object]]


@dataclass(frozen=True)
class CannibalizationQueryDetail:
    record: CannibalizationRecord
    start_date: date
    end_date: date
    series: CannibalizationTimeSeries


@dataclass(frozen=True)
class QueryClusterRecord:
    cluster_key: str
    label: str
    query_count: int
    total_clicks: int
    page_count: int
    top_queries: list[str]
    top_pages: list[str]


@dataclass(frozen=True)
class PagePairRecord:
    page_a: str
    page_b: str
    shared_query_count: int
    shared_clicks: int
    avg_risk_score: float
    top_queries: list[str]
    cluster_labels: list[str]


def build_cannibalization_records(
    rows: list[PageQueryDailyMetric],
    anchor_date,
    *,
    lens: str = "recent",
    min_total_clicks: int = 5,
) -> list[CannibalizationRecord]:
    if not rows:
        return []

    window = annual_window(anchor_date) if lens == "annual" else rolling_90_window(anchor_date)
    grouped: dict[str, dict[str, list[PageQueryDailyMetric]]] = {}

    for row in rows:
        if not (window.current_start <= row.metric_date <= window.current_end):
            continue
        grouped.setdefault(row.query, {}).setdefault(row.page_key, []).append(row)

    records: list[CannibalizationRecord] = []
    for query, by_page in grouped.items():
        page_stats: list[tuple[str, int, int, float | None]] = []
        for page_key, page_rows in by_page.items():
            clicks = sum(item.gsc_clicks or 0 for item in page_rows)
            impressions = sum(item.gsc_impressions or 0 for item in page_rows)
            positions = [float(item.gsc_position) for item in page_rows if item.gsc_position is not None]
            avg_position = mean(positions) if positions else None
            if clicks <= 0:
                continue
            page_stats.append((page_key, int(clicks), int(impressions), avg_position))

        if len(page_stats) < 2:
            continue

        total_clicks = sum(item[1] for item in page_stats)
        total_impressions = sum(item[2] for item in page_stats)
        if total_clicks < min_total_clicks:
            continue

        page_stats.sort(key=lambda item: (item[1], item[2]), reverse=True)
        denominator = total_clicks if total_clicks > 0 else max(total_impressions, 1)
        pages = [
            CannibalizationPageStat(
                page_key=page_key,
                clicks=clicks,
                impressions=impressions,
                avg_position=avg_position,
                share_pct=((clicks if total_clicks > 0 else impressions) / denominator) * 100,
            )
            for page_key, clicks, impressions, avg_position in page_stats
        ]
        dominant_page = pages[0]
        risk_score = round(_risk_score(len(pages), total_clicks, total_impressions, dominant_page.share_pct), 1)

        records.append(
            CannibalizationRecord(
                query=query,
                lens=lens,
                page_count=len(pages),
                total_clicks=total_clicks,
                total_impressions=total_impressions,
                dominant_page=dominant_page.page_key,
                dominant_share_pct=dominant_page.share_pct,
                risk_score=risk_score,
                pages=pages,
            )
        )

    records.sort(key=lambda item: (item.risk_score, item.total_clicks, item.total_impressions), reverse=True)
    return records


def _risk_score(page_count: int, total_clicks: int, total_impressions: int, dominant_share_pct: float) -> float:
    balance_factor = max(0.0, 1 - (dominant_share_pct / 100))
    click_component = min(total_clicks, 200) * 0.35
    impression_component = min(total_impressions, 5000) * 0.005
    overlap_component = page_count * 8
    return click_component + impression_component + (balance_factor * 40) + overlap_component


def build_query_detail(
    rows: list[PageQueryDailyMetric],
    anchor_date: date,
    *,
    query: str,
    lens: str = "recent",
) -> CannibalizationQueryDetail | None:
    window = annual_window(anchor_date) if lens == "annual" else rolling_90_window(anchor_date)
    scoped_rows = [
        row for row in rows
        if row.query == query and window.current_start <= row.metric_date <= window.current_end
    ]
    if not scoped_rows:
        return None

    records = build_cannibalization_records(rows, anchor_date, lens=lens)
    record = next((item for item in records if item.query == query), None)
    if not record:
        return None

    labels = sorted({row.metric_date.isoformat() for row in scoped_rows})
    top_pages = [page.page_key for page in record.pages[:6]]
    datasets: list[dict[str, object]] = []
    colors = ["#0f766e", "#2563eb", "#d97706", "#b91c1c", "#7c3aed", "#475569"]

    for index, page_key in enumerate(top_pages):
        by_date = {row.metric_date.isoformat(): int(row.gsc_clicks or 0) for row in scoped_rows if row.page_key == page_key}
        datasets.append(
            {
                "label": page_key,
                "data": [by_date.get(label, 0) for label in labels],
                "borderColor": colors[index % len(colors)],
                "backgroundColor": colors[index % len(colors)] + "22",
            }
        )

    return CannibalizationQueryDetail(
        record=record,
        start_date=window.current_start,
        end_date=window.current_end,
        series=CannibalizationTimeSeries(labels=labels, datasets=datasets),
    )


def cluster_query_text(query: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", query.lower())
    if not tokens:
        return query.lower().strip()
    normalized_tokens = sorted(dict.fromkeys(tokens))
    return " ".join(normalized_tokens)


def build_query_clusters(records: list[CannibalizationRecord]) -> list[QueryClusterRecord]:
    grouped: dict[str, list[CannibalizationRecord]] = {}
    for record in records:
        grouped.setdefault(cluster_query_text(record.query), []).append(record)

    clusters: list[QueryClusterRecord] = []
    for cluster_key, cluster_records in grouped.items():
        all_pages = {
            page.page_key
            for record in cluster_records
            for page in record.pages
        }
        label = min((record.query for record in cluster_records), key=len)
        sorted_records = sorted(cluster_records, key=lambda record: (record.total_clicks, record.risk_score), reverse=True)
        clusters.append(
            QueryClusterRecord(
                cluster_key=cluster_key,
                label=label,
                query_count=len(cluster_records),
                total_clicks=sum(record.total_clicks for record in cluster_records),
                page_count=len(all_pages),
                top_queries=[record.query for record in sorted_records[:5]],
                top_pages=list(sorted(all_pages))[:5],
            )
        )

    clusters.sort(key=lambda cluster: (cluster.total_clicks, cluster.query_count, cluster.page_count), reverse=True)
    return clusters


def build_page_pair_records(records: list[CannibalizationRecord]) -> list[PagePairRecord]:
    grouped: dict[tuple[str, str], dict[str, object]] = {}
    for record in records:
        pages = record.pages
        for left_index in range(len(pages)):
            for right_index in range(left_index + 1, len(pages)):
                pair_key = tuple(sorted((pages[left_index].page_key, pages[right_index].page_key)))
                bucket = grouped.setdefault(
                    pair_key,
                    {
                        "queries": [],
                        "shared_clicks": 0,
                        "risk_total": 0.0,
                        "clusters": set(),
                    },
                )
                query_clicks = pages[left_index].clicks + pages[right_index].clicks
                bucket["queries"].append(record.query)
                bucket["shared_clicks"] = int(bucket["shared_clicks"]) + query_clicks
                bucket["risk_total"] = float(bucket["risk_total"]) + float(record.risk_score)
                bucket["clusters"].add(cluster_query_text(record.query))

    pairs: list[PagePairRecord] = []
    for (page_a, page_b), bucket in grouped.items():
        queries = list(bucket["queries"])
        if not queries:
            continue
        risk_total = float(bucket["risk_total"])
        pairs.append(
            PagePairRecord(
                page_a=page_a,
                page_b=page_b,
                shared_query_count=len(queries),
                shared_clicks=int(bucket["shared_clicks"]),
                avg_risk_score=round(risk_total / len(queries), 1),
                top_queries=queries[:5],
                cluster_labels=list(sorted(bucket["clusters"]))[:5],
            )
        )

    pairs.sort(key=lambda pair: (pair.shared_query_count, pair.shared_clicks, pair.avg_risk_score), reverse=True)
    return pairs


def build_page_pair_detail(records: list[CannibalizationRecord], page_a: str, page_b: str) -> list[CannibalizationRecord]:
    matching: list[CannibalizationRecord] = []
    for record in records:
        page_keys = {page.page_key for page in record.pages}
        if page_a in page_keys and page_b in page_keys:
            matching.append(record)
    matching.sort(key=lambda record: (record.total_clicks, record.risk_score), reverse=True)
    return matching
