"""Banco de pruebas del motor musical.

Uso:
    python bench/evaluate.py                 # corpus sintético (siempre disponible)
    python bench/evaluate.py --corpus DIR    # corpus real con referencias humanas

Corpus real: por cada canción ``nombre.(wav|mp3|flac...)`` puede haber
``nombre.chords.lab`` (inicio fin acorde, sintaxis Harte o cifrado americano),
``nombre.beats.txt`` (tiempo [nº de pulso en compás]) y ``nombre.sections.lab``.
Usar solo audio propio o con licencia adecuada (ver bench/README.md).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import mir_eval
import numpy as np

from kbls_engine.analysis.harmony import compute_features, recognize_chords
from kbls_engine.analysis.key import estimate_key
from kbls_engine.analysis.rhythm import analyze_rhythm
from kbls_engine.audio.decode import ANALYSIS_SR, SUPPORTED_EXTENSIONS, load_audio
from kbls_engine.testing import synth
from kbls_engine.theory.chords import SHARP_NAMES, make_symbol, to_mir_eval


def _est_chords(ev):
    iv = np.array([[e.start, e.end] for e in ev])
    lab = ["N" if e.is_nc else to_mir_eval(make_symbol(e.root, e.suffix, e.bass)) for e in ev]
    return iv, lab


def evaluate_one(name, y, sr, ref_beats=None, ref_down=None, ref_chords=None, ref_bpm=None, ref_meter=None):
    t0 = time.perf_counter()
    r = analyze_rhythm(y, sr)
    f = compute_features(y, sr, r.beats, r.beat_in_bar)
    ev = recognize_chords(f)
    k = estimate_key(f.chroma.sum(axis=1), ev, r.downbeats)
    dt = time.perf_counter() - t0
    row = {"song": name, "dur_s": round(len(y) / sr, 1), "proc_s": round(dt, 2),
           "rtf": round(dt / (len(y) / sr), 3), "bpm": r.bpm, "meter": f"{r.meter[0]}/{r.meter[1]}",
           "key": f"{SHARP_NAMES[k.tonic]} {k.mode}"}
    if ref_bpm:
        row["bpm_ok"] = abs(r.bpm - ref_bpm) / ref_bpm < 0.04
    if ref_meter:
        row["meter_ok"] = tuple(r.meter) == tuple(ref_meter)
    if ref_beats is not None:
        row["beat_F"] = round(mir_eval.beat.f_measure(mir_eval.beat.trim_beats(ref_beats),
                                                       mir_eval.beat.trim_beats(r.beats)), 3)
    if ref_down is not None:
        row["downbeat_F"] = round(mir_eval.beat.f_measure(mir_eval.beat.trim_beats(ref_down),
                                                           mir_eval.beat.trim_beats(r.downbeats)), 3)
    if ref_chords is not None:
        est_iv, est_lab = _est_chords(ev)
        sc = mir_eval.chord.evaluate(ref_chords[0], ref_chords[1], est_iv, est_lab)
        row.update({"wcsr_majmin": round(sc["majmin"], 3), "wcsr_sevenths": round(sc["sevenths"], 3),
                    "seg": round(sc["seg"], 3)})
    return row


def synthetic_corpus():
    S = synth
    yield "pop_100", S.pop_song(100), (4, 4)
    yield "balada_68", S.pop_song(68, seed=3), (4, 4)
    yield "rock_140", S.pop_song(140, seed=4), (4, 4)
    yield "vals_150", S.render(S.bars(["C", "G7", "G7", "C", "F", "C", "G7", "C"] * 3, 3), bpm=150, meter=(3, 4)), (3, 4)
    yield "jazz_ii_V_I", S.render(S.bars(["Dm7", "G7", "Cmaj7", "A7", "Dm7", "G7", "Em7b5 A7", "Dm7 G7"] * 3),
                                  bpm=132), (4, 4)
    yield "folclore_6_8", S.render(S.bars(["Am", "Dm", "E7", "Am", "F", "G7", "C", "E7"] * 2, 2), bpm=62,
                                   meter=(2, 8), ternary=True, comp="sub"), (6, 8)
    yield "cambio_tempo", S.render(S.bars(["C", "F", "G", "C"] * 6), bpm=90, tempo_curve=[(48, 110)]), (4, 4)
    yield "slash_extens", S.render(S.bars(["C", "C/E", "F", "G", "Am", "D/F#", "G", "Csus4", "Fm6", "Bdim", "E7",
                                           "Am"] * 2), bpm=96), (4, 4)


def _read_lab(path: Path):
    iv, lab = [], []
    for ln in path.read_text("utf-8").splitlines():
        parts = ln.split()
        if len(parts) >= 3:
            iv.append([float(parts[0]), float(parts[1])])
            sym = parts[2]
            lab.append(sym if ":" in sym or sym == "N" else to_mir_eval(sym))
    return np.array(iv), lab


def real_corpus(d: Path):
    for audio in sorted(d.iterdir()):
        if audio.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        y = load_audio(audio, ANALYSIS_SR)
        base = audio.with_suffix("")
        refs = {}
        cl = Path(str(base) + ".chords.lab")
        if cl.exists():
            refs["ref_chords"] = _read_lab(cl)
        bt = Path(str(base) + ".beats.txt")
        if bt.exists():
            rows = [ln.split() for ln in bt.read_text().splitlines() if ln.strip()]
            refs["ref_beats"] = np.array([float(r[0]) for r in rows])
            if all(len(r) > 1 for r in rows):
                refs["ref_down"] = np.array([float(r[0]) for r in rows if r[1] == "1"])
        yield audio.name, y, refs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus")
    ap.add_argument("--out", default="bench/out/results.json")
    a = ap.parse_args()
    rows = []
    if a.corpus:
        for name, y, refs in real_corpus(Path(a.corpus)):
            rows.append(evaluate_one(name, y, ANALYSIS_SR, **refs))
            print(rows[-1], flush=True)
    else:
        for name, s, meter in synthetic_corpus():
            rows.append(evaluate_one(name, s.y, s.sr, s.beats, s.downbeats, s.mir_eval_chords(),
                                     s.bpm, meter))
            print(rows[-1], flush=True)
    try:
        import resource
        peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    except ImportError:  # Windows
        peak_mb = None
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"rows": rows, "peak_rss_mb": peak_mb}, indent=2))
    keys = [k for k in rows[0] if k not in ("song",)]
    print("\n| canción | " + " | ".join(keys) + " |")
    print("|" + "---|" * (len(keys) + 1))
    for r in rows:
        print(f"| {r['song']} | " + " | ".join(str(r.get(k, "")) for k in keys) + " |")
    print(f"\nRAM pico: {peak_mb:.0f} MB" if peak_mb else "")


if __name__ == "__main__":
    main()
