"""F2/F9 contract tests: registry loads clean, filenames match $id, graph refs all resolve,
representative OK/FAIL validations, and a synthesized OK/FAIL pair for EVERY contract."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import contracts, graph_check, graphs

CONTRACTS_DIR = Path(__file__).resolve().parents[1] / "shared" / "contracts"
EXPECTED_COUNT = 23


@pytest.fixture(autouse=True)
def _load():
    contracts.load_contracts()


def test_load_contracts_registers_all():
    # Re-load explicitly and assert the count.
    n = contracts.load_contracts()
    assert n == EXPECTED_COUNT
    assert len(list(CONTRACTS_DIR.glob("*.schema.json"))) == EXPECTED_COUNT


def test_every_schema_is_valid_json_with_matching_id():
    for path in sorted(CONTRACTS_DIR.glob("*.schema.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        name = path.name[: -len(".schema.json")]
        assert "$id" in schema, f"{path.name}: missing $id"
        sid_name = schema["$id"].split("@", 1)[0]
        assert sid_name == name, f"{path.name}: $id {schema['$id']!r} != filename"
        assert schema.get("x-major") == 1


def test_graph_refs_all_registered():
    m = graphs.load("search")
    errors = graph_check.check(m, registered_contracts=contracts.registered_names())
    assert errors == [], errors


# ---- representative OK/FAIL validations ----------------------------------

def test_research_questions_input_ok_and_fail():
    ok = {"task_id": "t", "questions": [{"id": "q1", "text": "does X work?"}]}
    assert contracts.validate(ok, "research_questions_input@1")["ok"]
    bad = {"task_id": "t", "questions": [{"id": "q1"}]}  # missing text
    assert not contracts.validate(bad, "research_questions_input@1")["ok"]


def test_framework_choice_enum_enforced():
    good = {"task_id": "t", "framework": "pico", "rationale": "r",
            "heterogeneity_flag": False, "per_question_fit": []}
    assert contracts.validate(good, "framework_choice@1")["ok"]
    bad = dict(good, framework="prisma")  # not in enum
    res = contracts.validate(bad, "framework_choice@1")
    assert not res["ok"] and any("enum" in e for e in res["errors"])


def test_envelope_ok_and_fail():
    ok = {"schema_version": "envelope@1", "status": "ok",
          "produced": [{"type": "framework_choice", "ref": "artifact://x.json",
                        "schema_version": "framework_choice@1"}],
          "summary": "done", "issues": []}
    assert contracts.validate_envelope(ok)["ok"]
    bad = {"status": "ok", "produced": [{"type": "x"}], "summary": "s", "issues": []}
    assert not contracts.validate_envelope(bad)["ok"]  # produced item missing ref/schema_version


def test_coverage_feedback_shape():
    ok = {"task_id": "t", "under_covered_concepts": [{"concept_id": "c1", "hint": "broaden"}]}
    assert contracts.validate(ok, "coverage_feedback@1")["ok"]
    bad = {"task_id": "t", "under_covered_concepts": [{"hint": "broaden"}]}  # missing concept_id
    assert not contracts.validate(bad, "coverage_feedback@1")["ok"]


# ---- synthesized OK/FAIL per contract (F9) --------------------------------

def _synthesize(schema: dict):
    """Build a minimal instance satisfying required + typed properties."""
    stype = schema.get("type", "object")
    if isinstance(stype, list):
        stype = stype[0]
    if "enum" in schema:
        return schema["enum"][0]
    if stype == "object":
        props = schema.get("properties", {})
        return {key: _synthesize(props.get(key, {})) for key in schema.get("required", [])}
    if stype == "array":
        items = schema.get("items")
        return [_synthesize(items)] if items else []
    return {"string": "x", "integer": 1, "number": 1.0, "boolean": True, "null": None}.get(stype, "x")


def _all_contract_ids():
    return sorted(json.loads(p.read_text(encoding="utf-8"))["$id"]
                  for p in CONTRACTS_DIR.glob("*.schema.json"))


@pytest.mark.parametrize("contract_id", _all_contract_ids())
def test_every_contract_ok_and_fail(contract_id):
    schema = json.loads((CONTRACTS_DIR / (contract_id.split("@")[0] + ".schema.json"))
                        .read_text(encoding="utf-8"))
    instance = _synthesize(schema)
    res = contracts.validate(instance, contract_id)
    assert res["ok"], f"{contract_id}: synthesized minimal instance rejected: {res['errors']}"

    required = schema.get("required", [])
    if required:                                   # FAIL case: drop one required field
        broken = dict(instance)
        broken.pop(required[0])
        assert not contracts.validate(broken, contract_id)["ok"], \
            f"{contract_id}: missing required {required[0]!r} accepted"
    props = schema.get("properties", {})
    typed = next((k for k in required if isinstance(props.get(k, {}).get("type"), str)
                  and props[k]["type"] != "string"), None)
    if typed:                                      # FAIL case: wrong type on a required field
        broken = dict(instance, **{typed: object()})
        assert not contracts.validate(broken, contract_id)["ok"], \
            f"{contract_id}: wrong type on {typed!r} accepted"
