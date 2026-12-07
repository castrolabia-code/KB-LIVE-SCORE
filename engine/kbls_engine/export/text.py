"""Exportación a TXT (cifrado sobre la letra) y ChordPro."""
from __future__ import annotations

from kbls_engine.theory.chords import pc_of, transpose_chord, transpose_key

SECTION_NAMES = {
    "es": {"intro": "INTRODUCCIÓN", "verse": "ESTROFA", "prechorus": "PREESTRIBILLO", "chorus": "ESTRIBILLO",
           "bridge": "PUENTE", "interlude": "INTERLUDIO", "solo": "SOLO", "break": "CORTE", "outro": "FINAL",
           "section": "SECCIÓN", "tag": "TAG", "coda": "CODA"},
    "en": {"intro": "INTRO", "verse": "VERSE", "prechorus": "PRE-CHORUS", "chorus": "CHORUS", "bridge": "BRIDGE",
           "interlude": "INTERLUDE", "solo": "SOLO", "break": "BREAK", "outro": "OUTRO", "section": "SECTION",
           "tag": "TAG", "coda": "CODA"},
}
_CP_ENV = {"verse": "verse", "chorus": "chorus", "bridge": "bridge", "prechorus": "verse"}


def get_version(project: dict, version_id: str | None = None) -> dict:
    vid = version_id or project["activeVersionId"]
    return next(v for v in project["versions"] if v["id"] == vid)


def section_titles(sections: list[dict], lang: str) -> list[str]:
    names = SECTION_NAMES.get(lang, SECTION_NAMES["es"])
    counts: dict[str, int] = {}
    totals: dict[str, int] = {}
    for s in sections:
        totals[s["type"]] = totals.get(s["type"], 0) + 1
    out = []
    for s in sections:
        counts[s["type"]] = counts.get(s["type"], 0) + 1
        base = s.get("label") or names.get(s["type"], s["type"].upper())
        if not s.get("label") and totals[s["type"]] > 1 and s["type"] in ("verse", "chorus", "interlude", "solo"):
            base += f" {counts[s['type']]}"
        out.append(base)
    return out


def chord_over_lyric(text: str, anchors: list[dict]) -> tuple[str, str]:
    """Devuelve (línea de acordes, línea de letra) sin superposición de acordes."""
    lyric = text
    chord_line = ""
    shift = 0
    for a in sorted(anchors, key=lambda x: x["pos"]):
        pos = a["pos"] + shift
        sym = a["symbol"]
        if len(chord_line) > pos - 1 and chord_line.strip():
            # el acorde anterior no entra: se agregan espacios en la letra
            need = len(chord_line) + 1 - pos
            lyric = lyric[:pos] + " " * need + lyric[pos:] if pos <= len(lyric) else lyric
            shift += need
            pos += need
        chord_line = chord_line.ljust(pos) + sym
    return chord_line.rstrip(), lyric


def _cells(row: dict) -> list[str]:
    return ["%" if c.get("repeat") else c["text"] for c in row["bars"]]


def _bars_block(rows: list[dict]) -> list[str]:
    """Filas de compases con columnas alineadas dentro de la sección."""
    cells = [_cells(r) for r in rows]
    ncol = max(len(c) for c in cells)
    widths = [max((len(c[k]) for c in cells if k < len(c)), default=1) for k in range(ncol)]
    return ["| " + " | ".join(x.ljust(widths[k]) for k, x in enumerate(c)) + " |" for c in cells]


def transposed_version(v: dict, semitones: int, prefer: str = "auto") -> dict:
    """Copia de la versión transportada (cifrado y tonalidad). El audio no se toca."""
    import copy
    nv = copy.deepcopy(v)
    if semitones % 12 == 0 and prefer == "auto":
        return nv
    new_tonic = transpose_key(v["key"]["tonic"], v["key"]["mode"], semitones, prefer)
    key = (pc_of(new_tonic), v["key"]["mode"])

    def tr(sym: str) -> str:
        return sym if sym in ("N.C.", "%") else transpose_chord(sym, semitones, prefer, key)
    for c in nv["chords"]:
        c["symbol"] = tr(c["symbol"])
    for s in nv["sections"]:
        for ln in s.get("lines", []):
            if ln["kind"] == "lyric":
                for a in ln["chords"]:
                    a["symbol"] = tr(a["symbol"])
            elif ln["kind"] == "bars":
                for cell in ln["bars"]:
                    cell["text"] = " ".join(tr(x) if x != "." else x for x in cell["text"].split())
    nv["key"] = {"tonic": new_tonic, "mode": v["key"]["mode"]}
    nv["transpose"] = v.get("transpose", 0) + semitones
    return nv


def to_text(project: dict, version_id: str | None = None, lang: str = "es") -> str:
    v = get_version(project, version_id)
    md = project["metadata"]
    mode = {"es": {"major": "mayor", "minor": "menor"}, "en": {"major": "major", "minor": "minor"}}[lang]
    lbl = {"es": ("Tonalidad", "Compás", "compases"), "en": ("Key", "Time", "bars")}[lang]
    out = [md["title"].upper()]
    if md.get("artist"):
        out.append(md["artist"])
    out.append(f"{lbl[0]}: {v['key']['tonic']} {mode[v['key']['mode']]} · {round(v['bpm'])} BPM · "
               f"{lbl[1]}: {v['meter'][0]}/{v['meter'][1]}")
    out.append("")
    for s, title in zip(v["sections"], section_titles(v["sections"], lang)):
        nbars = s["endBar"] - s["startBar"]
        only_bars = all(ln["kind"] == "bars" for ln in s.get("lines", []))
        out.append(f"{title} — {nbars} {lbl[2].upper()}" if only_bars else title)
        pending: list[dict] = []
        for ln in s.get("lines", []) + [{"kind": "end"}]:
            if ln["kind"] == "bars":
                pending.append(ln)
                continue
            if pending:
                out += _bars_block(pending)
                pending = []
            if ln["kind"] == "lyric":
                cl, ll = chord_over_lyric(ln["text"], ln["chords"])
                if cl:
                    out.append(cl)
                out.append(ll + ("  (?)" if ln.get("uncertain") else ""))
            elif ln["kind"] == "note":
                out.append(f"[{ln.get('text', '')}]")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def to_chordpro(project: dict, version_id: str | None = None, lang: str = "es") -> str:
    v = get_version(project, version_id)
    md = project["metadata"]
    key = v["key"]["tonic"] + ("m" if v["key"]["mode"] == "minor" else "")
    out = [f"{{title: {md['title']}}}"]
    if md.get("artist"):
        out.append(f"{{artist: {md['artist']}}}")
    out += [f"{{key: {key}}}", f"{{tempo: {round(v['bpm'])}}}", f"{{time: {v['meter'][0]}/{v['meter'][1]}}}", ""]
    for s, title in zip(v["sections"], section_titles(v["sections"], lang)):
        env = _CP_ENV.get(s["type"])
        only_bars = all(ln["kind"] == "bars" for ln in s.get("lines", []))
        if only_bars:
            out.append(f"{{start_of_grid: label=\"{title}\"}}")
        elif env:
            out.append(f"{{start_of_{env}: label=\"{title}\"}}")
        else:
            out.append(f"{{comment: {title}}}")
        for ln in s.get("lines", []):
            if ln["kind"] == "lyric":
                txt = ln["text"]
                for a in sorted(ln["chords"], key=lambda x: -x["pos"]):
                    txt = txt[: a["pos"]] + f"[{a['symbol']}]" + txt[a["pos"]:]
                out.append(txt)
            elif ln["kind"] == "bars":
                out.append("| " + " | ".join("%" if c.get("repeat") else c["text"] for c in ln["bars"]) + " |")
            elif ln["kind"] == "note":
                out.append(f"{{comment: {ln.get('text', '')}}}")
        if only_bars:
            out.append("{end_of_grid}")
        elif env:
            out.append(f"{{end_of_{env}}}")
        out.append("")
    return "\n".join(out).rstrip() + "\n"
