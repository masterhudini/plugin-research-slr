"""F9: OpenAlex client — mock Topics/count, fail-open behaviour, host allowlist."""
from __future__ import annotations

import pytest

from search.common import openalex

TABLE = {"task_id": "t-oa", "concepts": [
    {"concept_id": "c_int", "label": "mindfulness",
     "terms": [{"term": "mindfulness", "kind": "synonym"}, {"term": "MBSR", "kind": "acronym"}]},
    {"concept_id": "c_pop", "label": "adolescents",
     "terms": [{"term": "adolescents", "kind": "synonym"}]},
]}


def test_enrich_with_topics_mock_adds_provenance_tagged_terms():
    mock = {"c_int": [{"term": "Mindfulness-Based Interventions", "topic_ids": ["T10556"]}],
            "c_pop": ["adolescents", "youth"]}          # first one duplicates an existing term
    out = openalex.enrich(TABLE, mock=mock)
    assert out["task_id"] == "t-oa"
    c_int = next(c for c in out["concepts"] if c["concept_id"] == "c_int")
    added = [t for t in c_int["terms"] if t["provenance"] == "openalex"]
    assert added == [{"term": "Mindfulness-Based Interventions", "kind": "synonym",
                      "provenance": "openalex", "openalex_topic_ids": ["T10556"]}]
    assert all(t["provenance"] == "llm" for t in c_int["terms"][:2])   # originals tagged llm
    c_pop = next(c for c in out["concepts"] if c["concept_id"] == "c_pop")
    terms = [t["term"] for t in c_pop["terms"]]
    assert terms == ["adolescents", "youth"]            # duplicate dropped, new term appended


def test_enrich_offline_fails_open_with_warning(monkeypatch):
    monkeypatch.setenv("SRAGENTS_OFFLINE", "1")
    out = openalex.enrich(TABLE)
    assert any("offline" in w for w in out["warnings"])
    for before, after in zip(TABLE["concepts"], out["concepts"]):
        assert [t["term"] for t in after["terms"]] == [t["term"] for t in before["terms"]]


def test_enrich_network_error_fails_open(monkeypatch):
    monkeypatch.delenv("SRAGENTS_OFFLINE", raising=False)
    monkeypatch.setattr(openalex, "_http_get_json",
                        lambda url, **kw: (_ for _ in ()).throw(OSError("boom")))
    out = openalex.enrich(TABLE)
    assert len([w for w in out["warnings"] if "enrich failed" in w]) == 2   # one per concept
    assert [t["term"] for t in out["concepts"][0]["terms"]] == ["mindfulness", "MBSR"]


def test_count_mock_and_offline(monkeypatch):
    mock = {"openalex_total": 1234, "per_concept": {"c_int": 4000}}
    assert openalex.count({}, mock=mock)["hit_counts"]["openalex_total"] == 1234
    monkeypatch.setenv("SRAGENTS_OFFLINE", "1")
    res = openalex.count({"queries": [{"database": "openalex", "query_string": "x"}]})
    assert res["hit_counts"]["openalex_total"] is None
    assert "unavailable" in res["warning"]


def test_count_without_openalex_query_fails_open(monkeypatch):
    monkeypatch.delenv("SRAGENTS_OFFLINE", raising=False)
    res = openalex.count({"queries": [{"database": "scopus", "query_string": "x"}]})
    assert res["hit_counts"]["openalex_total"] is None


def test_http_allowlist_rejects_other_hosts():
    for url in ("https://evil.example.com/topics", "http://api.openalex.org/topics"):
        with pytest.raises(ValueError, match="allowlisted"):
            openalex._http_get_json(url)


def test_urls_carry_mailto_and_api_key():
    url = openalex._topics_url("mindfulness", "me@example.com", "tok123")
    assert "mailto=me%40example.com" in url and "api_key=tok123" in url
    url = openalex._count_url("x AND y", None, "tok123")
    assert "api_key=tok123" in url and "mailto" not in url


def test_credentials_fall_back_to_env(monkeypatch):
    monkeypatch.setenv(openalex.CONTACT_ENV, "env@example.com")
    monkeypatch.setenv(openalex.KEY_ENV, "envtok")
    assert openalex._credentials(None, None) == ("env@example.com", "envtok")
    assert openalex._credentials("me@x.pl", "explicit") == ("me@x.pl", "explicit")


def test_enrich_warns_when_keyless(monkeypatch):
    monkeypatch.delenv(openalex.KEY_ENV, raising=False)
    monkeypatch.delenv("SRAGENTS_OFFLINE", raising=False)
    monkeypatch.setattr(openalex, "_http_get_json",
                        lambda url, **kw: (_ for _ in ()).throw(OSError("boom")))
    out = openalex.enrich(TABLE)
    assert any(openalex.KEY_ENV in w for w in out["warnings"])
