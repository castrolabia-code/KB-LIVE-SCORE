import mir_eval
import pytest

from kbls_engine.analysis.rhythm import analyze_rhythm
from kbls_engine.testing.synth import bars, pop_song, render


def _beat_f(ref, est):
    return mir_eval.beat.f_measure(mir_eval.beat.trim_beats(ref), mir_eval.beat.trim_beats(est))


@pytest.mark.parametrize("bpm", [70, 100, 128])
def test_tempo_beats_downbeats_44(bpm):
    s = pop_song(bpm, seed=bpm)
    r = analyze_rhythm(s.y, s.sr)
    assert abs(r.bpm - bpm) < 1.0
    assert r.meter == (4, 4)
    assert _beat_f(s.beats, r.beats) > 0.95
    assert _beat_f(s.downbeats, r.downbeats) > 0.9


def test_waltz_34():
    s = render(bars(["C", "G7", "G7", "C", "F", "C", "G7", "C"] * 3, 3), bpm=140, meter=(3, 4))
    r = analyze_rhythm(s.y, s.sr)
    assert r.meter == (3, 4)
    assert _beat_f(s.downbeats, r.downbeats) > 0.9


def test_six_eight():
    s = render(bars(["Am", "Dm", "E7", "Am"] * 4, 2), bpm=60, meter=(2, 8), ternary=True, comp="sub")
    r = analyze_rhythm(s.y, s.sr)
    assert r.meter == (6, 8)
    assert abs(r.bpm - 60) < 2
    assert _beat_f(s.downbeats, r.downbeats) > 0.9


def test_tempo_change_detected():
    s = render(bars(["C", "F", "G", "C"] * 6), bpm=90, tempo_curve=[(48, 110)])
    r = analyze_rhythm(s.y, s.sr)
    assert _beat_f(s.beats, r.beats) > 0.9
    assert len(r.tempo_changes) >= 2
    assert abs(r.tempo_changes[0][1] - 90) < 3 and abs(r.tempo_changes[-1][1] - 110) < 3
    assert abs(r.tempo_changes[-1][0] - s.beats[48]) < 3.0


def test_meter_hint_respected():
    s = pop_song(100)
    r = analyze_rhythm(s.y, s.sr, meter_hint=(3, 4))
    assert r.meter == (3, 4)


def test_double_tempo_only_when_tracker_locks():
    """Regresión de un caso real (tema con contratiempos fuertes, ~89 BPM): la prueba de
    subdivisión sugería duplicar, pero el rastreo a 178 no se enganchaba (mediana 184,6, más
    irregular) y el resultado era 185 BPM con cambios de tempo falsos."""
    import numpy as np

    from kbls_engine.analysis.rhythm import _accept_double
    rng = np.random.default_rng(0)
    single = 60 / 89.1 * (1 + 0.048 * rng.standard_normal(280))
    bad_double = 60 / 184.6 * (1 + 0.065 * rng.standard_normal(570))
    assert not _accept_double(single, bad_double, 89.1)
    good_double = 60 / 178.2 * (1 + 0.045 * rng.standard_normal(570))  # se engancha: rock en 2 y 4
    assert _accept_double(single, good_double, 89.1)
    assert not _accept_double(single, good_double[:5], 89.1)
