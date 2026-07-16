"""Deterministic, pre-rendered markdown reports for the five user-gates.

The first live runs showed the orchestrator asking for gate decisions WITHOUT rendering the
report (option labels are too small to carry decompositions or query strings). Instructing the
LLM to "render first" proved unreliable — so, per the project's determinism rule, the rendering
itself is mechanics: every gate ``prepare`` returns a ready ``report_markdown`` and the
orchestrator's only job is to print it verbatim before asking. Pure stdlib.
"""
from __future__ import annotations

# Rides in every gate-prepare RESULT so even an orchestrator running with a stale skill version
# sees it at call time.
PRINT_INSTRUCTION = ("REQUIRED: print the report_markdown field VERBATIM to the user as normal "
                     "message text BEFORE asking for the gate decision. Do not summarize it and "
                     "do not fold it into the decision prompt's option labels.")


def gate_payload(report_markdown: str, **extra) -> dict:
    """Assemble a gate-prepare result: the pre-rendered report + the print instruction + extras."""
    return {"report_markdown": report_markdown,
            "orchestrator_instruction": PRINT_INSTRUCTION, **extra}


def _val(value) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return "yes" if value else "NO"
    return str(value)


def _table(headers: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(_val(c) for c in row) + " |" for row in rows]
    return out


def framework_gate(framework_choice: dict, framed_question: dict, question_analysis: dict) -> str:
    fc, fq, qa = framework_choice or {}, framed_question or {}, question_analysis or {}
    lines = ["## Framework gate report", ""]
    flag = "  ⚠ heterogeneity flagged" if fc.get("heterogeneity_flag") else ""
    lines += [f"**Framework:** `{fc.get('framework', '?')}`{flag}", "",
              f"**Rationale:** {_val(fc.get('rationale'))}", ""]
    fits = fc.get("per_question_fit") or []
    if fits:
        lines += ["**Per-question fit:**"]
        lines += _table(["question", "fits", "note"],
                        [[f.get("question_id"), f.get("fits"), f.get("note", "")] for f in fits])
        lines.append("")
    for q in fq.get("questions", []):
        lines.append(f"### Decomposition — {q.get('question_id', '?')}")
        lines += _table(["slot", "value"], sorted((q.get("slots") or {}).items()))
        if q.get("notes"):
            lines.append(f"_notes: {q['notes']}_")
        lines.append("")
    lines.append("### Question analysis")
    for p in qa.get("per_question", []):
        lines.append(f"- **{_val(p.get('question_id'))}** — atomic: {_val(p.get('atomic'))}, "
                     f"answerable: {_val(p.get('answerable'))}")
        for rec in p.get("recommendations") or []:
            lines.append(f"  - {rec}")
    lines += ["", f"**Analyst verdict:** {_val(qa.get('overall_verdict'))}"]
    return "\n".join(lines)


def scope_gate(consolidated: dict) -> str:
    con = consolidated or {}
    lines = ["## Scope gate report", "", "**Consolidated review concepts:**"]
    lines += _table(["concept_id", "label", "query_block"],
                    [[c.get("concept_id"), c.get("label"), c.get("query_block")]
                     for c in con.get("concepts", [])])
    if con.get("notes"):
        lines += ["", f"_consolidator notes: {con['notes']}_"]
    lines += ["", "Decide now: **databases** (scopus / wos / gscholar / openalex), "
                  "**eligibility filters that enter the query** (dates, languages, doc types) and "
                  "**criteria that stay on screening** (population/context checks). "
                  "NOT-exclusions come later, at the query gate. No seed papers yet."]
    return "\n".join(lines)


def query_gate(review: dict, term_provenance: dict | None = None) -> str:
    rev = review or {}
    lines = ["## Query gate report", ""]
    for q in rev.get("queries", []):
        lines += [f"### {q.get('database', '?')}  ({_val(q.get('char_count'))} chars)",
                  "```", _val(q.get("query_string")), "```", ""]
    hits = rev.get("hit_counts") or {}
    if hits.get("openalex_total") is not None:
        lines += [f"**Estimated hits:** OpenAlex ~{hits['openalex_total']} "
                  "(OpenAlex corpus proxy — not a Scopus/WoS number)", ""]
    warnings = rev.get("warnings") or []
    if warnings:
        lines += ["**Warnings:**"] + [f"- {w}" for w in warnings] + [""]
    if term_provenance:
        lines += ["**Term provenance:** " + ", ".join(
            f"{cid}: {src}" for cid, src in term_provenance.items()), ""]
    lines.append("Decide: `approve`, or a structural edit (`add_terms` / `remove_terms` / "
                 "`add_exclusion` / `toggle_query_block`) — edits regenerate the query for every "
                 "database and are audited.")
    return "\n".join(lines)


def seed_gate(query_snapshot: dict, prompt: str) -> str:
    dq = query_snapshot or {}
    lines = ["## Seed gate — the approved review query", ""]
    for q in dq.get("queries", []):
        lines += [f"**{q.get('database', '?')}**", "```", _val(q.get("query_string")), "```", ""]
    lines.append(_val(prompt))
    return "\n".join(lines)


def search_gate(database_queries: dict, coverage_report: dict, query_audit: dict) -> str:
    dq, cov, audit = database_queries or {}, coverage_report or {}, query_audit or {}
    lines = ["## Search gate report (exit)", "", "### Final queries"]
    for q in dq.get("queries", []):
        lines += [f"**{q.get('database', '?')}**", "```", _val(q.get("query_string")), "```", ""]
    summary = cov.get("summary") or {}
    lines += [f"### Seed coverage — {_val(summary.get('covered'))}/{_val(summary.get('total'))} "
              "seeds covered"]
    rows = [[s.get("seed_id"), s.get("covered"),
             ", ".join(s.get("uncovered_concepts") or []) or "—"]
            for s in cov.get("per_seed", [])]
    if rows:
        lines += _table(["seed", "covered", "uncovered concepts"], rows)
    per_query = audit.get("per_query") or []
    if per_query:
        lines += ["", "### Query audit"]
        for bucket in per_query:
            states = " → ".join(e.get("state", "?") for e in bucket.get("events", []))
            lines.append(f"- {bucket.get('database', '?')}: {states}")
    lines += ["", "Decide `coverage_gap_handling`: `accept_gaps` (approve as-is), "
                  "`iterate_synonyms` (broaden under-covered concepts and rebuild), or `abort`."]
    return "\n".join(lines)
