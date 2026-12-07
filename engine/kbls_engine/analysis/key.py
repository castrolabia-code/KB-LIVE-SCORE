"""Tonalidad principal y modulaciones.

Combina dos evidencias: el perfil de croma (perfiles de Temperley/Krumhansl)
y el histograma de acordes reconocidos ponderado por duración. Las
modulaciones se detectan con un Viterbi sobre 24 tonalidades por ventanas
de compases, con alta penalización de cambio para evitar falsos positivos.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from kbls_engine.analysis.harmony import ChordEvent
from kbls_engine.theory.chords import QUALITIES

# Perfiles de Krumhansl-Kessler (1982)
_MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


@dataclass
class KeyResult:
    tonic: int
    mode: str  # "major" | "minor"
    confidence: float
    modulations: list[tuple[float, int, str, float]] = field(default_factory=list)  # (t, tónica, modo, conf)


def _profiles():
    P = []
    for mode, prof in (("major", _MAJ), ("minor", _MIN)):
        for t in range(12):
            P.append(((t, mode), np.roll(prof, t)))
    return P


_P = _profiles()


def _scores(vec: np.ndarray) -> np.ndarray:
    v = vec - vec.mean()
    out = np.zeros(24)
    for i, (_, p) in enumerate(_P):
        q = p - p.mean()
        out[i] = float(np.dot(v, q) / (np.linalg.norm(v) * np.linalg.norm(q) + 1e-9))
    return out


def chord_pc_histogram(events: list[ChordEvent], t0: float = -1, t1: float = 1e12) -> np.ndarray:
    h = np.zeros(12)
    for e in events:
        if e.is_nc:
            continue
        d = max(0.0, min(e.end, t1) - max(e.start, t0))
        if d <= 0:
            continue
        for k, iv in enumerate(QUALITIES.get(e.suffix, (0, 4, 7))):
            h[(e.root + iv) % 12] += d * (1.5 if k == 0 else 1.0)
    return h


def _cadence_bonus(events: list[ChordEvent]) -> np.ndarray:
    """Favorece la tónica en la que la canción termina/empieza y las cadencias V-I."""
    b = np.zeros(24)
    real = [e for e in events if not e.is_nc]
    if not real:
        return b
    for e, w in ((real[-1], 0.03), (real[0], 0.03)):
        idx = e.root + (12 if e.suffix.startswith("m") and not e.suffix.startswith("maj") else 0)
        b[idx] += w
    for a, c in zip(real, real[1:]):
        if (a.root + 5) % 12 == c.root and a.suffix in ("7", "", "9", "7sus4"):
            idx = c.root + (12 if c.suffix.startswith("m") and not c.suffix.startswith("maj") else 0)
            b[idx] += 0.02 * min(c.end - c.start, 4.0)
    return b


def estimate_key(chroma_total: np.ndarray, events: list[ChordEvent], downbeats: np.ndarray | None = None,
                 window_bars: int = 16) -> KeyResult:
    s = 0.5 * _scores(chroma_total) + 0.5 * _scores(chord_pc_histogram(events)) + _cadence_bonus(events)
    # Evidencia diatónica: proporción del tiempo con acordes dentro de la escala,
    # con énfasis en el acorde de tónica
    total = sum(e.end - e.start for e in events if not e.is_nc) or 1.0
    for i, ((t, m), _) in enumerate(_P):
        tonic_time = sum(e.end - e.start for e in events if not e.is_nc and e.root == t
                         and (e.suffix.startswith("m") and not e.suffix.startswith("maj")) == (m == "minor"))
        s[i] += 0.25 * _fit(events, (t, m), -1, 1e12) / total + 0.25 * tonic_time / total
    order = np.argsort(s)[::-1]
    best = int(order[0])
    conf = float(np.clip((s[order[0]] - s[order[1]]) * 4 + 0.35, 0, 1))
    (tonic, mode), _ = _P[best]

    mods: list[tuple[float, int, str, float]] = []
    if downbeats is not None and len(downbeats) > 2 * window_bars:
        step = max(1, window_bars // 4)
        starts = downbeats[::step]
        W = []
        for i, t in enumerate(starts):
            j = min(len(downbeats) - 1, i * step + window_bars)
            W.append(_scores(chord_pc_histogram(events, t, downbeats[j])))
        W = np.array(W).T  # 24 x n_ventanas
        # Viterbi con penalización fuerte de cambio
        pen = 1.2
        delta = W[:, 0] * 4 + (np.arange(24) == best) * 0.5
        back = np.zeros(W.shape, dtype=int)
        for k in range(1, W.shape[1]):
            cand = delta[:, None] - pen * (1 - np.eye(24))
            back[:, k] = np.argmax(cand, axis=0)
            delta = cand.max(axis=0) + W[:, k] * 4
        path = np.zeros(W.shape[1], dtype=int)
        path[-1] = int(np.argmax(delta))
        for k in range(W.shape[1] - 1, 0, -1):
            path[k - 1] = back[path[k], k]
        cur = None
        for k, st in enumerate(path):
            if st != cur:
                (t_, m_), _ = _P[st]
                c = float(np.clip(W[st, k], 0, 1))
                mods.append((float(starts[k]), t_, m_, round(c, 3)))
                cur = st
        # Descartar tonalidades efímeras (< ventana completa) y ubicar el cambio
        end_t = float(downbeats[-1])
        kept: list[tuple[float, int, str, float]] = []
        for i, m in enumerate(mods):
            nxt = mods[i + 1][0] if i + 1 < len(mods) else end_t
            span_bars = np.sum((downbeats >= m[0]) & (downbeats < nxt))
            if i == 0 or span_bars >= window_bars:
                if kept and (kept[-1][1], kept[-1][2]) == (m[1], m[2]):
                    continue
                kept.append(m)
        refined = kept[:1]
        for m in kept[1:]:
            prev = refined[-1]
            lo, hi = m[0] - window_bars * _bar_len(downbeats), m[0] + window_bars * _bar_len(downbeats)
            cands = [t for t in downbeats if lo <= t <= hi and t > prev[0]] or [m[0]]
            best_t = max(cands, key=lambda t: _fit(events, (prev[1], prev[2]), lo, t) + _fit(events, (m[1], m[2]), t, hi))
            refined.append((float(best_t), m[1], m[2], m[3]))
        mods = refined if len(refined) > 1 else []
    return KeyResult(tonic, mode, round(conf, 3), mods)


_SCALE = {"major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 10, 11)}


def _bar_len(downbeats: np.ndarray) -> float:
    return float(np.median(np.diff(downbeats))) if len(downbeats) > 1 else 2.0


def _fit(events: list[ChordEvent], key: tuple[int, str], t0: float, t1: float) -> float:
    scale = {(key[0] + i) % 12 for i in _SCALE[key[1]]}
    tot = 0.0
    for e in events:
        if e.is_nc:
            continue
        d = max(0.0, min(e.end, t1) - max(e.start, t0))
        if d > 0:
            tones = [(e.root + i) % 12 for i in QUALITIES.get(e.suffix, (0, 4, 7))]
            tot += d * (sum(t in scale for t in tones) / len(tones) - 0.75)
    return tot
