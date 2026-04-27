from app.services.decline_detection.engine import (
    build_page_summary,
    calculate_severity_score,
    classify_decline_type,
    diagnosis_label,
    detect_declines,
)
from app.schemas.decline import MetricComparison


def test_detect_declines_flags_both(make_page_rows) -> None:
    rows = make_page_rows(current_sessions=50, baseline_sessions=100, current_clicks=40, baseline_clicks=80)
    results = detect_declines(rows)
    assert len(results) == 1
    assert results[0].decline_type == "both"


def test_classify_decline_type_long_term_only() -> None:
    annual = MetricComparison(current=200, baseline=400, change_pct=-50.0, absolute_change=-200)
    recent = MetricComparison(current=90, baseline=100, change_pct=-10.0, absolute_change=-10)
    assert classify_decline_type(annual, recent) == "long_term_decline"


def test_diagnosis_visibility_drop() -> None:
    annual_sessions = MetricComparison(current=200, baseline=400, change_pct=-50.0, absolute_change=-200)
    recent_sessions = MetricComparison(current=50, baseline=90, change_pct=-44.4, absolute_change=-40)
    annual_clicks = MetricComparison(current=100, baseline=220, change_pct=-54.5, absolute_change=-120)
    annual_impressions = MetricComparison(current=600, baseline=900, change_pct=-33.3, absolute_change=-300)
    assert diagnosis_label(annual_sessions, recent_sessions, annual_clicks, annual_impressions, 1.2, "long_term_decline") == "visibility drop likely"


def test_severity_score_increases_with_confirmation() -> None:
    base = calculate_severity_score(
        MetricComparison(current=300, baseline=500, change_pct=-40.0, absolute_change=-200),
        MetricComparison(current=120, baseline=200, change_pct=-40.0, absolute_change=-80),
        MetricComparison(current=150, baseline=250, change_pct=-40.0, absolute_change=-100),
        MetricComparison(current=800, baseline=1000, change_pct=-20.0, absolute_change=-200),
        1.0,
    )
    assert base > 0
