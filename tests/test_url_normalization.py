from app.utils.url_normalization import normalize_page_key


def test_normalizes_full_url_and_tracking_params() -> None:
    assert normalize_page_key("https://example.com/path/?utm_source=x&gclid=abc&id=1#fragment") == "/path?id=1"


def test_blank_path_becomes_root() -> None:
    assert normalize_page_key("https://example.com") == "/"


def test_strips_trailing_slash() -> None:
    assert normalize_page_key("/pricing/") == "/pricing"
