"""Segmentación estructural (intro, estrofa, estribillo, puente, solo, final...).

Trabaja sobre la rejilla de compases: matriz de auto-similitud de croma por
compás, novedad con kernel de tablero y agrupamiento de segmentos repetidos.
Las etiquetas funcionales son SIEMPRE sugerencias (``suggested=True``) que el
músico confirma; la segmentación en bloques repetidos es la parte fiable.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SECTION_TYPES = ["intro", "verse", "prechorus", "chorus", "bridge", "interlude", "solo", "break", "outro",
                 "section"]


@dataclass
class Section:
    start_bar: int  # índice 0-based del primer compás
    end_bar: int  # exclusivo
    start: float
    end: float
    type: str
    cluster: str  # "A", "B", ... (bloques musicalmente iguales comparten letra)
    confidence: float
    suggested: bool = True
    has_vocals: bool | None = None


def bar_features(beat_chroma: np.ndarray, beat_in_bar: np.ndarray) -> tuple[np.ndarray, list[int]]:
    """Concatena el croma de los pulsos de cada compás. Devuelve (features, índice de primer pulso)."""
    starts = list(np.flatnonzero(beat_in_bar == 1))
    if not starts:
        return np.zeros((0, 12)), []
    m = int(beat_in_bar.max())
    feats = []
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else min(len(beat_in_bar), s + m)
        blk = beat_chroma[:, s:e]
        if blk.shape[1] < m:
            blk = np.pad(blk, ((0, 0), (0, m - blk.shape[1])), mode="edge") if blk.shape[1] else np.zeros((12, m))
        v = blk[:, :m].T.reshape(-1)
        feats.append(v / (np.linalg.norm(v) + 1e-9))
    return np.array(feats), starts


def _diag_smooth(S: np.ndarray, L: int = 4) -> np.ndarray:
    n = len(S)
    out = np.zeros_like(S)
    cnt = np.zeros_like(S)
    for k in range(L):
        out[: n - k, : n - k] += S[k:, k:]
        cnt[: n - k, : n - k] += 1
    return out / np.maximum(cnt, 1)


def _stripe_boundaries(S: np.ndarray, min_len: int = 4, thr: float | None = None) -> np.ndarray:
    """Peso de frontera en cada compás a partir de franjas diagonales (repeticiones)."""
    n = len(S)
    Sd = S if thr is not None else _diag_smooth(S, 2)
    off = Sd[~np.eye(n, dtype=bool)]
    if thr is None:
        thr = max(0.9, float(np.percentile(off, 90))) if off.size else 1.0
    w = np.zeros(n + 1)
    for lag in range(2, n):
        d = np.array([Sd[j + lag, j] for j in range(n - lag)]) > thr
        j = 0
        while j < len(d):
            if d[j]:
                k = j
                while k < len(d) and d[k]:
                    k += 1
                ln = k - j
                if ln >= min_len:
                    for x in (j, k, j + lag, k + lag):
                        if x <= n:
                            w[x] += ln
                j = k
            else:
                j += 1
    return w


def _pick_bounds(w: np.ndarray, nb: int) -> list[int]:
    cand = [i for i in range(1, nb) if w[i] >= 0.4 * (w.max() + 1e-9)]
    cand.sort(key=lambda i: -w[i])
    chosen: list[int] = []
    for i in cand:
        if all(abs(i - c) >= 3 for c in chosen):
            chosen.append(i)
    bounds = sorted({0, nb, *chosen})
    # Dividir bloques largos en frases de 8 compases (o 4) si sus mitades difieren
    out = [bounds[0]]
    for a, b in zip(bounds, bounds[1:]):
        ln = b - a
        if ln > 12:
            step = 8 if ln % 8 in (0, 1) else 4
            x = a + step
            while b - x >= 4:
                out.append(x)
                x += step
        out.append(b)
    return sorted(set(out))


def _seg_sim(S: np.ndarray, a: tuple[int, int], b: tuple[int, int]) -> float:
    la, lb = a[1] - a[0], b[1] - b[0]
    n = min(la, lb)
    if n == 0:
        return 0.0
    d = np.mean([S[a[0] + i, b[0] + i] for i in range(n)])
    return float(d * (n / max(la, lb)) ** 0.5)


def label_features(beat_labels: list[str], beat_in_bar: np.ndarray) -> np.ndarray:
    """Similitud simbólica: fracción de pulsos con el mismo acorde entre compases."""
    starts = list(np.flatnonzero(beat_in_bar == 1))
    m = int(beat_in_bar.max())
    rows = []
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else min(len(beat_labels), s + m)
        seq = list(beat_labels[s:e])[:m]
        seq += [seq[-1] if seq else "N"] * (m - len(seq))
        rows.append(seq)
    n = len(rows)
    S = np.zeros((n, n))
    for i in range(n):
        for j in range(n):
            S[i, j] = np.mean([a == b for a, b in zip(rows[i], rows[j])])
    return S


def segment(beat_chroma: np.ndarray, beat_in_bar: np.ndarray, beats: np.ndarray, duration: float,
            bar_energy: np.ndarray | None = None, vocal_bars: np.ndarray | None = None,
            beat_labels: list[str] | None = None, sim_threshold: float = 0.8) -> list[Section]:
    F, starts = bar_features(beat_chroma, beat_in_bar)
    nb = len(F)
    if nb == 0:
        return []
    bar_t = [float(beats[s]) for s in starts] + [duration]
    if nb < 6:
        return [Section(0, nb, bar_t[0], bar_t[-1], "section", "A", 0.3)]
    S = label_features(beat_labels, beat_in_bar) if beat_labels is not None else F @ F.T
    if S.shape[0] != nb:
        S = F @ F.T
    w = _stripe_boundaries(S, thr=0.99 if beat_labels is not None else None)
    if bar_energy is not None and len(bar_energy) == nb:
        e = np.log1p(bar_energy / (bar_energy.mean() + 1e-9))
        de = np.abs(np.diff(e, prepend=e[0]))
        w[:nb] = w[:nb] + 0.5 * w.max() * (de > 0.35)
    if vocal_bars is not None and len(vocal_bars) == nb:
        dv = np.abs(np.diff(vocal_bars.astype(float), prepend=float(vocal_bars[0])))
        w[:nb] = w[:nb] + 0.6 * max(w.max(), 1.0) * dv
    bounds = _pick_bounds(w, nb)
    segs = [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]
    # Fusionar fragmentos de menos de 2 compases con el segmento vecino
    merged: list[list[int]] = []
    for a, b in segs:
        if merged and b - a < 2:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    if len(merged) > 1 and merged[0][1] - merged[0][0] < 2:
        merged[1][0] = merged[0][0]
        merged.pop(0)
    segs = [(a, b) for a, b in merged]

    # Agrupamiento en bloques repetidos
    clusters: list[int] = []
    reps: list[tuple[int, int]] = []
    for sg in segs:
        best, bs = -1, 0.0
        for ci, rp in enumerate(reps):
            sim = _seg_sim(S, sg, rp)
            if sim > bs:
                best, bs = ci, sim
        if best >= 0 and bs >= sim_threshold:
            clusters.append(best)
        else:
            reps.append(sg)
            clusters.append(len(reps) - 1)
    letters = [chr(ord("A") + c) if c < 26 else f"Z{c}" for c in clusters]

    energy = np.array([bar_energy[a:b].mean() for a, b in segs]) if bar_energy is not None and len(bar_energy) == nb \
        else np.ones(len(segs))
    vocal = [bool(vocal_bars[a:b].mean() > 0.3) if vocal_bars is not None and len(vocal_bars) == nb else None
             for a, b in segs]
    types = _label(segs, clusters, energy, vocal)
    out = []
    for (a, b), c, t, v in zip(segs, letters, types, vocal):
        count = clusters.count(ord(c[0]) - ord("A")) if len(c) == 1 else 1
        conf = 0.35 + (0.2 if count > 1 else 0.0) + (0.15 if v is not None else 0.0)
        out.append(Section(a, b, bar_t[a], bar_t[b], t, c, round(min(conf, 0.8), 3), True, v))
    return out


def _label(segs, clusters, energy, vocal) -> list[str]:
    n = len(segs)
    types = ["section"] * n
    have_vocal_info = any(v is not None for v in vocal)

    def is_instr(i):
        return have_vocal_info and vocal[i] is False

    # Intro / final
    if n >= 3:
        if not have_vocal_info or is_instr(0):
            types[0] = "intro"
        if not have_vocal_info or is_instr(n - 1):
            types[n - 1] = "outro"
    if n >= 3 and clusters[-1] == clusters[0] and types[0] == "intro":
        types[n - 1] = "outro"
    lyr = [i for i in range(n) if types[i] == "section" and (not have_vocal_info or vocal[i])]
    # Estribillo: grupo repetido con mayor energía media (empate: el que aparece más)
    cand = {}
    for i in lyr:
        cand.setdefault(clusters[i], []).append(i)
    rep = {c: idx for c, idx in cand.items() if len(idx) >= 2}
    chorus_c = None
    if rep:
        chorus_c = max(rep, key=lambda c: (np.mean(energy[rep[c]]), len(rep[c]), -rep[c][0]))
        if len(rep) >= 2 and np.isclose(max(np.mean(energy[v]) for v in rep.values()),
                                       min(np.mean(energy[v]) for v in rep.values()), rtol=0.05):
            # Sin diferencia de energía: el estribillo suele ser el que aparece después
            chorus_c = max(rep, key=lambda c: rep[c][0])
        for i in rep[chorus_c]:
            types[i] = "chorus"
    first_chorus = min((i for i in range(n) if types[i] == "chorus"), default=n)
    for c, idx in rep.items():
        if c != chorus_c:
            for i in idx:
                types[i] = "verse"
    for i in lyr:
        if types[i] != "section":
            continue
        a, b = segs[i]
        if i + 1 < n and types[i + 1] == "chorus" and b - a <= 4:
            types[i] = "prechorus"
        elif i > first_chorus:
            types[i] = "bridge"
        else:
            types[i] = "verse"
    for i in range(n):
        if types[i] == "section" and is_instr(i):
            hi = energy[i] > np.median(energy) * 1.1
            types[i] = "solo" if hi and clusters[i] not in (clusters[0],) else "interlude"
        if types[i] == "section":
            types[i] = "verse"
    if have_vocal_info:
        for i in range(n):
            if types[i] in ("verse", "chorus", "prechorus", "bridge") and vocal[i] is False:
                types[i] = "interlude"
    return types
