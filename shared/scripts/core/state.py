"""Minimal resumable graph state for the SLR search run.

Deliberately smaller than the inspiration state (no per-field fact wrapping): the search graph
tracks a ``task_id``, the map of produced artifact refs (``{artifact_name: ref}``), the current
``phase``, and a ``resume_token`` for pause/resume at user-gates. A checkpoint is a JSON file under
``.sragents/drafts/`` keyed by the resume token so a gate can pause and a later turn can reload.
Pure stdlib.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import paths

STATE_SCHEMA = "search_state@1"


@dataclass
class State:
    task_id: str
    refs: dict[str, str] = field(default_factory=dict)
    phase: str = "collecting"
    resume_token: str | None = None
    graph_id: str = "search"
    iterations: dict[str, int] = field(default_factory=dict)
    cursor: int = 0                 # position in the graph sequence (for pause/resume)
    execution_profile: str = "search_v1"  # selects execution_profiles.skip_nodes for this run

    def put(self, name: str, ref: str) -> None:
        """Record the artifact ref produced under logical ``name`` (e.g. ``framed_question@1``)."""
        self.refs[name] = ref

    def get(self, name: str) -> str | None:
        return self.refs.get(name)

    def bump_iteration(self, key: str) -> int:
        """Increment and return an iteration counter (e.g. coverage route_back attempts)."""
        self.iterations[key] = self.iterations.get(key, 0) + 1
        return self.iterations[key]

    # ---- serialization ----------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "schema_version": STATE_SCHEMA,
            "task_id": self.task_id,
            "graph_id": self.graph_id,
            "refs": dict(self.refs),
            "phase": self.phase,
            "resume_token": self.resume_token,
            "iterations": dict(self.iterations),
            "cursor": self.cursor,
            "execution_profile": self.execution_profile,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "State":
        return cls(
            task_id=data["task_id"],
            refs=dict(data.get("refs", {})),
            phase=data.get("phase", "collecting"),
            resume_token=data.get("resume_token"),
            graph_id=data.get("graph_id", "search"),
            iterations=dict(data.get("iterations", {})),
            cursor=data.get("cursor", 0),
            execution_profile=data.get("execution_profile", "search_v1"),
        )

    # ---- checkpointing (pause/resume) -------------------------------------

    @staticmethod
    def _checkpoint_path(token: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in token)
        return paths.drafts_dir() / f"search.{safe}.state.json"

    def save_checkpoint(self) -> str:
        """Persist the state under a fresh-or-existing resume token; return the token."""
        if not self.resume_token:
            self.resume_token = uuid.uuid4().hex
        path = self._checkpoint_path(self.resume_token)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
        return self.resume_token

    @classmethod
    def load_checkpoint(cls, token: str) -> "State":
        """Reload a checkpoint by resume token. Raises ``FileNotFoundError`` if absent."""
        path = cls._checkpoint_path(token)
        if not path.exists():
            raise FileNotFoundError(f"no checkpoint for resume token {token!r} ({path})")
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
