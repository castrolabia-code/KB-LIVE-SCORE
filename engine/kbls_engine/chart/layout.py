"""Construcción del documento musical: compases, acordes ubicados sobre la
letra y secciones instrumentales en rejilla de compases.

Produce el bloque ``sections[].lines`` del formato .kbls, que los
visualizadores (Windows/Android) y los exportadores consumen sin recalcular.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

import numpy as np

from kbls_engine.theory.chords import parse_chord, ChordParseError


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


@dataclass
class BarGrid:
    starts: np.ndarray  # inicio de cada compás (s)
    ends: np.ndarray
    beats_per_bar: list[int]
    beat_times: list[np.ndarray]  # tiempos de pulso de cada compás

    def locate(self, t: float) -> tuple[int, float]:
        """(índice de compás, pulso 1-based fraccional) para un tiempo."""
        i = int(np.searchsorted(self.starts, t + 1e-6) - 1)
        i = max(0, min(i, len(self.starts) - 1))
        bt = self.beat_times[i]
        k = int(np.searchsorted(bt, t + 1e-6) - 1)
        k = max(0, min(k, len(bt) - 1))
        nxt = bt[k + 1] if k + 1 < len(bt) else self.ends[i]
        frac = (t - bt[k]) / max(nxt - bt[k], 1e-6)
        return i, round(1 + k + float(np.clip(frac, 0, 0.999)), 2)


def build_bar_grid(beats: np.ndarray, beat_in_bar: np.ndarray, duration: float) -> BarGrid:
    down = np.flatnonzero(beat_in_bar == 1)
    period = float(np.median(np.diff(beats))) if len(beats) > 1 else 0.5
    m = int(beat_in_bar.max())
    starts, ends, bpb, bts = [], [], [], []
    if len(down) and down[0] > 0:  # anacrusa: compás incompleto inicial
        starts.append(float(beats[0]))
        bts.append(beats[: down[0]])
        bpb.append(int(down[0]))
    for k, d in enumerate(down):
        e = down[k + 1] if k + 1 < len(down) else len(beats)
        starts.append(float(beats[d]))
        bts.append(beats[d:e])
        bpb.append(int(e - d) if k + 1 < len(down) else m)
    for i in range(len(starts)):
        ends.append(starts[i + 1] if i + 1 < len(starts) else min(duration, starts[i] + bpb[i] * period))
    return BarGrid(np.array(starts), np.array(ends), bpb, bts)


def chords_to_records(events, grid: BarGrid, spell) -> list[dict]:
    out = []
    for e in events:
        if e.end - e.start < 0.05:
            continue
        bar, beat = grid.locate(e.start)
        sym = "N.C." if e.is_nc else spell(e)
        dur_beats = _beats_between(grid, e.start, e.end)
        out.append({"id": new_id("c"), "start": round(e.start, 3), "end": round(e.end, 3), "bar": bar,
                    "beat": beat, "durBeats": dur_beats, "symbol": sym,
                    "confidence": round(float(e.confidence), 3), "edited": False})
    return out


def _beats_between(grid: BarGrid, t0: float, t1: float) -> float:
    allb = np.concatenate(grid.beat_times) if grid.beat_times else np.array([])
    if len(allb) < 2:
        return 0.0
    i0 = np.interp(t0, allb, np.arange(len(allb)))
    i1 = np.interp(t1, allb, np.arange(len(allb)))
    if t1 > allb[-1]:
        i1 = len(allb) - 1 + (t1 - allb[-1]) / float(np.median(np.diff(allb)))
    return round(float(i1 - i0) * 2) / 2  # redondeo a corchea


def bar_chords(chords: list[dict], bar: int, beats_in_bar: int) -> list[tuple[float, str]]:
    """Acordes activos en un compás: [(pulso de inicio, cifrado)]. Incluye el que viene sonando."""
    res: list[tuple[float, str]] = []
    prev = None
    for c in chords:
        if c["bar"] < bar:
            prev = c
        elif c["bar"] == bar:
            res.append((float(c["beat"]), c["symbol"]))
    if not res or res[0][0] > 1.0:
        if prev is not None:
            res.insert(0, (1.0, prev["symbol"]))
    return res


def format_bar(entries: list[tuple[float, str]], beats_in_bar: int) -> str:
    """"Am7" o "Am7 . G/B ." (un símbolo o punto por pulso) si hay varios acordes."""
    if not entries:
        return "%"
    slot_map: dict[int, str] = {}
    for beat, sym in entries:
        slot_map[min(beats_in_bar - 1, max(0, int(round(beat)) - 1))] = sym
    entries = [(k + 1.0, v) for k, v in sorted(slot_map.items())]
    if len(entries) == 1:
        return entries[0][1]
    slots = ["."] * beats_in_bar
    for beat, sym in entries:
        k = min(beats_in_bar - 1, max(0, int(round(beat)) - 1))
        slots[k] = sym
    return " ".join(slots)


def anchor_chords_in_line(line: dict, chords: list[dict], owned_until: float | None = None) -> list[dict]:
    """Ubica sobre la letra los acordes que suenan desde el inicio de la línea hasta
    ``owned_until`` (inicio de la línea siguiente). Ningún acorde se pierde: los que
    caen después de la última palabra se colocan al final de la línea."""
    words = line.get("words") or []
    text = line["text"]
    if not words or line.get("start") is None:
        return []
    pos, cur = [], 0
    for w in words:
        i = text.find(w["t"], cur)
        i = cur if i < 0 else i
        pos.append(i)
        cur = i + len(w["t"])
    t0 = line["start"]
    t_end = owned_until if owned_until is not None else line["end"]
    t_words_end = line["end"] if line.get("end") is not None else t0
    sounding = [c for c in chords if c["start"] <= t0 + 0.3 and c["end"] > t0 + 0.3]
    later = [c for c in chords if t0 + 0.3 < c["start"] < t_end - 0.3]
    active = [c for c in sounding[-1:] + later if c["symbol"] != "N.C."]
    anchors: list[dict] = []
    tail = len(text) + 2
    for c in active:
        t = max(c["start"], t0)
        if t > t_words_end + 0.25:
            p = tail
            tail += len(c["symbol"]) + 2
        else:
            best = 0
            for k, w in enumerate(words):
                if w.get("s") is not None and w["s"] <= t + 0.15:
                    best = k
            p = pos[best]
            if anchors and anchors[-1]["pos"] >= p:
                nxt = next((pos[k] for k in range(len(pos)) if pos[k] > anchors[-1]["pos"]), None)
                p = nxt if nxt is not None else tail
                if p == tail:
                    tail += len(c["symbol"]) + 2
        anchors.append({"pos": p, "chordId": c["id"], "symbol": c["symbol"]})
    return anchors


def layout_sections(sections: list[dict], chords: list[dict], lyric_lines: list[dict], grid: BarGrid,
                    bars_per_row: int = 4) -> None:
    """Completa ``section['lines']`` en el lugar."""
    for sec in sections:
        a, b = sec["startBar"], sec["endBar"]
        t0, t1 = float(grid.starts[a]), float(grid.ends[b - 1])
        lines = [ln for ln in lyric_lines if ln.get("start") is not None and t0 - 0.2 <= ln["start"] < t1 - 0.2]
        out = []
        if lines:
            first_bar = grid.locate(lines[0]["start"] + 0.1)[0]
            if first_bar - a >= 1:  # compases instrumentales antes de la primera línea
                out += _bar_rows(range(a, first_bar), chords, grid, bars_per_row)
            for k, ln in enumerate(lines):
                nxt = lines[k + 1]["start"] if k + 1 < len(lines) else t1
                words_end_bar = grid.locate((ln["end"] or ln["start"]) + 0.1)[0]
                next_bar = grid.locate(nxt + 0.1)[0] if k + 1 < len(lines) else b
                # hueco instrumental largo (>= 4 compases) tras la línea: se escribe en compases
                long_gap = next_bar - (words_end_bar + 1) >= 4
                own = float(grid.starts[words_end_bar + 1]) if long_gap else nxt
                out.append({"kind": "lyric", "lineId": ln["id"], "text": ln["text"],
                            "chords": anchor_chords_in_line(ln, chords, own), "uncertain": ln.get("uncertain", False)})
                if long_gap:
                    out += _bar_rows(range(words_end_bar + 1, next_bar), chords, grid, bars_per_row)
        else:
            out += _bar_rows(range(a, b), chords, grid, bars_per_row)
        sec["lines"] = out


def _bar_rows(bars, chords, grid: BarGrid, per_row: int) -> list[dict]:
    bars = list(bars)
    rows = []
    for k in range(0, len(bars), per_row):
        chunk = bars[k:k + per_row]
        cells = []
        prev_txt = None
        for i in chunk:
            txt = format_bar(bar_chords(chords, i, grid.beats_per_bar[i]), grid.beats_per_bar[i])
            cells.append({"bar": i, "text": txt, "repeat": txt == prev_txt})
            prev_txt = txt
        rows.append({"kind": "bars", "bars": cells})
    return rows


def symbol_is_valid(sym: str) -> bool:
    if sym in ("N.C.", "%"):
        return True
    try:
        parse_chord(sym)
        return True
    except ChordParseError:
        return False
