"""artifact:// reference resolver + lazy hydration.

Graph nodes pass typed REFERENCES, not whole states — a node hydrates only the slice it needs.
A ref is ``artifact://<relpath>[#<json-pointer>]`` where ``<relpath>`` resolves under the runtime
artifacts dir and the optional RFC-6901 JSON pointer selects a sub-slice.

  artifact://drafts/framed_question.json
  artifact://drafts/framed_question.json#/questions/0

Writes are atomic and constrained to the artifact root (no absolute paths, no ``..`` escape).
Pure stdlib.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from . import paths

SCHEME = "artifact://"


def parse_ref(ref: str) -> tuple[str, str | None]:
    """Split a ref into ``(relpath, json_pointer_or_None)``."""
    if not ref.startswith(SCHEME):
        raise ValueError(f"not an artifact ref: {ref!r}")
    body = ref[len(SCHEME):]
    if "#" in body:
        relpath, pointer = body.split("#", 1)
        return relpath, pointer or None
    return body, None


def _root(base: str | Path | None) -> Path:
    return (Path(base) if base is not None else paths.artifacts_dir()).resolve()


def _constrained(relpath: str, base: str | Path | None) -> tuple[Path, Path]:
    root = _root(base)
    resolved = (root / relpath).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"artifact path escapes artifact root: {relpath!r}") from exc
    return root, resolved


def resolve_path(ref: str, base: str | Path | None = None) -> Path:
    """Absolute path for a ref, constrained to the configured artifact root.

    Reject absolute paths, ``..`` traversal and symlink resolution that would leave the store.
    Artifact refs may come from scoped input bundles and are never trusted as filesystem paths.
    """
    relpath, _ = parse_ref(ref)
    _, resolved = _constrained(relpath, base)
    return resolved


def _unescape(token: str) -> str:
    # RFC 6901: ~1 -> '/', ~0 -> '~' (order matters).
    return token.replace("~1", "/").replace("~0", "~")


def _pointer_get(doc, pointer: str):
    if pointer in ("", "/"):
        return doc
    cur = doc
    for raw in pointer.lstrip("/").split("/"):
        token = _unescape(raw)
        if isinstance(cur, list):
            cur = cur[int(token)]
        elif isinstance(cur, dict):
            cur = cur[token]
        else:
            raise KeyError(f"pointer {pointer!r} does not resolve in document")
    return cur


def hydrate(ref: str, *, base: str | Path | None = None):
    """Load the referenced JSON file and apply the pointer (full document if no pointer)."""
    relpath, pointer = parse_ref(ref)
    path = resolve_path(ref, base)
    doc = json.loads(path.read_text(encoding="utf-8"))
    return _pointer_get(doc, pointer) if pointer else doc


def ref_for(relpath: str, *, base: str | Path | None = None) -> str:
    """The ``artifact://`` ref that addresses ``relpath`` in the store (base does not change it)."""
    return f"{SCHEME}{relpath}"


def _atomic_write(path: Path, write) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        write(fd)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def store(relpath: str, obj, *, base: str | Path | None = None) -> str:
    """Atomically write ``obj`` (JSON) under a constrained artifact path; return its ref."""
    _, path = _constrained(relpath, base)

    def _write(fd: int) -> None:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(obj, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

    _atomic_write(path, _write)
    return ref_for(relpath)


def store_text(relpath: str, content: str, *, base: str | Path | None = None) -> str:
    """Atomically store a UTF-8 text artifact under the constrained artifact root."""
    if not isinstance(content, str):
        raise TypeError("text artifact content must be a string")
    _, path = _constrained(relpath, base)

    def _write(fd: int) -> None:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            if content and not content.endswith("\n"):
                handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

    _atomic_write(path, _write)
    return ref_for(relpath)


def store_bytes(relpath: str, data: bytes, *, base: str | Path | None = None) -> str:
    """Atomically store a BINARY artifact (e.g. a seed PDF) under the constrained root."""
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("binary artifact content must be bytes")
    _, path = _constrained(relpath, base)

    def _write(fd: int) -> None:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())

    _atomic_write(path, _write)
    return ref_for(relpath)


def read_bytes(ref: str, *, base: str | Path | None = None) -> bytes:
    """Read a binary artifact addressed by ``ref`` back as bytes."""
    return resolve_path(ref, base=base).read_bytes()
