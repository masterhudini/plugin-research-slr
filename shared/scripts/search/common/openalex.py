"""OpenAlex client (controlled vocabulary + hit-count proxy) — fail-open, offline-capable.

Two roles in v1 (projekt-techniczny FR-3 / §sr-s01 / query-review):
  * ``enrich`` — pull independent controlled terms from the OpenAlex Topics API to widen recall.
  * ``count`` — a lightweight ``meta.count`` proxy for the OpenAlex corpus (one ``per_page=1``
    request), surfaced at the query gate as "OpenAlex ~N".

Both FAIL OPEN: no network, a rate-limit or any error returns the input plus a warning rather than
raising. Set ``SRAGENTS_OFFLINE=1`` (or pass ``mock=``) to stay fully offline (tests). OpenAlex
needs no key — only a polite ``mailto``. Network is stdlib ``urllib`` against ``api.openalex.org``.
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

API_ROOT = "https://api.openalex.org"
_ALLOWED_HOST = "api.openalex.org"
KEY_ENV = "OPENALEX_API_KEY"            # free token; sent as the api_key query param
CONTACT_ENV = "SRAGENTS_CONTACT_EMAIL"  # polite-pool mailto


def is_offline() -> bool:
    return os.environ.get("SRAGENTS_OFFLINE", "").strip().lower() in ("1", "true", "yes")


def _credentials(mailto: str | None, api_key: str | None) -> tuple[str | None, str | None]:
    """Explicit args win; fall back to the env vars (mirrors the inspiration provider seam)."""
    return (mailto or os.environ.get(CONTACT_ENV, "").strip() or None,
            api_key or os.environ.get(KEY_ENV, "").strip() or None)


def _http_get_json(url: str, *, timeout: float = 10.0, mailto: str | None = None) -> dict:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != _ALLOWED_HOST:
        raise ValueError(f"refusing non-allowlisted URL: {url!r}")
    agent = f"slr-search-agents (mailto:{mailto or 'unset'})"
    req = urllib.request.Request(url, headers={"User-Agent": agent})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (host allowlisted)
        return json.loads(resp.read().decode("utf-8"))


def _topics_url(query: str, mailto: str | None, api_key: str | None = None) -> str:
    params = {"search": query, "per_page": 5}
    if mailto:
        params["mailto"] = mailto
    if api_key:
        params["api_key"] = api_key
    return f"{API_ROOT}/topics?" + urllib.parse.urlencode(params)


def _count_url(expression: str, mailto: str | None, api_key: str | None = None) -> str:
    params = {"filter": f"title_and_abstract.search:{expression}", "per_page": 1}
    if mailto:
        params["mailto"] = mailto
    if api_key:
        params["api_key"] = api_key
    return f"{API_ROOT}/works?" + urllib.parse.urlencode(params)


def enrich(synonym_table: dict, *, mailto: str | None = None, api_key: str | None = None,
           mock: dict | None = None) -> dict:
    """Return an ``enriched_synonym_table@1`` payload: existing terms tagged ``llm`` plus, when
    reachable, OpenAlex topic terms tagged ``openalex``. Fail-open on any network problem.

    ``mock`` maps ``concept_id -> [{"term","topic_ids"?}, ...]`` (or ``concept_id -> [str, ...]``)
    to inject deterministic OpenAlex terms without a network call (tests/offline).
    """
    warnings: list[str] = []
    out_concepts = []
    mailto, api_key = _credentials(mailto, api_key)
    offline = is_offline() and mock is None
    if offline:
        warnings.append("openalex enrich skipped: offline mode (SRAGENTS_OFFLINE)")
    elif mock is None and not api_key:
        warnings.append(f"no OpenAlex API token ({KEY_ENV}); trying keyless — "
                        "requests may be rate-limited or rejected")

    for concept in synonym_table.get("concepts", []):
        cid = concept["concept_id"]
        terms = []
        seen = set()
        for t in concept.get("terms", []):
            key = t.get("term")
            if key in seen:
                continue
            seen.add(key)
            terms.append({**t, "provenance": t.get("provenance", "llm")})

        extra = _resolve_openalex_terms(cid, concept, mock, offline, mailto, api_key, warnings)
        for term, topic_ids in extra:
            if term in seen:
                continue
            seen.add(term)
            entry = {"term": term, "kind": "synonym", "provenance": "openalex"}
            if topic_ids:
                entry["openalex_topic_ids"] = topic_ids
            terms.append(entry)

        out_concepts.append({"concept_id": cid, "terms": terms})

    return {"task_id": synonym_table.get("task_id"), "concepts": out_concepts,
            "warnings": warnings}


def _resolve_openalex_terms(cid, concept, mock, offline, mailto, api_key, warnings):
    """Yield ``(term, topic_ids)`` pairs from a mock or a live Topics query. Fail-open."""
    if mock is not None:
        pairs = []
        for item in mock.get(cid, []):
            if isinstance(item, str):
                pairs.append((item, []))
            elif isinstance(item, dict) and item.get("term"):
                pairs.append((item["term"], item.get("topic_ids", [])))
        return pairs
    if offline:
        return []
    label = concept.get("label") or cid
    try:
        data = _http_get_json(_topics_url(label, mailto, api_key), mailto=mailto)
        pairs = []
        for topic in data.get("results", []):
            name = topic.get("display_name")
            tid = topic.get("id")
            if name:
                pairs.append((name, [tid] if tid else []))
        return pairs
    except Exception as exc:  # noqa: BLE001 — fail-open by design
        warnings.append(f"openalex enrich failed for {cid!r}: {type(exc).__name__}")
        return []


def count(database_queries: dict, *, mailto: str | None = None, api_key: str | None = None,
          mock: dict | None = None) -> dict:
    """Return ``{hit_counts: {openalex_total, per_concept}}`` for the OpenAlex query. Fail-open.

    ``mock`` = ``{"openalex_total": int, "per_concept": {concept_id: int}}`` for offline tests.
    """
    if mock is not None:
        return {"hit_counts": {"openalex_total": mock.get("openalex_total"),
                               "per_concept": mock.get("per_concept", {})}}
    mailto, api_key = _credentials(mailto, api_key)
    expr = None
    for q in database_queries.get("queries", []):
        if q.get("database") == "openalex":
            expr = q.get("query_string")
            break
    if expr is None or is_offline():
        return {"hit_counts": {"openalex_total": None, "per_concept": {}},
                "warning": "openalex count unavailable (offline or no openalex query)"}
    try:
        data = _http_get_json(_count_url(expr, mailto, api_key), mailto=mailto)
        total = (data.get("meta") or {}).get("count")
        return {"hit_counts": {"openalex_total": total, "per_concept": {}}}
    except Exception as exc:  # noqa: BLE001 — fail-open by design
        return {"hit_counts": {"openalex_total": None, "per_concept": {}},
                "warning": f"openalex count failed: {type(exc).__name__}"}
