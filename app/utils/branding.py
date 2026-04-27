from __future__ import annotations

import re
from urllib.parse import urlparse

COMMON_NON_BRAND_TOKENS = {
    "www",
    "com",
    "net",
    "org",
    "co",
    "io",
    "site",
    "domain",
    "sc",
    "ga4",
    "property",
}


def infer_brand_terms(*values: str | None) -> list[str]:
    terms: list[str] = []
    for value in values:
        if not value:
            continue
        parsed = urlparse(value if "://" in value else f"https://{value}")
        candidate = parsed.netloc or parsed.path or value
        tokens = re.findall(r"[a-z0-9]+", candidate.lower())
        for token in tokens:
            if len(token) < 3 or token in COMMON_NON_BRAND_TOKENS:
                continue
            if token not in terms:
                terms.append(token)
    return terms


def parse_brand_terms(value: str | None, *fallback_values: str | None) -> list[str]:
    explicit = [term.strip().lower() for term in (value or "").replace("\n", ",").split(",") if term.strip()]
    if explicit:
        return list(dict.fromkeys(explicit))
    return infer_brand_terms(*fallback_values)


def classify_query_segment(query: str, brand_terms: list[str]) -> str:
    normalized = query.lower()
    if any(term in normalized for term in brand_terms):
        return "brand"
    return "non_brand"
