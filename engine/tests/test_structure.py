import mir_eval
import numpy as np

from kbls_engine.analysis.harmony import compute_features, recognize_chords
from kbls_engine.analysis.rhythm import analyze_rhythm
from kbls_engine.analysis.structure import segment
from kbls_engine.pipeline import _beat_labels


def test_sections_from_repetition(pop):
    s = pop
    r = analyze_rhythm(s.y, s.sr)
    f = compute_features(s.y, s.sr, r.beats, r.beat_in_bar)
    ev = recognize_chords(f)
    secs = segment(f.beat_chroma, r.beat_in_bar, r.beats, len(s.y) / s.sr, beat_labels=_beat_labels(ev, r.beats))
    ref = np.array([[a, b] for a, b, _ in s.sections])
    est = np.array([[x.start, x.end] for x in secs])
    assert mir_eval.segment.detection(ref, est, window=0.5, trim=True)[2] >= 0.9
    # bloques repetidos comparten letra; etiquetas son sugerencias
    clusters = [x.cluster for x in secs]
    assert clusters[1] == clusters[3] and clusters[2] == clusters[4] and clusters[0] == clusters[-1]
    assert all(x.suggested for x in secs)
    assert secs[0].type == "intro" and secs[-1].type == "outro"
