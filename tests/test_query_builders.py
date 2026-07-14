"""F9: per-database syntax adapters (sr-s03) — pure render functions, no store needed."""
from __future__ import annotations

import importlib

PLAN = {
    "task_id": "t-qb",
    "blocks": [
        {"concept_id": "c_int", "or_terms": ['"machine learning"', "ML", "deep learning".replace(" ", " ")]},
        {"concept_id": "c_pop", "or_terms": ["education"]},
    ],
    "exclusions": ["surgery", "animal models"],
    "filters": {"date_from": "2015", "date_to": "2020"},
}
# normalize: multiword or_terms arrive pre-quoted from the boolean builder
PLAN["blocks"][0]["or_terms"] = ['"machine learning"', "ML", '"deep learning"']


def _mod():
    return importlib.import_module("search.nodes.sr-s03-build-queries")


def test_scopus_syntax():
    res = _mod().render_scopus(PLAN)
    q = res["query_string"]
    assert q.startswith("TITLE-ABS-KEY(")
    assert '("machine learning" OR ML OR "deep learning") AND education' in q
    assert 'AND NOT (surgery OR "animal models")' in q      # NOT layer inside the field search
    assert q.endswith("AND PUBYEAR > 2014")                  # date_from 2015 -> PUBYEAR > 2014
    assert res["database"] == "scopus"
    assert res["char_count"] == len(q)
    assert res["warnings"] == []


def test_wos_syntax():
    q = _mod().render_wos(PLAN)["query_string"]
    assert q.startswith("TS=(")
    assert q.endswith("AND PY=(2015-2020)")


def test_wos_open_ended_dates():
    plan = {**PLAN, "filters": {"date_from": "2015"}}
    assert "PY=(2015-" in _mod().render_wos(plan)["query_string"]
    plan = {**PLAN, "filters": {}}
    assert "PY=" not in _mod().render_wos(plan)["query_string"]


def test_gscholar_simplified_with_not_warning():
    res = _mod().render_gscholar(PLAN)
    q = res["query_string"]
    assert "TITLE-ABS-KEY" not in q and "TS=" not in q       # no field syntax
    assert q.startswith('("machine learning" OR ML OR "deep learning") education')
    assert "-surgery" in q and '-"animal models"' in q       # NOT approximated with '-'
    assert any("NOT approximated" in w for w in res["warnings"])


def test_gscholar_truncates_to_256_with_warning():
    long_plan = {"task_id": "t", "blocks": [
        {"concept_id": f"c{i}", "or_terms": [f'"very long multi word phrase number {i}"']}
        for i in range(12)
    ], "exclusions": [], "filters": {}}
    res = _mod().render_gscholar(long_plan)
    assert len(res["query_string"]) <= 256
    assert any("truncated to 256" in w for w in res["warnings"])


def test_openalex_plain_expression():
    q = _mod().render_openalex(PLAN)["query_string"]
    assert q.startswith('("machine learning" OR ML OR "deep learning") AND education')
    assert "TITLE-ABS-KEY" not in q


def test_single_term_block_needs_no_parens():
    plan = {"task_id": "t", "blocks": [{"concept_id": "c", "or_terms": ["education"]}],
            "exclusions": [], "filters": {}}
    assert _mod().render_scopus(plan)["query_string"] == "TITLE-ABS-KEY(education)"


def test_empty_plan_renders_empty_and_skips_not():
    plan = {"task_id": "t", "blocks": [], "exclusions": ["surgery"], "filters": {}}
    for render in (_mod().render_scopus, _mod().render_wos, _mod().render_openalex):
        assert "NOT" not in render(plan)["query_string"]
