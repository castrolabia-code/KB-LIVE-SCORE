"""Orquestador del análisis: audio -> proyecto .kbls (versión "Original").

Cada etapa informa progreso real (0..1) y verifica cancelación entre etapas
y durante la transcripción. Los modelos pesados se cargan solo cuando se
necesitan y se liberan al terminar (equipos de 8 GB de RAM).
"""
from __future__ import annotations

import gc
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from kbls_engine import __version__
from kbls_engine.analysis.harmony import ChordEvent, compute_features, recognize_chords
from kbls_engine.analysis.key import estimate_key
from kbls_engine.analysis.rhythm import analyze_rhythm
from kbls_engine.analysis.structure import segment
from kbls_engine.audio.decode import ANALYSIS_SR, load_audio, probe
from kbls_engine.chart.layout import build_bar_grid, chords_to_records, layout_sections, new_id
from kbls_engine.lyrics.transcribe import LyricsResult, Transcriber, align_user_lyrics
from kbls_engine.project.kbls import new_project, now_iso
from kbls_engine.theory.chords import SHARP_NAMES, key_prefers_flats, make_symbol, spell

ProgressFn = Callable[[str, float], None]


class Cancelled(Exception):
    pass


@dataclass
class CancelToken:
    cancelled: bool = False

    def cancel(self) -> None:
        self.cancelled = True

    def check(self) -> None:
        if self.cancelled:
            raise Cancelled()


@dataclass
class AnalyzeOptions:
    lyrics: bool = True
    language: str | None = None  # None = detección automática
    user_lyrics: str | None = None
    meter_hint: tuple[int, int] | None = None
    transcriber: Transcriber | None = None  # inyectable (pruebas / otros motores)
    timings: dict[str, float] = field(default_factory=dict)


_STAGES = [("decode", 0.05), ("rhythm", 0.12), ("harmony", 0.25), ("key", 0.03), ("lyrics", 0.45),
           ("structure", 0.05), ("layout", 0.05)]


def analyze_file(path: str | Path, opts: AnalyzeOptions | None = None, progress: ProgressFn | None = None,
                 cancel: CancelToken | None = None) -> dict:
    opts = opts or AnalyzeOptions()
    cancel = cancel or CancelToken()
    base = {}
    acc = 0.0
    for name, w in _STAGES:
        base[name] = acc
        acc += w

    def report(stage: str, frac: float = 0.0):
        w = dict(_STAGES)[stage]
        if progress:
            progress(stage, min(1.0, base[stage] + w * frac))

    t = time.perf_counter()
    report("decode")
    info = probe(path)
    y = load_audio(path, ANALYSIS_SR)
    opts.timings["decode"] = time.perf_counter() - t
    cancel.check()

    proj = new_project(info.title, info.artist)
    proj["metadata"].update({"album": info.tags.get("album", ""), "genre": info.tags.get("genre", ""),
                             "durationSec": round(info.duration_sec or len(y) / ANALYSIS_SR, 3)})
    proj["source"] = {"fileName": info.file_name, "sha256": info.sha256, "sizeBytes": info.size_bytes,
                      "codec": info.codec, "sampleRate": info.sample_rate, "channels": info.channels,
                      "embedded": False,
                      # ruta local del audio original para reproducirlo en este equipo (no se sincroniza)
                      "originalPath": str(Path(path).resolve())}
    return analyze_signal(y, ANALYSIS_SR, proj, opts, report, cancel)


def analyze_signal(y: np.ndarray, sr: int, proj: dict, opts: AnalyzeOptions, report, cancel: CancelToken) -> dict:
    duration = len(y) / sr
    if not proj["metadata"].get("durationSec"):
        proj["metadata"]["durationSec"] = round(duration, 3)
    t = time.perf_counter()
    report("rhythm")
    rh = analyze_rhythm(y, sr, meter_hint=opts.meter_hint)
    opts.timings["rhythm"] = time.perf_counter() - t
    cancel.check()

    t = time.perf_counter()
    report("harmony")
    feat = compute_features(y, sr, rh.beats, rh.beat_in_bar)
    # segunda pasada de downbeat con información armónica
    if opts.meter_hint is None and rh.meter != (6, 8):
        rh2 = analyze_rhythm(y, sr, chroma_beats=feat.beat_chroma) if feat.beat_chroma.shape[1] == len(rh.beats) else rh
        if rh2.meter[0] == rh.meter[0] and len(rh2.beats) == len(rh.beats):
            rh = rh2
            feat = compute_features(y, sr, rh.beats, rh.beat_in_bar)
    events = recognize_chords(feat)
    opts.timings["harmony"] = time.perf_counter() - t
    cancel.check()

    t = time.perf_counter()
    report("key")
    key = estimate_key(feat.chroma.sum(axis=1), events, rh.downbeats)
    pref = "flat" if key_prefers_flats(key.tonic, key.mode) else "sharp"
    opts.timings["key"] = time.perf_counter() - t

    # --- Letra
    lyrics = LyricsResult(None, 0.0, [], "none")
    warnings: list[str] = []
    if opts.lyrics and opts.transcriber is None:
        # Se pidió letra pero no hay modelo de reconocimiento instalado: se informa, no se inventa.
        warnings.append("lyrics_model_missing")
    t = time.perf_counter()
    if opts.lyrics or opts.user_lyrics:
        report("lyrics")
        asr = None
        if opts.lyrics and opts.transcriber is not None:
            import librosa
            y16 = librosa.resample(y, orig_sr=sr, target_sr=16000)

            def lp(f):
                cancel.check()
                report("lyrics", f)
            asr = opts.transcriber.transcribe(y16, opts.language, lp)
            del y16
            gc.collect()
        lyrics = align_user_lyrics(opts.user_lyrics, asr) if opts.user_lyrics else (asr or lyrics)
    opts.timings["lyrics"] = time.perf_counter() - t
    cancel.check()

    # --- Rejilla y acordes
    grid = build_bar_grid(rh.beats, rh.beat_in_bar, duration)

    def spell_ev(e: ChordEvent) -> str:
        return make_symbol(e.root, e.suffix, e.bass, pref)

    chords = chords_to_records(events, grid, spell_ev)
    lyric_lines = []
    for ln in lyrics.lines:
        lyric_lines.append({
            "id": new_id("l"), "text": ln.text, "start": _r(ln.start), "end": _r(ln.end), "uncertain": ln.uncertain,
            "words": [{"t": w.text, "s": _r(w.start), "e": _r(w.end), "p": round(w.probability, 3),
                       "u": w.uncertain} for w in ln.words]})

    # --- Estructura
    t = time.perf_counter()
    report("structure")
    nb = len(grid.starts)
    rms = np.sqrt(np.convolve(y.astype(np.float64) ** 2, np.ones(2048) / 2048, mode="same"))
    bar_energy = np.array([rms[int(a * sr): max(int(a * sr) + 1, int(b * sr))].mean()
                           for a, b in zip(grid.starts, grid.ends)])
    vocal_bars = None
    if lyric_lines:
        vocal_bars = np.zeros(nb, dtype=bool)
        for ln in lyric_lines:
            for w in ln["words"]:
                if w["s"] is not None:  # palabras dudosas también indican voz
                    vocal_bars[grid.locate(w["s"] + 0.1)[0]] = True
        # cerrar huecos cortos (respiraciones entre frases) de hasta 3 compases
        idx = np.flatnonzero(vocal_bars)
        for a, b in zip(idx, idx[1:]):
            if 1 < b - a <= 4:
                vocal_bars[a:b] = True
    beat_labels = _beat_labels(events, rh.beats)
    has_pickup = len(grid.starts) > int(np.sum(rh.beat_in_bar == 1))
    bi = rh.beat_in_bar
    secs = segment(feat.beat_chroma, bi, rh.beats, duration,
                   bar_energy=bar_energy[1:] if has_pickup else bar_energy,
                   vocal_bars=(vocal_bars[1:] if has_pickup else vocal_bars) if vocal_bars is not None else None,
                   beat_labels=beat_labels)
    off = 1 if has_pickup else 0
    sections = []
    if off:
        sections.append({"id": new_id("s"), "type": "intro", "label": "", "startBar": 0, "endBar": 1,
                         "cluster": "-", "confidence": 0.3, "suggested": True, "repeat": 1})
    for s in secs:
        sections.append({"id": new_id("s"), "type": s.type, "label": "", "startBar": s.start_bar + off,
                         "endBar": min(nb, s.end_bar + off), "cluster": s.cluster, "confidence": s.confidence,
                         "suggested": True, "repeat": 1})
    if sections and sections[-1]["endBar"] < nb:
        sections[-1]["endBar"] = nb
    sections = [s for s in sections if s["endBar"] > s["startBar"]]
    opts.timings["structure"] = time.perf_counter() - t

    report("layout")
    layout_sections(sections, chords, lyric_lines, grid)
    def _silent(sec):
        return all(ln["kind"] == "bars" and all(c["text"].replace(".", "").strip() in ("N.C.", "%") for c in ln["bars"])
                   for ln in sec["lines"])
    while len(sections) > 1 and _silent(sections[-1]):
        sections.pop()
    while len(sections) > 1 and _silent(sections[0]):
        sections.pop(0)

    bars = [{"index": i, "start": round(float(a), 3), "end": round(float(b), 3), "beats": int(n)}
            for i, (a, b, n) in enumerate(zip(grid.starts, grid.ends, grid.beats_per_bar))]
    ver_id = new_id("v")
    version = {
        "id": ver_id, "name": "Original", "createdAt": now_iso(), "basedOn": None, "readOnly": True,
        "key": {"tonic": spell(key.tonic, "flat" if key_prefers_flats(key.tonic, key.mode) else "sharp")
                if not (key.tonic == 6 and key.mode == "major") else "F#", "mode": key.mode},
        "transpose": 0, "bpm": rh.bpm, "meter": [int(rh.meter[0]), int(rh.meter[1])],
        "bars": bars, "chords": chords,
        "lyrics": {"language": lyrics.language, "source": lyrics.source, "lines": lyric_lines},
        "sections": sections, "annotations": [], "midi": {"sectionPresets": []},
        "display": {"accidentals": "auto"},
    }
    proj["versions"] = [version]
    proj["activeVersionId"] = ver_id
    proj["analysis"] = {
        "engine": "kbls-engine", "engineVersion": __version__, "analyzedAt": now_iso(),
        "tempo": {"bpm": rh.bpm, "confidence": rh.bpm_confidence,
                  "changes": [{"time": round(a, 3), "bpm": b} for a, b in rh.tempo_changes]},
        "meter": {"value": list(rh.meter), "confidence": rh.meter_confidence,
                  "downbeatConfidence": rh.downbeat_confidence},
        "key": {"tonic": SHARP_NAMES[key.tonic], "mode": key.mode, "confidence": key.confidence,
                "modulations": [{"time": round(a, 3), "tonic": SHARP_NAMES[b], "mode": c, "confidence": d}
                                for a, b, c, d in key.modulations]},
        "beats": [round(float(b), 3) for b in rh.beats],
        "beatInBar": [int(x) for x in rh.beat_in_bar],
        "lyrics": {"language": lyrics.language, "languageProbability": round(lyrics.language_probability, 3),
                   "source": lyrics.source, "uncertainLines": sum(1 for ln in lyric_lines if ln["uncertain"])},
        "timings": {k: round(v, 2) for k, v in opts.timings.items()},
        "warnings": warnings,
    }
    report("layout", 1.0)
    return proj


def _r(x):
    return None if x is None else round(float(x), 3)


def _beat_labels(events: list[ChordEvent], beats: np.ndarray) -> list[str]:
    period = float(np.median(np.diff(beats))) if len(beats) > 1 else 0.5
    out = []
    j = 0
    for b in beats:
        tm = b + 0.25 * period
        while j < len(events) - 1 and events[j].end <= tm:
            j += 1
        e = events[j] if events else None
        out.append("N" if e is None or e.is_nc else f"{e.root}:{e.suffix}:{e.bass}")
    return out
