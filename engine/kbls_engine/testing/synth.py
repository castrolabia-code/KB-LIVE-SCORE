"""Generador de audio sintético con verdad de referencia conocida.

Sirve para pruebas automáticas reproducibles del motor (tempo, compases,
acordes, tonalidad, estructura) sin depender de grabaciones con derechos.
NO reemplaza la validación con música real: ver bench/README.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from kbls_engine.theory.chords import parse_chord, to_mir_eval

SR = 22050


@dataclass
class SynthSong:
    y: np.ndarray
    sr: int
    beats: np.ndarray
    downbeats: np.ndarray
    chords: list[tuple[float, float, str]]  # (inicio, fin, cifrado)
    sections: list[tuple[float, float, str]] = field(default_factory=list)
    bpm: float = 0.0
    meter: tuple[int, int] = (4, 4)

    def mir_eval_chords(self):
        iv = np.array([[a, b] for a, b, _ in self.chords])
        return iv, [to_mir_eval(s) for _, _, s in self.chords]


def _tone(freq: float, n: int, sr: int, decay: float, harmonics: int = 6, bright: float = 1.0) -> np.ndarray:
    t = np.arange(n) / sr
    out = np.zeros(n, dtype=np.float64)
    for h in range(1, harmonics + 1):
        f = freq * h
        if f > sr / 2.2:
            break
        out += (bright ** (h - 1)) / h * np.sin(2 * np.pi * f * t)
    env = np.exp(-t / decay) * np.minimum(1.0, t / 0.005)
    return out * env


def _midi_hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def _voicing(symbol: str) -> tuple[list[int], int]:
    c = parse_chord(symbol)
    pcs = [(c.root + i) % 12 for i in (c.intervals or (0, 4, 7))]
    notes = sorted({57 + ((pc - 57) % 12) for pc in pcs})  # A3..G#4 aprox.
    bass_pc = c.bass if c.bass is not None else c.root
    bass = 36 + ((bass_pc - 36) % 12)  # C2..B2
    return notes, bass


def _kick(n, sr):
    t = np.arange(n) / sr
    f = 50 + 90 * np.exp(-t / 0.03)
    return np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t / 0.12)


def _noise(n, sr, decay, rng, hp=True):
    t = np.arange(n) / sr
    x = rng.standard_normal(n)
    if hp:
        x = np.diff(x, prepend=0.0)
    return x * np.exp(-t / decay) * 0.3


def render(progression: list[tuple[str, float]], bpm: float = 100.0, meter: tuple[int, int] = (4, 4),
           ternary: bool = False, drums: bool = True, comp: str = "beat", sr: int = SR,
           sections: list[tuple[str, int]] | None = None, seed: int = 0,
           tempo_curve: list[tuple[int, float]] | None = None, lead_in_sec: float = 0.0) -> SynthSong:
    """Sintetiza una progresión.

    progression: lista de (cifrado, duración en pulsos). Usar "N" para silencio armónico.
    meter: (numerador de pulsos, denominador). Para 6/8 usar meter=(2, 8) con ternary=True
    (dos pulsos de negra con puntillo, subdivisión ternaria).
    tempo_curve: [(nº de pulso desde el cual rige, bpm)] para cambios de tempo.
    sections: [(etiqueta, cantidad de compases)] solo como verdad de referencia.
    """
    rng = np.random.default_rng(seed)
    beats_per_bar = meter[0]
    total_beats = int(round(sum(d for _, d in progression)))
    # Tiempos de pulso
    curve = dict(tempo_curve or [])
    t = lead_in_sec
    beat_times = []
    cur_bpm = bpm
    for b in range(total_beats + 1):
        if b in curve:
            cur_bpm = curve[b]
        beat_times.append(t)
        t += 60.0 / cur_bpm
    beat_times = np.array(beat_times)
    dur = beat_times[-1] + 2.0
    y = np.zeros(int(dur * sr) + sr)

    def beat_to_time(bpos: float) -> float:
        i = int(np.floor(bpos))
        i = min(i, len(beat_times) - 2)
        return beat_times[i] + (bpos - i) * (beat_times[i + 1] - beat_times[i])

    def add(sig, start_s, gain):
        i0 = int(start_s * sr)
        i1 = min(len(y), i0 + len(sig))
        y[i0:i1] += gain * sig[: i1 - i0]

    chords = []
    pos = 0.0
    sub = 3 if ternary else 2
    for sym, d in progression:
        t0, t1 = beat_to_time(pos), beat_to_time(pos + d)
        chords.append((t0, t1, sym))
        if sym != "N":
            notes, bass = _voicing(sym)
            # acompañamiento: ataque en cada pulso (o cada subdivisión)
            step = 1.0 / sub if comp == "sub" else 1.0
            k = 0.0
            while k < d - 1e-6:
                ts = beat_to_time(pos + k)
                te = beat_to_time(min(pos + k + step, pos + d))
                n = int((te - ts) * sr) + int(0.05 * sr)
                for m in notes:
                    add(_tone(_midi_hz(m), n, sr, decay=0.6, harmonics=5, bright=0.6), ts, 0.12)
                k += step
            n = int((t1 - t0) * sr)
            add(_tone(_midi_hz(bass), n, sr, decay=1.2, harmonics=4, bright=0.5), t0, 0.35)
        pos += d

    if drums:
        for b in range(total_beats):
            tb = beat_times[b]
            in_bar = b % beats_per_bar
            if in_bar == 0:
                add(_kick(int(0.4 * sr), sr), tb, 0.9)
            elif beats_per_bar == 4 and in_bar == 2:
                add(_kick(int(0.4 * sr), sr), tb, 0.55)
            if beats_per_bar >= 3 and in_bar in ((1, 3) if beats_per_bar == 4 else (2,) if beats_per_bar == 3 else ()):
                add(_noise(int(0.2 * sr), sr, 0.06, rng, hp=False), tb, 0.5)
            if beats_per_bar == 2 and in_bar == 1:
                add(_noise(int(0.2 * sr), sr, 0.06, rng, hp=False), tb, 0.5)
            for s in range(sub):
                add(_noise(int(0.05 * sr), sr, 0.012, rng), beat_to_time(b + s / sub), 0.25 if s == 0 else 0.15)

    y = y[: int((beat_times[-1] + 1.0) * sr)]
    y = (y / (np.max(np.abs(y)) + 1e-9) * 0.8).astype(np.float32)
    beats = beat_times[:-1]
    downbeats = beats[::beats_per_bar]
    sec = []
    if sections:
        bar = 0
        for lab, nbars in sections:
            a = beat_times[bar * beats_per_bar]
            b = beat_times[min((bar + nbars) * beats_per_bar, total_beats)]
            sec.append((a, b, lab))
            bar += nbars
    return SynthSong(y, sr, beats, downbeats, chords, sec, bpm, (beats_per_bar, meter[1]))


def bars(symbols: list[str], beats_per_bar: int = 4) -> list[tuple[str, float]]:
    """Ayuda: un acorde por compás. "Am7 G" dentro de un ítem = dos acordes repartidos."""
    out = []
    for item in symbols:
        parts = item.split()
        for p in parts:
            out.append((p, beats_per_bar / len(parts)))
    return out


def pop_song(bpm: float = 100.0, seed: int = 0) -> SynthSong:
    intro = ["Am7", "Am7", "Dm7", "Dm7"]
    verse = ["Am", "F", "C", "G", "Am", "F", "C", "E7"]
    chorus = ["F", "G", "C", "Am", "F", "G", "C C/E", "G"]
    prog = bars(intro + verse + chorus + verse + chorus + intro)
    sections = [("intro", 4), ("verse", 8), ("chorus", 8), ("verse", 8), ("chorus", 8), ("outro", 4)]
    return render(prog, bpm=bpm, sections=sections, seed=seed)
