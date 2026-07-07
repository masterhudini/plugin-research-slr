"""Locate agents/skills by NAME (◑ trimmed subset).

Directory placement is organisational only — components are addressed by name so the orchestrator
can spawn an agent without hardcoding a path. Pure stdlib.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def agent_path(name: str, *, root: str | Path | None = None) -> Path:
    """Absolute path to ``agents/<name>.md``. Does not check existence (graph_check does)."""
    return Path(root or ROOT) / "agents" / f"{name}.md"


def skill_dir(name: str, *, root: str | Path | None = None) -> Path:
    """Absolute path to ``skills/<name>/`` (the dir containing SKILL.md)."""
    return Path(root or ROOT) / "skills" / name
