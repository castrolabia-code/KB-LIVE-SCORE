import json
from pathlib import Path

import pytest

from kbls_engine.theory.chords import (
    ChordParseError, parse_chord, pc_of, semitones_between, transpose_chord, transpose_key,
)

FIX = json.loads((Path(__file__).parents[2] / "spec/fixtures/transpose_cases.json").read_text("utf-8"))


@pytest.mark.parametrize("case", FIX["cases"], ids=lambda c: f"{c['in']}{c['semitones']:+d}")
def test_transpose_fixture(case):
    key = (pc_of(case["key"][0]), case["key"][1]) if case["key"] else None
    assert transpose_chord(case["in"], case["semitones"], case["prefer"], key) == case["out"]


@pytest.mark.parametrize("case", FIX["keys"], ids=lambda c: f"{c['tonic']}{c['mode']}{c['semitones']:+d}")
def test_transpose_key_fixture(case):
    assert transpose_key(case["tonic"], case["mode"], case["semitones"], case["prefer"]) == case["out"]


def test_parse_aliases_and_bass():
    c = parse_chord("Bbø7/Ab")
    assert (c.root, c.suffix, c.bass) == (10, "m7b5", 8)
    assert parse_chord("C6/9").bass is None and parse_chord("C6/9").suffix == "6/9"
    assert parse_chord("E-7").suffix == "m7"
    assert parse_chord("CΔ7").pitch_classes == (0, 4, 7, 11)


def test_roundtrip_all_keys_all_qualities():
    from kbls_engine.theory.chords import QUALITIES, SHARP_NAMES
    for root in SHARP_NAMES:
        for q in QUALITIES:
            sym = root + q
            for n in range(-12, 13):
                up = transpose_chord(sym, n, "sharp")
                back = transpose_chord(up, -n, "sharp")
                assert back == sym, (sym, n, up, back)
                assert parse_chord(up).suffix == q


@pytest.mark.parametrize("bad", ["", "H7", "N.C.", "xyz"])
def test_invalid(bad):
    with pytest.raises(ChordParseError):
        parse_chord(bad)


def test_semitones_between():
    assert semitones_between("C", "D") == 2
    assert semitones_between("C", "Bb") == -2
    assert semitones_between("A", "Eb") == 6
