import mir_eval
import numpy as np
import pytest

from kbls_engine.analysis.harmony import compute_features, recognize_chords
from kbls_engine.analysis.key import estimate_key
from kbls_engine.analysis.rhythm import analyze_rhythm
from kbls_engine.testing.synth import bars, pop_song, render
from kbls_engine.theory.chords import SHARP_NAMES, make_symbol, to_mir_eval


def _analyze(s):
    r = analyze_rhythm(s.y, s.sr)
    f = compute_features(s.y, s.sr, r.beats, r.beat_in_bar)
    return r, f, recognize_chords(f)


def _scores(s, ev):
    est_iv = np.array([[e.start, e.end] for e in ev])
    est = ["N" if e.is_nc else to_mir_eval(make_symbol(e.root, e.suffix, e.bass)) for e in ev]
    ref_iv, ref = s.mir_eval_chords()
    return mir_eval.chord.evaluate(ref_iv, ref, est_iv, est)


CASES = {
    "pop": (pop_song(), 0.95, 0.95),
    "jazz": (render(bars(["Dm7", "G7", "Cmaj7", "Cmaj7", "Em7b5", "A7", "Dm7", "G7"] * 2), bpm=120), 0.95, 0.95),
    "slash": (render(bars(["C", "C/E", "F", "G", "Am", "D/F#", "G", "Csus4", "Fm6", "Bdim", "E7", "Am"]), bpm=96),
              0.95, 0.85),
}


@pytest.mark.parametrize("name", list(CASES))
def test_chord_accuracy(name):
    s, majmin, sev = CASES[name]
    _, _, ev = _analyze(s)
    sc = _scores(s, ev)
    assert sc["majmin"] >= majmin, sc
    assert sc["sevenths"] >= sev, sc


def test_inversion_detected():
    s = render(bars(["C", "C/E", "F", "G"] * 3), bpm=96)
    _, _, ev = _analyze(s)
    syms = {make_symbol(e.root, e.suffix, e.bass) for e in ev if not e.is_nc}
    assert "C/E" in syms


def test_confidence_range_and_no_invented_ninths():
    s = render(bars(["C", "Am", "F", "G"] * 4), bpm=100)
    _, _, ev = _analyze(s)
    assert all(0.0 <= e.confidence <= 1.0 for e in ev)
    assert not any(e.suffix in ("9", "add9", "maj9", "m9") for e in ev)


@pytest.mark.parametrize("prog,tonic,mode", [
    (["Dm7", "G7", "Cmaj7", "Cmaj7"] * 4, "C", "major"),
    (["Em", "C", "D", "Em", "Am", "B7", "Em", "Em"] * 2, "E", "minor"),
    (["Bb", "Gm", "Eb", "F7", "Bb", "Eb", "F", "Bb"] * 2, "A#", "major"),
])
def test_key(prog, tonic, mode):
    s = render(bars(prog), bpm=110)
    r, f, ev = _analyze(s)
    k = estimate_key(f.chroma.sum(axis=1), ev, r.downbeats)
    assert (SHARP_NAMES[k.tonic], k.mode) == (tonic, mode)


def test_modulation():
    s = render(bars(["C", "Am", "F", "G", "C", "F", "G7", "C"] * 3 + ["D", "Bm", "G", "A", "D", "G", "A7", "D"] * 3),
               bpm=120)
    r, f, ev = _analyze(s)
    k = estimate_key(f.chroma.sum(axis=1), ev, r.downbeats, window_bars=8)
    assert [(SHARP_NAMES[t], m) for _, t, m, _ in k.modulations] == [("C", "major"), ("D", "major")]
    assert abs(k.modulations[1][0] - 48.0) < 2.5
