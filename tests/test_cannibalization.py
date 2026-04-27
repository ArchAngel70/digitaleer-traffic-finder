from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.models.page_query_daily_metric import PageQueryDailyMetric
from app.services.query_analysis.cannibalization import (
    build_cannibalization_records,
    build_page_pair_detail,
    build_page_pair_records,
    build_query_clusters,
    build_query_detail,
)
from app.main import query_matches_term_filters, split_terms


def make_row(metric_date: date, query: str, page_key: str, clicks: int, impressions: int, position: str = "3.0") -> PageQueryDailyMetric:
    return PageQueryDailyMetric(
        property_connection_id=1,
        metric_date=metric_date,
        page_key=page_key,
        query=query,
        gsc_clicks=clicks,
        gsc_impressions=impressions,
        gsc_ctr=Decimal("0.1"),
        gsc_position=Decimal(position),
    )


def test_build_cannibalization_records_finds_multi_page_query() -> None:
    anchor = date(2026, 4, 24)
    rows = [
        make_row(date(2026, 4, 20), "rv warranty", "/guides/rv-warranty", 12, 120, "2.1"),
        make_row(date(2026, 4, 21), "rv warranty", "/blog/rv-warranty", 8, 95, "3.4"),
        make_row(date(2026, 4, 22), "rv warranty", "/guides/rv-warranty", 5, 60, "2.4"),
        make_row(date(2026, 4, 22), "rv warranty", "/blog/rv-warranty", 4, 48, "3.7"),
        make_row(date(2026, 4, 21), "single page query", "/only-page", 10, 100, "1.9"),
    ]

    records = build_cannibalization_records(rows, anchor, lens="recent")

    assert len(records) == 1
    record = records[0]
    assert record.query == "rv warranty"
    assert record.page_count == 2
    assert record.total_clicks == 29
    assert record.pages[0].page_key == "/guides/rv-warranty"
    assert record.pages[1].page_key == "/blog/rv-warranty"
    assert record.dominant_share_pct < 70


def test_build_cannibalization_records_filters_low_signal_queries() -> None:
    anchor = date(2026, 4, 24)
    rows = [
        make_row(date(2026, 4, 20), "tiny query", "/page-a", 1, 10),
        make_row(date(2026, 4, 20), "tiny query", "/page-b", 1, 12),
    ]

    records = build_cannibalization_records(rows, anchor, lens="recent")

    assert records == []


def test_build_query_detail_returns_series_for_selected_query() -> None:
    anchor = date(2026, 4, 24)
    rows = [
        make_row(date(2026, 4, 20), "rv warranty", "/guides/rv-warranty", 12, 120, "2.1"),
        make_row(date(2026, 4, 21), "rv warranty", "/blog/rv-warranty", 8, 95, "3.4"),
        make_row(date(2026, 4, 22), "rv warranty", "/guides/rv-warranty", 5, 60, "2.4"),
        make_row(date(2026, 4, 22), "rv warranty", "/blog/rv-warranty", 4, 48, "3.7"),
    ]

    detail = build_query_detail(rows, anchor, query="rv warranty", lens="recent")

    assert detail is not None
    assert detail.record.query == "rv warranty"
    assert len(detail.series.labels) == 3
    assert len(detail.series.datasets) == 2
    assert detail.series.datasets[0]["label"] == "/guides/rv-warranty"


def test_split_terms_handles_commas_and_newlines() -> None:
    assert split_terms("south, southeast\nbrand") == ["south", "southeast", "brand"]


def test_query_matches_term_filters_supports_include_and_exclude() -> None:
    assert query_matches_term_filters("south rv warranty", ["rv"], ["southeast"]) is True
    assert query_matches_term_filters("south rv warranty", ["rv"], ["south"]) is False
    assert query_matches_term_filters("boat financing", ["rv"], []) is False


def test_build_query_clusters_groups_reordered_terms() -> None:
    anchor = date(2026, 4, 24)
    rows = [
        make_row(date(2026, 4, 20), "rv warranty", "/guides/rv-warranty", 10, 100),
        make_row(date(2026, 4, 20), "warranty rv", "/blog/rv-warranty", 8, 80),
        make_row(date(2026, 4, 20), "rv warranty", "/blog/rv-warranty", 4, 40),
        make_row(date(2026, 4, 20), "warranty rv", "/guides/rv-warranty", 3, 30),
    ]
    records = build_cannibalization_records(rows, anchor, lens="recent")
    clusters = build_query_clusters(records)

    assert len(clusters) == 1
    assert clusters[0].query_count == 2


def test_build_page_pair_records_and_detail() -> None:
    anchor = date(2026, 4, 24)
    rows = [
        make_row(date(2026, 4, 20), "rv warranty", "/guides/rv-warranty", 10, 100),
        make_row(date(2026, 4, 20), "rv warranty", "/blog/rv-warranty", 8, 80),
        make_row(date(2026, 4, 20), "rv warranty", "/pricing/rv-warranty", 4, 40),
        make_row(date(2026, 4, 21), "rv coverage", "/guides/rv-warranty", 7, 70),
        make_row(date(2026, 4, 21), "rv coverage", "/blog/rv-warranty", 5, 50),
    ]
    records = build_cannibalization_records(rows, anchor, lens="recent")
    pairs = build_page_pair_records(records)
    detail = build_page_pair_detail(records, "/blog/rv-warranty", "/guides/rv-warranty")

    assert pairs
    assert pairs[0].shared_query_count >= 2
    assert detail
    assert detail[0].query in {"rv warranty", "rv coverage"}
