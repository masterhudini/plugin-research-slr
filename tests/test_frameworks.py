"""F3 tests: framework registry loads, has 4 entries with non-empty slots + query_block flags."""
from __future__ import annotations

import json
from pathlib import Path

from search.common import framing

CONFIG = Path(__file__).resolve().parents[1] / "shared" / "config" / "frameworks.json"


def test_config_is_valid_json():
    json.loads(CONFIG.read_text(encoding="utf-8"))


def test_four_frameworks_with_non_empty_slots_and_flags():
    frameworks = framing.load_frameworks()
    assert set(frameworks) == set(framing.VALID_FRAMEWORKS)
    assert len(frameworks) == 4
    for name, spec in frameworks.items():
        slots = spec.get("slots")
        assert slots, f"{name}: slots must be non-empty"
        assert spec.get("best_for"), f"{name}: best_for must be present"
        for slot, sdef in slots.items():
            assert isinstance(sdef.get("query_block"), bool), f"{name}.{slot}: query_block flag"
            assert sdef.get("criteria"), f"{name}.{slot}: criteria text"


def test_query_block_slots_match_slr_defaults():
    # Population/Intervention-style slots are searched; Outcome/Comparison are screened.
    assert framing.query_block_slots("pico") == ["population", "intervention"]
    assert "comparison" not in framing.query_block_slots("pico")
    assert framing.query_block_slots("pico_qual") == ["population", "interest"]
    assert framing.query_block_slots("spider") == ["sample", "phenomenon_of_interest"]
    assert framing.query_block_slots("spice") == ["intervention"]


def test_framework_lookup_raises_on_unknown():
    import pytest
    with pytest.raises(KeyError):
        framing.framework("prisma")
