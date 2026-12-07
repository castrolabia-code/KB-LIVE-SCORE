"""Exportación PDF: canción individual y repertorio completo.

ReportLab (licencia BSD). Los acordes se ubican midiendo el ancho real del
texto de la letra (tipografía proporcional), sin superponerse. Las líneas
acorde+letra y las filas de compases nunca se parten entre páginas; los
encabezados de sección se mantienen con su primer renglón.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, KeepTogether, PageBreak,
                                PageTemplate, Paragraph, Spacer)
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus.tableofcontents import TableOfContents

from kbls_engine.export.text import SECTION_NAMES, get_version, section_titles, transposed_version

PAGE_SIZES = {"A4": A4, "LETTER": LETTER}


@dataclass
class PdfOptions:
    page_size: str | tuple[float, float] = "A4"
    lyric_size: float = 13
    chord_size: float = 13
    title_size: float = 22
    margins_mm: float = 14
    columns: int = 1
    theme: str = "light"  # "light" | "dark"
    chord_color: str = "#168A83"
    font: str = "Helvetica"
    font_bold: str = "Helvetica-Bold"
    new_page_per_song: bool = True
    bar_numbers: bool = True
    lang: str = "es"
    transpose: dict[str, int] = field(default_factory=dict)  # id de proyecto -> semitonos

    @property
    def size(self):
        return PAGE_SIZES.get(self.page_size, A4) if isinstance(self.page_size, str) else self.page_size

    @property
    def bg(self):
        return colors.HexColor("#141821") if self.theme == "dark" else colors.white

    @property
    def fg(self):
        return colors.HexColor("#F2F2F2") if self.theme == "dark" else colors.HexColor("#141821")

    @property
    def accent(self):
        return colors.HexColor("#E9B65D") if self.theme == "dark" else colors.HexColor("#9A6B12")


class ChordLyric(Flowable):
    def __init__(self, text: str, anchors: list[dict], o: PdfOptions, uncertain: bool = False):
        super().__init__()
        self.text, self.anchors, self.o, self.uncertain = text, anchors, o, uncertain
        self._layout()

    def _layout(self):
        o = self.o
        placed = []
        last_end = -1e9
        extra = 0.0  # desplazamiento acumulado cuando un acorde no entra
        self.lyric_pieces = []
        prev = 0
        for a in sorted(self.anchors, key=lambda x: x["pos"]):
            pos = min(a["pos"], len(self.text))
            x = stringWidth(self.text[:pos], o.font, o.lyric_size) + extra
            if a["pos"] > len(self.text):  # acorde tras la última palabra
                x = max(x, last_end + o.chord_size * 0.6)
            if x < last_end + o.chord_size * 0.4:
                shift = last_end + o.chord_size * 0.4 - x
                self.lyric_pieces.append((prev, pos, extra))
                prev = pos
                extra += shift
                x += shift
            w = stringWidth(a["symbol"], o.font_bold, o.chord_size)
            placed.append((x, a["symbol"]))
            last_end = x + w
        self.lyric_pieces.append((prev, len(self.text), extra))
        self.chords = placed
        self.has_chords = bool(placed)
        self.height = o.lyric_size * 1.25 + (o.chord_size * 1.15 if placed else 0)

    def wrap(self, aw, ah):
        self.width = aw
        return aw, self.height

    def draw(self):
        c, o = self.canv, self.o
        y_lyr = 2
        if self.has_chords:
            c.setFont(o.font_bold, o.chord_size)
            c.setFillColor(colors.HexColor(o.chord_color))
            for x, s in self.chords:
                c.drawString(x, y_lyr + o.lyric_size * 1.15, s)
        c.setFont(o.font, o.lyric_size)
        c.setFillColor(colors.HexColor("#B4532A") if self.uncertain else o.fg)
        for a, b, dx in self.lyric_pieces:
            c.drawString(stringWidth(self.text[:a], o.font, o.lyric_size) + dx, y_lyr, self.text[a:b])


class BarRow(Flowable):
    def __init__(self, cells: list[dict], o: PdfOptions, per_row: int = 4):
        super().__init__()
        self.cells, self.o, self.per_row = cells, o, per_row
        self.height = o.chord_size * 2.0

    def wrap(self, aw, ah):
        self.width = aw
        return aw, self.height

    def draw(self):
        c, o = self.canv, self.o
        cw = min(self.width / self.per_row, 48 * mm)
        y = self.height * 0.3
        c.setStrokeColor(o.fg)
        c.setLineWidth(0.8)
        for i, cell in enumerate(self.cells):
            x0 = i * cw
            c.line(x0, 0, x0, self.height * 0.9)
            txt = "%" if cell.get("repeat") else cell["text"]
            c.setFillColor(colors.HexColor(o.chord_color))
            size = o.chord_size
            while stringWidth(txt, o.font_bold, size) > cw - 8 and size > 7:
                size -= 0.5
            c.setFont(o.font_bold, size)
            c.drawString(x0 + 5, y, txt)
            if o.bar_numbers:
                c.setFont(o.font, 6.5)
                c.setFillColor(colors.grey)
                c.drawString(x0 + 2, self.height * 0.92, str(cell["bar"] + 1))
        x_end = len(self.cells) * cw
        c.line(x_end, 0, x_end, self.height * 0.9)


class _Doc(BaseDocTemplate):
    def __init__(self, path, o: PdfOptions, footer: str, **kw):
        super().__init__(str(path), pagesize=o.size, leftMargin=o.margins_mm * mm, rightMargin=o.margins_mm * mm,
                         topMargin=o.margins_mm * mm, bottomMargin=o.margins_mm * mm + 6 * mm, **kw)
        self.o = o
        self.footer = footer
        W, H = o.size
        gap = 8 * mm
        fw = (W - 2 * o.margins_mm * mm - gap * (o.columns - 1)) / o.columns
        frames = [Frame(o.margins_mm * mm + i * (fw + gap), self.bottomMargin, fw, H - self.topMargin - self.bottomMargin,
                        id=f"c{i}", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
                  for i in range(o.columns)]
        self.addPageTemplates([PageTemplate(id="main", frames=frames, onPage=self._decorate)])
        self._song_no = 0

    def _decorate(self, c, doc):
        o = self.o
        W, H = o.size
        c.saveState()
        c.setFillColor(o.bg)
        c.rect(0, 0, W, H, stroke=0, fill=1)
        c.setFont(o.font, 8)
        c.setFillColor(colors.grey)
        c.drawString(o.margins_mm * mm, 7 * mm, self.footer)
        c.drawRightString(W - o.margins_mm * mm, 7 * mm, str(doc.page))
        c.restoreState()

    def afterFlowable(self, f):
        if isinstance(f, Paragraph) and getattr(f, "_kbls_song", None):
            key, title = f._kbls_song
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(title, key, level=0)
            self.notify("TOCEntry", (0, title, self.page, key))
        elif isinstance(f, Paragraph) and getattr(f, "_kbls_section", None):
            key, title = f._kbls_section
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(title, key, level=1, closed=True)


def _styles(o: PdfOptions):
    return {
        "title": ParagraphStyle("t", fontName=o.font_bold, fontSize=o.title_size, leading=o.title_size * 1.2,
                                textColor=o.fg, spaceAfter=2),
        "sub": ParagraphStyle("s", fontName=o.font, fontSize=11, leading=14, textColor=colors.grey, spaceAfter=8),
        "sec": ParagraphStyle("h", fontName=o.font_bold, fontSize=o.lyric_size * 0.85, leading=o.lyric_size * 1.2,
                              textColor=o.accent, spaceBefore=8, spaceAfter=3),
        "note": ParagraphStyle("n", fontName="Helvetica-Oblique", fontSize=o.lyric_size * 0.8,
                               leading=o.lyric_size, textColor=o.accent),
        "toc": ParagraphStyle("toc", fontName=o.font, fontSize=12, leading=18, textColor=o.fg),
    }


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _song_story(project: dict, o: PdfOptions, idx: int, number: int | None, st) -> list:
    v = get_version(project)
    semis = o.transpose.get(project["id"], 0)
    if semis:
        v = transposed_version(v, semis)
    md = project["metadata"]
    mode = {"es": {"major": "mayor", "minor": "menor"}, "en": {"major": "major", "minor": "minor"}}[o.lang]
    title = f"{number}. {md['title']}" if number else md["title"]
    p = Paragraph(_esc(title), st["title"])
    p._kbls_song = (f"song{idx}", title)
    meta = f"{_esc(md.get('artist', ''))}{' · ' if md.get('artist') else ''}" \
           f"{v['key']['tonic']} {mode[v['key']['mode']]} · {round(v['bpm'])} BPM · {v['meter'][0]}/{v['meter'][1]}"
    story: list = [p, Paragraph(meta, st["sub"])]
    names = section_titles(v["sections"], o.lang)
    for si, (sec, name) in enumerate(zip(v["sections"], names)):
        nb = sec["endBar"] - sec["startBar"]
        only_bars = all(ln["kind"] == "bars" for ln in sec.get("lines", []))
        label = f"{name} — {nb} {'COMPASES' if o.lang == 'es' else 'BARS'}" if only_bars else name
        if sec.get("repeat", 1) > 1:
            label += f"  ×{sec['repeat']}"
        hp = Paragraph(_esc(label), st["sec"])
        hp._kbls_section = (f"song{idx}s{si}", name)
        blocks = []
        for ln in sec.get("lines", []):
            if ln["kind"] == "lyric":
                blocks.append(ChordLyric(ln["text"], ln["chords"], o, ln.get("uncertain", False)))
            elif ln["kind"] == "bars":
                blocks.append(BarRow(ln["bars"], o))
            elif ln["kind"] == "note":
                blocks.append(Paragraph(_esc(ln.get("text", "")), st["note"]))
        for a in v.get("annotations", []):
            if a.get("sectionId") == sec["id"]:
                blocks.append(Paragraph("✎ " + _esc(a["text"]), st["note"]))
        story.append(KeepTogether([hp] + blocks[:2]))  # encabezado nunca huérfano
        story += blocks[2:]
    return story


def song_pdf(projects: list[dict], path: str | Path, opts: PdfOptions | None = None, lang: str | None = None,
             setlist_name: str | None = None, blocks: list[tuple[str, int]] | None = None) -> None:
    """Genera un PDF. Con ``setlist_name`` agrega portada con índice interactivo.

    blocks: [(nombre de tanda, índice de la primera canción)] para separar tandas.
    """
    o = opts or PdfOptions()
    if lang:
        o.lang = lang
    st = _styles(o)
    footer = f"KB LIVE SCORE · {setlist_name}" if setlist_name else "KB LIVE SCORE"
    doc = _Doc(path, o, footer, title=setlist_name or projects[0]["metadata"]["title"], author="KB LIVE SCORE")
    story: list = []
    if setlist_name:
        story.append(Paragraph(_esc(setlist_name), st["title"]))
        total = sum(p["metadata"].get("durationSec", 0) for p in projects)
        lbl = "canciones" if o.lang == "es" else "songs"
        story.append(Paragraph(f"{len(projects)} {lbl} · {int(total // 60)}:{int(total % 60):02d}", st["sub"]))
        toc = TableOfContents()
        toc.levelStyles = [st["toc"]]
        toc.dotsMinLevel = 0
        story += [toc, PageBreak()]
    block_starts = dict((i, n) for n, i in (blocks or []))
    for i, p in enumerate(projects):
        if i in block_starts:
            story.append(Paragraph(_esc(block_starts[i]), st["sec"]))
        story += _song_story(p, o, i, i + 1 if setlist_name else None, st)
        if i + 1 < len(projects):
            story.append(PageBreak() if o.new_page_per_song else CondPageBreak(60 * mm))
        else:
            story.append(Spacer(1, 1))
    doc.multiBuild(story)


__all__ = ["PdfOptions", "song_pdf", "SECTION_NAMES"]
