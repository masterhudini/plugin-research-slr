"""Append-only diagnostic trail for one graph run — the raw material for the PRISMA-S log.

Separate from state: state says WHAT the state is now; the log says WHAT happened and WHEN. Every
node appends one line per action, so a stuck or wrong run can be reconstructed step by step. A
fresh log file is created per run (named from graph + run id). It NEVER feeds the product.

Each entry: ``{ts, run_id, node, action, status, detail}``. ``span`` entries additionally carry a
measured duration (a tool dispatch, a nested ``codex exec``). Pure stdlib.
"""
from __future__ import annotations

import json
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from . import paths


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class Log:
    """Append-only run log. One instance per graph run."""

    def __init__(self, graph_id: str, run_id: str | None = None, log_dir: Path | None = None):
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.graph_id = graph_id
        self.dir = Path(log_dir) if log_dir else paths.logs_dir()
        safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in graph_id)
        self.path = self.dir / f"run-{safe}-{self.run_id}.log"

    def append(self, node: str, action: str, *, status: str = "ok",
               detail: dict | None = None) -> dict:
        entry = {
            "ts": _now_iso(),
            "run_id": self.run_id,
            "node": node,
            "action": action,
            "status": status,
            "detail": detail or {},
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def span(self, node: str, action: str, *, kind: str = "op", duration_ms: float = 0.0,
             status: str = "ok", detail: dict | None = None) -> dict:
        """Record one measured duration. ``kind`` is agent|reviewer|tool|gate|node|op."""
        return self.append(node, "span", status=status,
                           detail={"kind": kind, "name": action,
                                   "duration_ms": round(float(duration_ms), 1), **(detail or {})})

    @contextmanager
    def timed(self, node: str, action: str, *, kind: str = "op", detail: dict | None = None):
        """Bracket a SYNCHRONOUS unit (tool dispatch, nested codex exec) and log its span."""
        t0 = time.perf_counter()
        status = "ok"
        try:
            yield
        except BaseException:
            status = "failed"
            raise
        finally:
            self.span(node, action, kind=kind,
                      duration_ms=(time.perf_counter() - t0) * 1000.0, status=status, detail=detail)

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line)
                for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]


def open_log(graph_id: str, run_id: str | None = None, log_dir: Path | None = None) -> Log:
    return Log(graph_id, run_id=run_id, log_dir=log_dir)
