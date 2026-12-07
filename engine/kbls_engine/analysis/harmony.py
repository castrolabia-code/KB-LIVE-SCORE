"""Reconocimiento armónico (acordes) sincronizado con el pulso.

Línea base v1: croma CQT (librosa) sobre la componente armónica, plantillas
de acordes + decodificación de Viterbi con transiciones dependientes de la
posición métrica (cambios favorecidos en tiempos fuertes). Las extensiones
(9) y los bajos alternativos solo se agregan cuando la evidencia supera
umbrales conservadores: nunca se inventan.

La interfaz (``ChordEvent``) permite sustituir este motor por un modelo
neuronal (p. ej. BTC, MIT) sin tocar el resto del sistema.
"""
from __future__ import annotations

from dataclasses import dataclass

import librosa
import numpy as np

from kbls_engine.theory.chords import QUALITIES

HOP = 512
# Vocabulario de decodificación (las novenas se refinan después)
VOCAB = ["", "m", "7", "maj7", "m7", "dim", "aug", "sus4", "sus2", "m7b5", "dim7", "6", "m6"]
# Probabilidad a priori (log) por tipo: preferir lo simple ante la duda
_PRIOR = {"": 0.0, "m": 0.0, "7": -0.35, "maj7": -0.45, "m7": -0.4, "dim": -0.9, "aug": -1.2,
          "sus4": -0.9, "sus2": -1.0, "m7b5": -0.9, "dim7": -1.0, "6": -0.9, "m6": -1.0}


@dataclass
class ChordEvent:
    start: float
    end: float
    root: int | None  # None = sin acorde (N.C.)
    suffix: str
    bass: int | None
    confidence: float

    @property
    def is_nc(self) -> bool:
        return self.root is None


@dataclass
class HarmonyFeatures:
    grid: np.ndarray  # tiempos de inicio de cada celda (subdivisión de pulso)
    grid_end: np.ndarray
    strength: np.ndarray  # 3=downbeat, 2=pulso, 1=subdivisión
    chroma: np.ndarray  # 12 x n (agudos/medios)
    bass: np.ndarray  # 12 x n (graves)
    energy: np.ndarray  # n
    beat_chroma: np.ndarray  # 12 x n_beats (para rítmica/downbeat)


def _templates():
    labels, T, prior = [], [], []
    for q in VOCAB:
        for r in range(12):
            v = np.zeros(12)
            for k, iv in enumerate(QUALITIES[q]):
                v[(r + iv) % 12] = 1.0 if k > 0 else 1.15  # leve énfasis en fundamental
            labels.append((r, q))
            T.append(v / np.linalg.norm(v))
            prior.append(_PRIOR[q])
    return labels, np.array(T), np.array(prior)


_LABELS, _T, _PRIORS = _templates()


def compute_features(y: np.ndarray, sr: int, beats: np.ndarray, beat_in_bar: np.ndarray | None = None,
                     subdiv: int = 2) -> HarmonyFeatures:
    yh = librosa.effects.harmonic(y=y, margin=2.0)
    tuning = float(librosa.estimate_tuning(y=yh, sr=sr))
    fmin = librosa.note_to_hz("C1")
    C = np.abs(librosa.cqt(yh, sr=sr, hop_length=HOP, fmin=fmin, n_bins=84 * 3, bins_per_octave=36,
                           tuning=tuning))
    C = np.log1p(100 * C / (C.max() + 1e-9))
    freqs = librosa.cqt_frequencies(n_bins=C.shape[0], fmin=fmin * 2 ** (tuning / 12), bins_per_octave=36)

    def fold(mask):
        X = C[mask]
        pcs = (np.round(12 * np.log2(freqs[mask] / librosa.note_to_hz("C1"))).astype(int)) % 12
        out = np.zeros((12, C.shape[1]))
        for pc in range(12):
            sel = pcs == pc
            if sel.any():
                out[pc] = X[sel].sum(axis=0)
        return out

    treble = fold((freqs >= 110) & (freqs < 2000))
    bass = fold((freqs >= 38) & (freqs < 160))
    energy = C.sum(axis=0)

    # Rejilla: cada pulso dividido en ``subdiv`` celdas
    duration = len(y) / sr
    b = np.asarray(beats, dtype=float)
    ext = np.r_[b, b[-1] + np.median(np.diff(b))] if len(b) > 1 else np.r_[b, duration]
    grid, strength = [], []
    if b[0] > 0.25:
        grid.append(0.0)
        strength.append(3)
    for i in range(len(b)):
        for k in range(subdiv):
            grid.append(ext[i] + k * (ext[i + 1] - ext[i]) / subdiv)
            if k:
                strength.append(1)
            else:
                strength.append(3 if beat_in_bar is not None and beat_in_bar[i] == 1 else 2)
    grid = np.array(grid)
    grid_end = np.r_[grid[1:], min(duration, ext[-1])]
    frames = librosa.time_to_frames(np.r_[grid, grid_end[-1]], sr=sr, hop_length=HOP)
    frames = np.clip(frames, 0, C.shape[1])

    def sync(X):
        out = np.zeros((X.shape[0], len(grid))) if X.ndim == 2 else np.zeros(len(grid))
        for j in range(len(grid)):
            a, z = frames[j], max(frames[j + 1], frames[j] + 1)
            seg = X[..., a:z]
            out[..., j] = np.median(seg, axis=-1) if seg.shape[-1] else 0
        return out

    bf = librosa.time_to_frames(np.r_[b, ext[-1]], sr=sr, hop_length=HOP)
    beat_chroma = np.stack([np.median(treble[:, bf[i]:max(bf[i + 1], bf[i] + 1)], axis=1)
                            for i in range(len(b))], axis=1)
    return HarmonyFeatures(grid, grid_end, np.array(strength), sync(treble), sync(bass), sync(energy),
                           beat_chroma)


def _viterbi(logp: np.ndarray, switch_logp: np.ndarray) -> np.ndarray:
    """logp: n_states x T. switch_logp[t]: log-prob de cambiar de estado al entrar en t."""
    S, T = logp.shape
    stay = np.log1p(-np.exp(switch_logp))
    delta = logp[:, 0].copy()
    back = np.zeros((S, T), dtype=np.int32)
    for t in range(1, T):
        best_prev = int(np.argmax(delta))
        cand_switch = delta[best_prev] + switch_logp[t] - np.log(S - 1)
        cand_stay = delta + stay[t]
        use_switch = cand_switch > cand_stay
        back[:, t] = np.where(use_switch, best_prev, np.arange(S))
        delta = np.where(use_switch, cand_switch, cand_stay) + logp[:, t]
    path = np.zeros(T, dtype=np.int32)
    path[-1] = int(np.argmax(delta))
    for t in range(T - 1, 0, -1):
        path[t - 1] = back[path[t], t]
    return path


def recognize_chords(feat: HarmonyFeatures, beta: float = 14.0) -> list[ChordEvent]:
    X = np.sqrt(np.maximum(feat.chroma, 0))
    Xn = X / (np.linalg.norm(X, axis=0, keepdims=True) + 1e-9)
    Bn = feat.bass / (np.linalg.norm(feat.bass, axis=0, keepdims=True) + 1e-9)
    sim = _T @ Xn  # (12*|VOCAB|) x T
    # Coherencia con el bajo: la nota más grave suele ser fundamental o nota del acorde
    roots = np.array([r for r, _ in _LABELS])
    bass_root = Bn[roots, :]
    scores = beta * sim + 2.0 * bass_root + _PRIORS[:, None]
    # Estado N (sin acorde) para silencios
    e = feat.energy / (np.percentile(feat.energy, 95) + 1e-9)
    n_score = np.where(e < 0.08, beta + 4.0, beta * 0.3)
    scores = np.vstack([scores, n_score[None, :]])
    logp = scores - np.logaddexp.reduce(scores, axis=0, keepdims=True)
    switch = np.select([feat.strength == 3, feat.strength == 2], [np.log(0.35), np.log(0.12)], np.log(0.02))
    path = _viterbi(logp, switch)
    post = np.exp(logp)

    events: list[ChordEvent] = []
    start = 0
    for t in range(1, len(path) + 1):
        if t == len(path) or path[t] != path[start]:
            st = int(path[start])
            conf = float(np.mean(post[st, start:t]))
            if st == len(_LABELS):
                ev = ChordEvent(float(feat.grid[start]), float(feat.grid_end[t - 1]), None, "", None, conf)
            else:
                r, q = _LABELS[st]
                for a, z in _bass_runs(feat, start, t):
                    c = float(np.mean(post[st, a:z]))
                    ev = ChordEvent(float(feat.grid[a]), float(feat.grid_end[z - 1]), r, q, None, c)
                    ev = _refine(ev, feat, a, z)
                    if events and not events[-1].is_nc and (events[-1].root, events[-1].suffix, events[-1].bass) == (ev.root, ev.suffix, ev.bass):
                        p = events[-1]
                        events[-1] = ChordEvent(p.start, ev.end, p.root, p.suffix, p.bass, (p.confidence + ev.confidence) / 2)
                    else:
                        events.append(ev)
                start = t
                continue
            events.append(ev)
            start = t
    return _calibrate(events)


def _bass_runs(feat: HarmonyFeatures, a: int, z: int, min_cells: int = 2) -> list[tuple[int, int]]:
    """Divide un acorde cuando la nota del bajo cambia de forma estable (C -> C/E)."""
    if z - a < 2 * min_cells:
        return [(a, z)]
    bl = np.argmax(feat.bass[:, a:z], axis=0)
    runs, s0 = [], 0
    for i in range(1, len(bl) + 1):
        if i == len(bl) or bl[i] != bl[s0]:
            runs.append([s0, i, int(bl[s0])])
            s0 = i
    # absorber corridas cortas en la anterior
    merged: list[list[int]] = []
    for r in runs:
        if merged and (r[1] - r[0] < min_cells or r[2] == merged[-1][2]):
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    if len(merged) > 1 and merged[0][1] - merged[0][0] < min_cells:
        merged[1][0] = merged[0][0]
        merged.pop(0)
    # cortes solo en inicios de pulso o tiempos fuertes
    out = []
    for r in merged:
        st = a + r[0]
        while out and st > a and feat.strength[st] < 2 and st > out[-1][0] + 1:
            st -= 1
        if out:
            out[-1] = (out[-1][0], st)
        out.append((st, a + r[1]))
    return [(x, y) for x, y in out if y > x]


def _refine(ev: ChordEvent, feat: HarmonyFeatures, a: int, z: int) -> ChordEvent:
    """Agrega 9ª y bajo alternativo solo con evidencia fuerte."""
    ch = feat.chroma[:, a:z].mean(axis=1)
    bs = feat.bass[:, a:z].mean(axis=1)
    r, q = ev.root, ev.suffix
    tones = {(r + i) % 12 for i in QUALITIES[q]}
    tone_level = np.mean([ch[p] for p in tones])
    ninth = (r + 2) % 12
    if q in ("7", "maj7", "m7", "", "m") and ninth not in tones and ev.confidence > 0.5:
        if ch[ninth] > 0.8 * tone_level and ch[ninth] > np.median(ch) * 1.6:
            q = {"7": "9", "maj7": "maj9", "m7": "m9", "": "add9", "m": "madd9"}[q]
    bass = None
    if bs.max() > 0 and (z - a) >= 2:
        b = int(np.argmax(bs))
        if b != r:
            ratio = bs[b] / (bs[r] + 1e-9)
            if (b in tones and ratio > 1.6) or (b not in tones and ratio > 3.0):
                bass = b
    return ChordEvent(ev.start, ev.end, r, q, bass, ev.confidence)


def _calibrate(events: list[ChordEvent]) -> list[ChordEvent]:
    """Escala la confianza a 0..1 de forma monótona (probabilidad media de Viterbi)."""
    out = []
    for e in events:
        c = float(np.clip(e.confidence * 1.6, 0.0, 1.0))
        out.append(ChordEvent(e.start, e.end, e.root, e.suffix, e.bass, round(c, 3)))
    return out
