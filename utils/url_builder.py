import json
import os
from urllib.parse import quote


BASE_URL = "https://www.globenewswire.com"


def _load_filter_mapping(mapping_path: str = None) -> dict:
    if mapping_path is None:
        here = os.path.dirname(os.path.abspath(__file__))
        mapping_path = os.path.join(here, "..", "filter_mapping.json")

    with open(mapping_path, "r", encoding="utf-8") as f:
        return json.load(f)


_MAPPING_CACHE = None


def get_mapping() -> dict:
    global _MAPPING_CACHE
    if _MAPPING_CACHE is None:
        _MAPPING_CACHE = _load_filter_mapping()
    return _MAPPING_CACHE


def _map_labels(mapping: dict, labels: list[str]) -> list[str]:
    result: list[str] = []
    for label in labels:
        if label is None:
            continue
        key = label.strip()
        if not key:
            continue
        if key not in mapping:
            raise KeyError(f"Unknown label '{key}' for mapping")
        result.append(mapping[key])
    return result


def _double_encode_value(raw: str) -> str:
    once = quote(raw, safe="")
    return once.replace("%", "%25")


def _build_date_segment(date_range: tuple[str, str] | None) -> str | None:
    if not date_range:
        return None
    start, end = date_range
    raw = f"{start} TO {end}"
    encoded_double = _double_encode_value(raw)
    return f"date/[{encoded_double}]"


def _normalize_exchange_codes(exchanges: list[str]) -> list[str]:
    mapping = get_mapping()["Stock Market"]
    raw_codes = _map_labels(mapping, exchanges)
    normalized: list[str] = []
    for c in raw_codes:
        if " " not in c and c.lower() == c:
            normalized.append(c)
        else:
            normalized.append(c.replace(" ", "").lower())
    return normalized


def build_globenewswire_url(
    *,
    exchanges: list[str] | None = None,
    languages: list[str] | None = None,
    date_range: tuple[str, str] | None = None,
    tags: list[str] | None = None,
    subjects: list[str] | None = None,
    industries: list[str] | None = None,
    continents: list[str] | None = None,
    countries: list[str] | None = None,
    states: list[str] | None = None,
    page_size: int = 50,
    page: int | None = None,
) -> str:
    """Build a GlobeNewswire search URL based on selected filters."""
    mapping = get_mapping()

    segments: list[str] = ["en", "search"]

    if exchanges:
        exch_codes = _normalize_exchange_codes(exchanges)
        if exch_codes:
            segments.append("exchange/" + ",".join(exch_codes))

    if languages:
        lang_codes = _map_labels(mapping["Language"], languages)
        if lang_codes:
            segments.append("lang/" + ",".join(lang_codes))

    date_seg = _build_date_segment(date_range)
    if date_seg:
        segments.append(date_seg)

    if tags:
        tag_codes = _map_labels(mapping["Tag"], tags)
        if tag_codes:
            segments.append("tag/" + ",".join(tag_codes))

    if subjects:
        subj_codes = _map_labels(mapping["Subject"], subjects)
        if subj_codes:
            segments.append("subject/" + ",".join(subj_codes))

    if industries:
        industry_values = _map_labels(mapping["Industry"], industries)
        if industry_values:
            encoded_industries = [_double_encode_value(v) for v in industry_values]
            segments.append("industry/" + ",".join(encoded_industries))

    if continents:
        cont_codes = _map_labels(mapping["Continent"], continents)
        if cont_codes:
            segments.append("continent/" + ",".join(cont_codes))

    if countries:
        country_codes = _map_labels(mapping["Country"], countries)
        if country_codes:
            segments.append("country/" + ",".join(country_codes))

    if states:
        state_codes = _map_labels(mapping["State/Province"], states)
        if state_codes:
            segments.append("state/" + ",".join(state_codes))

    path = "/".join(segments)

    query_parts = [f"pageSize={page_size}"]
    if page is not None:
        query_parts.append(f"page={page}")
    query = "&".join(query_parts)

    return f"{BASE_URL}/{path}?{query}"
