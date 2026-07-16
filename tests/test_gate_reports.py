"""Gate reports are pre-rendered deterministically — the orchestrator only prints them."""
from __future__ import annotations

from search.common import reports

FC = {"framework": "spider", "rationale": "method-scoped question", "heterogeneity_flag": True,
      "per_question_fit": [{"question_id": "RQ1", "fits": True, "note": "clean fit"}]}
FQ = {"questions": [{"question_id": "RQ1",
                     "slots": {"sample": "teaching staff", "phenomenon": None},
                     "notes": "phenomenon under-specified"}]}
QA = {"per_question": [{"question_id": "RQ1", "atomic": True, "answerable": True,
                        "recommendations": ["name the perspective explicitly"]}],
      "overall_verdict": "solid single question"}
DQ = {"queries": [
    {"database": "scopus", "query_string": 'TITLE-ABS-KEY("machine learning")', "char_count": 33,
     "warnings": []},
    {"database": "gscholar", "query_string": '"machine learning"', "char_count": 18,
     "warnings": ["google scholar: truncated"]},
]}


def test_framework_gate_report_carries_everything_decision_relevant():
    md = reports.framework_gate(FC, FQ, QA)
    assert "`spider`" in md and "heterogeneity flagged" in md
    assert "method-scoped question" in md                       # rationale
    assert "| sample | teaching staff |" in md                  # slot table
    assert "| phenomenon | — |" in md                           # null slot visible
    assert "name the perspective explicitly" in md              # recommendation verbatim
    assert "solid single question" in md                        # verdict


def test_scope_gate_report_lists_concepts_and_decisions():
    md = reports.scope_gate({"concepts": [
        {"concept_id": "c1", "label": "adolescents", "query_block": True}], "notes": "merged"})
    assert "| c1 | adolescents | yes |" in md
    assert "databases" in md and "screening" in md
    assert "No seed papers yet" in md


def test_query_gate_report_has_copyable_query_strings():
    md = reports.query_gate({**DQ, "hit_counts": {"openalex_total": 1234},
                             "warnings": ["google scholar: truncated"]})
    assert 'TITLE-ABS-KEY("machine learning")' in md
    assert md.count("```") == 4                                 # each query in its own fence
    assert "OpenAlex ~1234" in md and "proxy" in md
    assert "google scholar: truncated" in md


def test_seed_and_search_gate_reports():
    md = reports.seed_gate(DQ, "Provide 3-5 PDFs")
    assert "Provide 3-5 PDFs" in md and "scopus" in md
    cov = {"summary": {"covered": 1, "total": 2}, "per_seed": [
        {"seed_id": "a.pdf", "covered": True, "uncovered_concepts": []},
        {"seed_id": "b.pdf", "covered": False, "uncovered_concepts": ["c1"]}]}
    audit = {"per_query": [{"database": "scopus", "events": [
        {"state": "systemCreated"}, {"state": "userAccepted"}]}]}
    md = reports.search_gate(DQ, cov, audit)
    assert "1/2" in md.replace(" ", "").replace("—", "") or "1/2 seeds" in md or "1/2" in md
    assert "| b.pdf | NO | c1 |" in md
    assert "systemCreated → userAccepted" in md
    assert "iterate_synonyms" in md


def test_gate_prepare_tools_return_report_markdown(sragents_tmp):
    from core import artifacts
    from mcp import search_server
    dq_ref = artifacts.store("produced/database_queries.json",
                             {"task_id": "t", "query_mode": "unified", **DQ})
    out = search_server.DISPATCH["search_seed_gate_prepare"]({"database_queries_ref": dq_ref})
    assert out["report_markdown"].startswith("## Seed gate")
    assert out["orchestrator_instruction"] == reports.PRINT_INSTRUCTION
    out = search_server.DISPATCH["search_query_gate_prepare"]({"database_queries_ref": dq_ref})
    assert "```" in out["report_markdown"]
    assert "VERBATIM" in out["orchestrator_instruction"]
