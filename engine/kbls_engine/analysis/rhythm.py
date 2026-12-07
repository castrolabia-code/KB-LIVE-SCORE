"""Tempo, pulsos, métrica y primer tiempo de compás.

Línea base basada en librosa (ISC) + heurísticas propias de métrica/downbeat.
Diseñado para poder reemplazar el rastreador de pulsos por un modelo neuronal
(p. ej. Beat This!, MIT) sin cambiar la interfaz ``RhythmResult``.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import librosa
import numpy as np

HOP = 512


@dataclass
class RhythmResult:
    bpm: float
    bpm_confidence: float
    beats: np.ndarray  # tiempos (s) de cada pulso
    beat_in_bar: np.ndarray  # 1..numerador; pulsos previos al primer compás completo = anacrusa
    meter: tuple[int, int]
    meter_confidence: float
    downbeat_confidence: float
    ternary_subdivision: bool
    tempo_changes: list[tuple[float, float]] = field(default_factory=list)  # (tiempo, bpm)

    @property
    def downbeats(self) -> np.ndarray:
        return self.beats[self.beat_in_bar == 1]


def _z(x: np.ndarray) -> np.ndarray:
    s = x.std()
    return (x - x.mean()) / s if s > 1e-9 else np.zeros_like(x)


def _sample(env: np.ndarray, frames: np.ndarray, width: int = 2) -> np.ndarray:
    out = np.zeros(len(frames))
    for i, f in enumerate(frames):
        a, b = max(0, f - width), min(len(env), f + width + 1)
        out[i] = env[a:b].max() if b > a else 0.0
    return out


def _local_bpm(beats: np.ndarray, win: int = 9) -> np.ndarray:
    ibi = np.diff(beats)
    if len(ibi) < 3:
        return 60.0 / ibi if len(ibi) else np.array([])
    from scipy.signal import medfilt
    k = min(win, len(ibi) - (1 - len(ibi) % 2))
    k = k if k % 2 else k - 1
    return 60.0 / medfilt(ibi, max(1, k))


def _accept_double(ibi1: np.ndarray, ibi2: np.ndarray, tempo: float) -> bool:
    """¿El rastreo a doble tempo es consistente? Se exige que se enganche al doble (±3 %) y que
    sus intervalos no sean más irregulares que los del tempo simple."""
    if len(ibi2) <= 8 or len(ibi1) < 2:
        return False
    locked = abs(60.0 / float(np.median(ibi2)) - tempo * 2) / (tempo * 2) < 0.03
    regular = (ibi2.std() / ibi2.mean()) <= 1.15 * (ibi1.std() / ibi1.mean()) + 0.005
    return bool(locked and regular)


def _tempo_changes(beats: np.ndarray, min_beats: int = 8, rel: float = 0.04) -> list[tuple[float, float]]:
    lb = _local_bpm(beats)
    if len(lb) < 2 * min_beats:
        return [(float(beats[0]), float(np.median(lb)))] if len(lb) else []
    changes = [(float(beats[0]), float(np.median(lb[:min_beats])))]
    i = 0
    while i < len(lb):
        cur = changes[-1][1]
        if abs(lb[i] - cur) / cur > rel:
            seg = lb[i:i + min_beats]
            if len(seg) == min_beats and np.all(np.abs(seg - np.median(seg)) / np.median(seg) < rel):
                changes.append((float(beats[i]), float(np.median(seg))))
                i += min_beats
                continue
        i += 1
    # Tempo de cada tramo por regresión lineal; fusionar tramos casi iguales (< 3 %)
    idx = [int(np.searchsorted(beats, t)) for t, _ in changes] + [len(beats)]
    segs = []
    for k in range(len(changes)):
        a, b = idx[k], idx[k + 1]
        if b - a >= 4:
            bpm = 60.0 / float(np.polyfit(np.arange(b - a), beats[a:b], 1)[0])
        else:
            bpm = changes[k][1]
        if segs and abs(bpm - segs[-1][1]) / segs[-1][1] < 0.03:
            a0 = int(np.searchsorted(beats, segs[-1][0]))
            segs[-1] = (segs[-1][0], 60.0 / float(np.polyfit(np.arange(b - a0), beats[a0:b], 1)[0]))
        else:
            segs.append((changes[k][0], bpm))
    return [(t, round(b, 1)) for t, b in segs]


def analyze_rhythm(y: np.ndarray, sr: int, chroma_beats: np.ndarray | None = None,
                   meter_hint: tuple[int, int] | None = None) -> RhythmResult:
    """Analiza el ritmo. ``chroma_beats`` (12 x n_beats) opcional mejora el downbeat."""
    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP, aggregate=np.median)
    # Envolvente de graves (bombo / bajo) para acentos de compás
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=HOP))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
    low = S[freqs < 160].sum(axis=0)
    low_on = np.maximum(0.0, np.diff(np.log1p(low * 10), prepend=0.0))

    # Tempo global + local (permite cambios de tempo)
    tempo_global = float(np.atleast_1d(librosa.feature.tempo(onset_envelope=onset, sr=sr, hop_length=HOP))[0])
    _, beat_frames = librosa.beat.beat_track(onset_envelope=onset, sr=sr, hop_length=HOP,
                                             bpm=tempo_global, trim=False)
    beats = librosa.frames_to_time(beat_frames, sr=sr, hop_length=HOP)
    if len(beats) < 8:
        raise RuntimeError("No se detectaron suficientes pulsos (¿audio sin ritmo?)")

    # Desambiguación de octava: si en el punto medio entre pulsos hay ataques de
    # graves/medios casi tan fuertes como en los pulsos (p. ej. caja en 2 y 4 con el
    # pulso detectado en 1 y 3), el tempo real es el doble.
    mel_on = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP, fmax=2500, aggregate=np.median)
    if len(beat_frames) > 8 and tempo_global < 100:
        mids = ((beat_frames[:-1] + beat_frames[1:]) // 2).astype(int)
        on_b = _sample(mel_on, beat_frames[:-1])
        on_m = _sample(mel_on, mids)
        ratio = float(np.median(on_m) / (np.median(on_b) + 1e-9))
        # subdivisión binaria del pulso doble (corcheas a 1/4 y 3/4): descarta 6/8
        qf = np.r_[(3 * beat_frames[:-1] + beat_frames[1:]) // 4, (beat_frames[:-1] + 3 * beat_frames[1:]) // 4]
        tf3 = np.r_[(2 * beat_frames[:-1] + beat_frames[1:]) // 3, (beat_frames[:-1] + 2 * beat_frames[1:]) // 3]
        q_ratio = float(np.median(_sample(onset, qf.astype(int), 1)) /
                        (np.median(_sample(onset, tf3.astype(int), 1)) + 1e-9))
        if ratio > 0.75 and q_ratio > 1.1:
            # Solo se acepta el doble si el rastreador se "engancha" a él: mismo tempo (±3 %) y
            # pulsos no más irregulares. Los contratiempos fuertes (cumbia, reggae, ska) hacen que
            # la prueba anterior pase sin que el pulso real sea el doble (caso real "Luna Roja").
            _, bf2 = librosa.beat.beat_track(onset_envelope=onset, sr=sr, hop_length=HOP,
                                             bpm=tempo_global * 2, trim=False)
            b2 = librosa.frames_to_time(bf2, sr=sr, hop_length=HOP)
            if _accept_double(np.diff(beats), np.diff(b2), tempo_global):
                tempo_global *= 2
                beat_frames, beats = bf2, b2

    # Tempo local restringido a la octava del tempo global (evita errores x2 / x0.5)
    tg = librosa.feature.tempogram(onset_envelope=onset, sr=sr, hop_length=HOP, win_length=384)
    tf = librosa.tempo_frequencies(tg.shape[0], sr=sr, hop_length=HOP)
    band = (tf > tempo_global * 0.72) & (tf < tempo_global * 1.38)
    if band.sum() > 2 and tg.shape[1] > 16:
        from scipy.ndimage import median_filter
        local = tf[band][np.argmax(tg[band], axis=0)]
        local = median_filter(local, size=min(len(local), int(6 * sr / HOP)) | 1)
        core = local[int(4 * sr / HOP): -int(4 * sr / HOP) or None]
        if core.size and np.percentile(core, 90) / np.percentile(core, 10) > 1.05:
            _, bf2 = librosa.beat.beat_track(onset_envelope=onset, sr=sr, hop_length=HOP,
                                             bpm=local, trim=False)
            if len(bf2) >= 8:
                beat_frames = bf2
                beats = librosa.frames_to_time(beat_frames, sr=sr, hop_length=HOP)

    # Extrapolar pulsos perdidos al inicio (el rastreador suele omitir los primeros)
    period0 = float(np.median(np.diff(beats[:9])))
    rms = librosa.feature.rms(y=y, hop_length=HOP)[0]
    active = rms > 0.05 * (np.percentile(rms, 95) + 1e-9)
    pre = []
    t = beats[0] - period0
    while t >= -0.04:
        f0 = int(librosa.time_to_frames(max(t, 0.0), sr=sr, hop_length=HOP))
        if not active[f0: f0 + 4].any():
            break
        pre.append(max(t, 0.0))
        t -= period0
    if pre:
        beats = np.r_[pre[::-1], beats]
        beat_frames = librosa.time_to_frames(beats, sr=sr, hop_length=HOP)

    ibi = np.diff(beats)
    changes = _tempo_changes(beats)
    if len(changes) <= 1:  # tempo estable: regresión lineal (más precisa que la mediana)
        slope = float(np.polyfit(np.arange(len(beats)), beats, 1)[0])
        bpm = 60.0 / slope
        changes = [(float(beats[0]), round(bpm, 1))]
    else:
        bpm = float(60.0 / np.median(ibi))
    regularity = float(np.clip(1.0 - (np.std(ibi) / np.mean(ibi)) * 4, 0, 1))
    on_at_beats = _sample(onset, beat_frames)
    pulse_contrast = float(np.clip((on_at_beats.mean() / (onset.mean() + 1e-9) - 1.0) / 2.0, 0, 1))
    bpm_conf = round(0.6 * regularity + 0.4 * pulse_contrast, 3)

    # Subdivisión: energía a 1/2 vs 1/3 y 2/3 del pulso
    def sub_energy(fracs):
        vals = []
        for i in range(len(beats) - 1):
            for f in fracs:
                fr = int(librosa.time_to_frames(beats[i] + f * ibi[i], sr=sr, hop_length=HOP))
                vals.append(onset[max(0, fr - 1): fr + 2].max() if fr < len(onset) else 0)
        return float(np.mean(vals)) if vals else 0.0

    e_half = sub_energy([0.5])
    e_third = sub_energy([1 / 3, 2 / 3])
    ternary = e_third > 1.25 * e_half

    # Acento por pulso: graves + cambio armónico + onset
    low_acc = _z(_sample(low_on, beat_frames))
    on_acc = _z(on_at_beats)
    if chroma_beats is not None and chroma_beats.shape[1] == len(beats):
        cb = chroma_beats / (np.linalg.norm(chroma_beats, axis=0, keepdims=True) + 1e-9)
        hchange = np.r_[0.0, 1.0 - np.sum(cb[:, 1:] * cb[:, :-1], axis=0)]
        h_acc = _z(hchange)
    else:
        h_acc = np.zeros(len(beats))
    accent = 1.0 * low_acc + 1.0 * h_acc + 0.5 * on_acc

    def periodicity(lag: int) -> float:
        if len(accent) <= lag + 4:
            return 0.0
        a = accent - accent.mean()
        return float(np.dot(a[:-lag], a[lag:]) / (np.dot(a, a) + 1e-9))

    def phase_score(m: int) -> tuple[int, float, float]:
        scores = np.array([accent[p::m].mean() - np.delete(accent, np.s_[p::m]).mean() for p in range(m)])
        best = int(np.argmax(scores))
        srt = np.sort(scores)
        margin = float(srt[-1] - srt[-2]) if m > 1 else 0.0
        return best, float(scores[best]), margin

    if meter_hint:
        m = meter_hint[0] if not (meter_hint == (6, 8)) else 2
        meter_conf = 1.0
    else:
        p2, p3, p4, p6, p8 = (periodicity(k) for k in (2, 3, 4, 6, 8))
        s3 = phase_score(3)[1] + p3 + 0.5 * p6
        s4 = phase_score(4)[1] + p4 + 0.5 * p8
        s2 = phase_score(2)[1] + p2
        if s3 > max(s4, s2) * 1.1 and s3 > 0:
            m = 3
        else:
            m = 4  # por defecto 4/4; 2/4 solo con evidencia clara
            if s2 > s4 * 1.4 and p4 < 0.05:
                m = 2
        ordered = sorted([s2, s3, s4], reverse=True)
        meter_conf = float(np.clip((ordered[0] - ordered[1]) / (abs(ordered[0]) + 1e-9) + 0.3, 0, 1))

    phase, _, margin = phase_score(m)
    num, den = m, 4
    if ternary and m in (2, 4):
        num, den = (6, 8) if m == 2 else (12, 8)
    elif m == 3 and not meter_hint:
        # Ambigüedad 3/4 vs 6/8: se analiza a nivel de corchea (tatum binario
        # sobre el pulso detectado). En 6/8 la 4ª corchea lleva acento; en 3/4
        # lo llevan la 3ª y la 5ª.
        mids = beats[:-1] + 0.5 * ibi
        tat = np.sort(np.r_[beats, mids])
        tf = librosa.time_to_frames(tat, sr=sr, hop_length=HOP)
        acc_t = _z(_sample(low_on, tf)) + 0.5 * _z(_sample(onset, tf))
        n6 = (len(tat) // 6) * 6
        grid = acc_t[:n6].reshape(-1, 6) if n6 >= 24 else None
        if grid is not None:
            best = None
            for p0 in range(6):
                g = np.roll(grid.reshape(-1), -p0)[: n6 - 6].reshape(-1, 6).mean(axis=0)
                if best is None or g[0] > best[1][0]:
                    best = (p0, g)
            p0, g = best
            if g[3] > g[2] + 0.4 and g[3] > g[4] + 0.4:
                beats = tat[p0 % 3::3]
                bib = ((np.arange(len(beats)) - p0 // 3) % 2) + 1
                bpm = bpm * 2 / 3
                changes = [(t, round(x * 2 / 3, 1)) for t, x in changes]
                return RhythmResult(
                    bpm=round(bpm, 1), bpm_confidence=bpm_conf, beats=beats,
                    beat_in_bar=bib.astype(int), meter=(6, 8),
                    meter_confidence=round(float(np.clip(min(g[3] - g[2], g[3] - g[4]), 0, 1)), 3),
                    downbeat_confidence=round(float(np.clip((g[0] - g[3]) / 1.5, 0, 1)), 3),
                    ternary_subdivision=True, tempo_changes=changes)
    beat_in_bar = ((np.arange(len(beats)) - phase) % m) + 1
    down_conf = float(np.clip(margin / 1.5, 0, 1))

    return RhythmResult(
        bpm=round(bpm, 1), bpm_confidence=bpm_conf, beats=beats, beat_in_bar=beat_in_bar.astype(int),
        meter=(num, den), meter_confidence=round(meter_conf, 3), downbeat_confidence=round(down_conf, 3),
        ternary_subdivision=bool(ternary), tempo_changes=changes,
    )
