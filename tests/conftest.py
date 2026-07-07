"""Shared pytest fixtures. Puts ``shared/scripts`` on sys.path and isolates runtime dirs to tmp."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "shared" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


@pytest.fixture()
def sragents_tmp(tmp_path, monkeypatch):
    """Point runtime + knowledge dirs at an isolated tmp tree for the duration of a test."""
    monkeypatch.setenv("SRAGENTS_HOME", str(tmp_path / ".sragents"))
    monkeypatch.setenv("SRAGENTS_KNOWLEDGE", str(tmp_path / "knowledge"))
    return tmp_path
