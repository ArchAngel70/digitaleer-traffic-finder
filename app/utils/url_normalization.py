from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

TRACKING_PREFIXES = ("utm_", "gclid", "fbclid", "msclkid", "_hs", "mc_")
STRIP_QUERY_KEYS = {"ref", "ref_src", "source", "igshid"}


def normalize_page_key(value: str) -> str:
    if not value:
        return "/"

    parsed = urlparse(value)
    path = parsed.path or "/"
    query = parsed.query

    if parsed.scheme and parsed.netloc:
        path = parsed.path or "/"
        query = parsed.query
    elif value.startswith("/"):
        path = parsed.path or "/"
        query = parsed.query
    else:
        path = value if value.startswith("/") else f"/{value}"
        query = ""

    path = path.strip() or "/"
    if path != "/" and path.endswith("/"):
        path = path[:-1]

    filtered_query: list[tuple[str, str]] = []
    for key, item in parse_qsl(query, keep_blank_values=False):
        lowered = key.lower()
        if lowered in STRIP_QUERY_KEYS or any(lowered.startswith(prefix) for prefix in TRACKING_PREFIXES):
            continue
        filtered_query.append((key, item))

    filtered_query.sort()
    normalized = urlunparse(("", "", path or "/", "", urlencode(filtered_query), ""))
    return normalized or "/"
