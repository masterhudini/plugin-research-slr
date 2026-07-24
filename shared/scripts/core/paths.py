"""Runtime locations for a plugin's graph run.

Machine artifacts (drafts, logs, hydrated artifacts) live in the USER'S PROJECT (the cwd where
the plugin is invoked) under ``.sragents/`` so they sit with the user's work and survive across
shells — never next to the read-only installed plugin code. Override the base with
``SRAGENTS_HOME`` (tests/CI).

Seed PDFs are handled separately: they are user-inspectable copies under ``knowledge/seeds/
<task_id>/`` (NOT under ``.sragents/``), per design — a researcher can open them. That base can be
relocated for tests with ``SRAGENTS_KNOWLEDGE``. Pure stdlib.

  <project>/.sragents/
    drafts/      <graph>.state.json checkpoints (resumable graph state)
    logs/        run-<graph>-<run_id>.log files (PRISMA-S raw trail)
    artifacts/   files addressed by artifact:// refs (lazy hydration)
    config/      non-secret runtime configuration
    cache/       provider (OpenAlex) response cache
  <project>/knowledge/seeds/<task_id>/   user-inspectable seed PDFs (isolated zone)
"""
from __future__ import annotations

import os
from pathlib import Path


def home() -> Path:
    """Base dir for machine runtime artifacts, anchored to the project (cwd).

    ``SRAGENTS_HOME`` overrides (tests/CI)."""
    env = os.environ.get("SRAGENTS_HOME")
    return Path(env) if env else Path.cwd() / ".sragents"


def _ensure(d: Path) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    return d


def drafts_dir() -> Path:
    return _ensure(home() / "drafts")


def logs_dir() -> Path:
    return _ensure(home() / "logs")


def artifacts_dir() -> Path:
    return _ensure(home() / "artifacts")


def config_dir() -> Path:
    return _ensure(home() / "config")


def cache_dir() -> Path:
    return _ensure(home() / "cache")


def knowledge_home() -> Path:
    """Base dir for user-inspectable knowledge (seed PDFs). Kept OUT of ``.sragents/`` by design;
    ``SRAGENTS_KNOWLEDGE`` overrides (tests/CI)."""
    env = os.environ.get("SRAGENTS_KNOWLEDGE")
    return Path(env) if env else Path.cwd() / "knowledge"


def _safe(token: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "-" for c in token) or "task"


def knowledge_seeds_dir(task_id: str) -> Path:
    """User-inspectable seed directory ``knowledge/seeds/<task_id>/`` (isolated zone)."""
    return _ensure(knowledge_home() / "seeds" / _safe(task_id))
