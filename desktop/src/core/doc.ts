/**
 * Modelo de documento .kbls y operaciones de edición (puras, sin efectos).
 * La versión "Original" es de solo lectura: la primera edición crea una copia editable.
 */
import { pcOf, transposeCell, transposeChord, transposeKey, parseChord, type Mode, type Prefer } from "./chords";

export interface Word { t: string; s: number | null; e: number | null; p: number; u: boolean }
export interface LyricLine { id: string; text: string; start: number | null; end: number | null; uncertain: boolean; words: Word[] }
export interface Chord { id: string; start: number; end: number; bar: number; beat: number; durBeats: number; symbol: string; confidence: number; edited: boolean }
export interface Anchor { pos: number; chordId: string; symbol: string }
export interface BarCell { bar: number; text: string; repeat: boolean }
export type SectionLine =
  | { kind: "lyric"; lineId: string; text: string; chords: Anchor[]; uncertain: boolean }
  | { kind: "bars"; bars: BarCell[] }
  | { kind: "note"; text: string };
export type SectionType = "intro" | "verse" | "prechorus" | "chorus" | "bridge" | "interlude" | "solo" | "break" | "outro" | "section" | "tag" | "coda";
export interface Section { id: string; type: SectionType; label: string; startBar: number; endBar: number; cluster: string; confidence: number; suggested: boolean; repeat: number; lines: SectionLine[] }
export interface Annotation { id: string; sectionId?: string | null; bar?: number | null; text: string; author: string }
export interface Version {
  id: string; name: string; createdAt: string; basedOn: string | null; readOnly?: boolean;
  key: { tonic: string; mode: Mode }; transpose: number; bpm: number; meter: [number, number];
  bars: { index: number; start: number; end: number; beats: number }[];
  chords: Chord[]; lyrics: { language: string | null; source: string; lines: LyricLine[] };
  sections: Section[]; annotations: Annotation[]; midi: { sectionPresets: unknown[] };
  display?: { accidentals: Prefer };
}
export interface Project {
  format: "kbls"; schemaVersion: number; id: string; createdAt: string; modifiedAt: string;
  metadata: { title: string; artist: string; album?: string; genre: string; tags: string[]; favorite: boolean; durationSec: number };
  source: Record<string, unknown> | null; analysis: Record<string, any> | null;
  versions: Version[]; activeVersionId: string;
  sync: { revision: number; origin: string; updatedAt: string };
}

export const LOW_CONFIDENCE = 0.5;

export function newId(prefix: string): string {
  const r = (globalThis.crypto?.randomUUID?.() ?? Math.random().toString(16).slice(2) + Date.now().toString(16));
  return `${prefix}_${r.replace(/-/g, "").slice(0, 10)}`;
}

const nowIso = () => new Date().toISOString().replace(/\.\d+Z$/, "Z");

export function activeVersion(p: Project): Version {
  return p.versions.find((v) => v.id === p.activeVersionId) ?? p.versions[0]!;
}

function clone<T>(x: T): T {
  return structuredClone(x);
}

function bump(p: Project): Project {
  p.modifiedAt = nowIso();
  p.sync = { ...p.sync, revision: (p.sync?.revision ?? 0) + 1, updatedAt: nowIso(), origin: "windows" };
  return p;
}

/** Devuelve (proyecto copiado, versión editable). Si la activa es de solo lectura crea una copia. */
function editable(p0: Project, nameIfNew = "Editada"): [Project, Version] {
  const p = clone(p0);
  let v = activeVersion(p);
  if (v.readOnly) {
    const nv: Version = { ...clone(v), id: newId("v"), name: uniqueName(p, nameIfNew), createdAt: nowIso(), basedOn: v.id, readOnly: false };
    p.versions.push(nv);
    p.activeVersionId = nv.id;
    v = nv;
  }
  return [p, v];
}

function uniqueName(p: Project, base: string): string {
  const names = new Set(p.versions.map((v) => v.name));
  if (!names.has(base)) return base;
  for (let i = 2; ; i++) if (!names.has(`${base} ${i}`)) return `${base} ${i}`;
}

export function isValidSymbol(s: string): boolean {
  if (s === "N.C." || s === "%") return true;
  try { parseChord(s); return true; } catch { return false; }
}

/** Reemplaza un acorde (en la lista y en todas sus apariciones del documento). */
export function setChord(p0: Project, chordId: string, symbol: string): Project {
  const sym = symbol.trim();
  if (!isValidSymbol(sym)) throw new Error(`Acorde inválido: ${symbol}`);
  const [p, v] = editable(p0);
  const c = v.chords.find((x) => x.id === chordId);
  if (!c) throw new Error("Acorde inexistente");
  const old = c.symbol;
  c.symbol = sym; c.edited = true; c.confidence = 1;
  for (const s of v.sections) for (const ln of s.lines) {
    if (ln.kind === "lyric") for (const a of ln.chords) if (a.chordId === chordId) a.symbol = sym;
  }
  rebuildBarCells(v, c.bar, old);
  return bump(p);
}

/** Cambia el acorde mostrado en una celda de compás (reemplaza el/los acordes que empiezan en ese compás). */
export function setBarCell(p0: Project, bar: number, text: string): Project {
  const toks = text.trim().split(/\s+/).filter(Boolean);
  if (!toks.length || !toks.every((t) => t === "." || isValidSymbol(t))) throw new Error(`Compás inválido: ${text}`);
  const [p, v] = editable(p0);
  const bi = v.bars[bar];
  if (!bi) throw new Error("Compás inexistente");
  // quitar acordes que empiezan en el compás y crear los nuevos según la distribución por pulsos
  v.chords = v.chords.filter((c) => c.bar !== bar);
  const beats = toks.length === 1 ? [{ beat: 1, sym: toks[0]! }] : toks.map((t, i) => ({ beat: i + 1, sym: t })).filter((x) => x.sym !== ".");
  const beatLen = (bi.end - bi.start) / bi.beats;
  beats.forEach((b, i) => {
    const nextBeat = beats[i + 1]?.beat ?? bi.beats + 1;
    v.chords.push({ id: newId("c"), start: bi.start + (b.beat - 1) * beatLen, end: bi.start + (nextBeat - 1) * beatLen,
      bar, beat: b.beat, durBeats: nextBeat - b.beat, symbol: b.sym, confidence: 1, edited: true });
  });
  v.chords.sort((a, b) => a.start - b.start);
  for (const s of v.sections) for (const ln of s.lines) if (ln.kind === "bars")
    for (const cell of ln.bars) if (cell.bar === bar) { cell.text = toks.join(" "); cell.repeat = false; }
  refreshRepeats(v);
  return bump(p);
}

function rebuildBarCells(v: Version, bar: number, oldSym: string) {
  for (const s of v.sections) for (const ln of s.lines) if (ln.kind === "bars") for (const cell of ln.bars) {
    if (cell.bar >= bar) {
      const chordsHere = v.chords.filter((c) => c.bar === cell.bar);
      if (chordsHere.length) {
        const n = v.bars[cell.bar]?.beats ?? 4;
        if (chordsHere.length === 1 && chordsHere[0]!.beat <= 1) cell.text = chordsHere[0]!.symbol;
        else {
          const slots = Array(n).fill(".");
          const prev = [...v.chords].reverse().find((c) => c.bar < cell.bar);
          if (prev && chordsHere[0]!.beat > 1) slots[0] = prev.symbol;
          for (const c of chordsHere) slots[Math.min(n - 1, Math.max(0, Math.round(c.beat) - 1))] = c.symbol;
          cell.text = slots.join(" ");
        }
      } else if (cell.text === oldSym) {
        const prev = [...v.chords].reverse().find((c) => c.bar < cell.bar);
        if (prev) cell.text = prev.symbol;
      }
    }
  }
  refreshRepeats(v);
}

function refreshRepeats(v: Version) {
  for (const s of v.sections) for (const ln of s.lines) if (ln.kind === "bars") {
    let prev: string | null = null;
    for (const c of ln.bars) { c.repeat = c.text === prev; prev = c.text; }
  }
}

/** Edita el texto de una línea de letra. Los acordes conservan su posición (recortada al largo nuevo). */
export function setLyricText(p0: Project, lineId: string, text: string): Project {
  if (text.length > 2000) throw new Error("Línea demasiado larga");
  const [p, v] = editable(p0);
  const lyr = v.lyrics.lines.find((l) => l.id === lineId);
  if (lyr) { lyr.text = text; lyr.uncertain = false; }
  for (const s of v.sections) for (const ln of s.lines) if (ln.kind === "lyric" && ln.lineId === lineId) {
    const grew = text.length - ln.text.length;
    ln.text = text; ln.uncertain = false;
    for (const a of ln.chords) if (a.pos > text.length && grew < 0) a.pos = Math.max(0, a.pos + grew);
  }
  return bump(p);
}

/** Mueve el anclaje de un acorde dentro de la línea (a otra sílaba/carácter). */
export function moveAnchor(p0: Project, lineId: string, chordId: string, pos: number): Project {
  const [p, v] = editable(p0);
  for (const s of v.sections) for (const ln of s.lines) if (ln.kind === "lyric" && ln.lineId === lineId) {
    const a = ln.chords.find((x) => x.chordId === chordId);
    if (a) a.pos = Math.max(0, Math.min(pos, ln.text.length + 40));
    ln.chords.sort((x, y) => x.pos - y.pos);
  }
  return bump(p);
}

export function setSection(p0: Project, sectionId: string, patch: Partial<Pick<Section, "type" | "label" | "repeat">>): Project {
  const [p, v] = editable(p0);
  const s = v.sections.find((x) => x.id === sectionId);
  if (!s) throw new Error("Sección inexistente");
  Object.assign(s, patch, { suggested: false });
  if (s.repeat < 1 || s.repeat > 16) s.repeat = 1;
  return bump(p);
}

/** Divide una sección en dos a partir de un compás. */
export function splitSection(p0: Project, sectionId: string, atBar: number): Project {
  const [p, v] = editable(p0);
  const i = v.sections.findIndex((x) => x.id === sectionId);
  const s = v.sections[i];
  if (!s || atBar <= s.startBar || atBar >= s.endBar) throw new Error("Compás fuera de la sección");
  const tStart = v.bars[atBar]!.start;
  const lyricStart = (ln: SectionLine) => ln.kind === "lyric" ? (v.lyrics.lines.find((l) => l.id === ln.lineId)?.start ?? 0) : null;
  const firstLines: SectionLine[] = [];
  const secondLines: SectionLine[] = [];
  for (const ln of s.lines) {
    if (ln.kind === "bars") {
      const a = ln.bars.filter((c) => c.bar < atBar), b = ln.bars.filter((c) => c.bar >= atBar);
      if (a.length) firstLines.push({ kind: "bars", bars: a });
      if (b.length) secondLines.push({ kind: "bars", bars: b });
    } else if (ln.kind === "lyric") (lyricStart(ln)! >= tStart - 0.1 ? secondLines : firstLines).push(ln);
    else firstLines.push(ln);
  }
  const second: Section = { ...clone(s), id: newId("s"), startBar: atBar, lines: secondLines, suggested: false };
  s.endBar = atBar; s.lines = firstLines; s.suggested = false;
  v.sections.splice(i + 1, 0, second);
  return bump(p);
}

/** Une una sección con la siguiente. */
export function mergeWithNext(p0: Project, sectionId: string): Project {
  const [p, v] = editable(p0);
  const i = v.sections.findIndex((x) => x.id === sectionId);
  const a = v.sections[i], b = v.sections[i + 1];
  if (!a || !b) throw new Error("No hay sección siguiente");
  a.endBar = b.endBar; a.lines = [...a.lines, ...b.lines]; a.suggested = false;
  v.sections.splice(i + 1, 1);
  return bump(p);
}

export function moveSection(p0: Project, sectionId: string, dir: -1 | 1): Project {
  const [p, v] = editable(p0);
  const i = v.sections.findIndex((x) => x.id === sectionId);
  const j = i + dir;
  if (i < 0 || j < 0 || j >= v.sections.length) return p0;
  [v.sections[i], v.sections[j]] = [v.sections[j]!, v.sections[i]!];
  return bump(p);
}

export function addNote(p0: Project, sectionId: string, text: string): Project {
  const [p, v] = editable(p0);
  const s = v.sections.find((x) => x.id === sectionId);
  if (!s) throw new Error("Sección inexistente");
  s.lines.push({ kind: "note", text: text.slice(0, 500) });
  return bump(p);
}

export function addAnnotation(p0: Project, sectionId: string | null, text: string): Project {
  const [p, v] = editable(p0);
  v.annotations.push({ id: newId("a"), sectionId, bar: null, text: text.slice(0, 5000), author: "windows" });
  return bump(p);
}

export function setTempoMeterKey(p0: Project, patch: { bpm?: number; meter?: [number, number]; key?: { tonic: string; mode: Mode } }): Project {
  const [p, v] = editable(p0);
  if (patch.bpm !== undefined) { if (!(patch.bpm > 0 && patch.bpm < 400)) throw new Error("BPM inválido"); v.bpm = patch.bpm; }
  if (patch.meter) v.meter = patch.meter;
  if (patch.key) { pcOf(patch.key.tonic); v.key = patch.key; }
  return bump(p);
}

/** Crea una versión transportada (nunca modifica la original ni el audio). */
export function transposeToNewVersion(p0: Project, semitones: number, prefer: Prefer = "auto"): Project {
  const p = clone(p0);
  const src = activeVersion(p);
  const mode = src.key.mode;
  const tonic = transposeKey(src.key.tonic, mode, semitones, prefer);
  const key: [number, Mode] = [pcOf(tonic), mode];
  const tr = (s: string) => (s === "N.C." || s === "%" ? s : transposeChord(s, semitones, prefer, key));
  const v: Version = clone(src);
  v.id = newId("v"); v.createdAt = nowIso(); v.basedOn = src.id; v.readOnly = false;
  v.key = { tonic, mode }; v.transpose = (src.transpose ?? 0) + semitones;
  v.name = uniqueName(p, `${src.name.replace(/ \(.*\)$/, "")} (${tonic}${mode === "minor" ? "m" : ""})`);
  v.display = { accidentals: prefer };
  for (const c of v.chords) c.symbol = tr(c.symbol);
  for (const s of v.sections) for (const ln of s.lines) {
    if (ln.kind === "lyric") for (const a of ln.chords) a.symbol = tr(a.symbol);
    else if (ln.kind === "bars") for (const cell of ln.bars) cell.text = transposeCell(cell.text, semitones, prefer, key);
  }
  p.versions.push(v);
  p.activeVersionId = v.id;
  return bump(p);
}

export function renameVersion(p0: Project, versionId: string, name: string): Project {
  const p = clone(p0);
  const v = p.versions.find((x) => x.id === versionId);
  if (!v || v.readOnly) return p0;
  v.name = name.slice(0, 100) || v.name;
  return bump(p);
}

export function deleteVersion(p0: Project, versionId: string): Project {
  const p = clone(p0);
  const v = p.versions.find((x) => x.id === versionId);
  if (!v || v.readOnly || p.versions.length < 2) return p0;
  p.versions = p.versions.filter((x) => x.id !== versionId);
  if (p.activeVersionId === versionId) p.activeVersionId = p.versions[0]!.id;
  return bump(p);
}

export function setActiveVersion(p0: Project, versionId: string): Project {
  if (!p0.versions.some((v) => v.id === versionId)) return p0;
  return { ...p0, activeVersionId: versionId };
}

/** Pila de deshacer/rehacer basada en instantáneas inmutables. */
export class History<T> {
  private past: T[] = [];
  private future: T[] = [];
  constructor(public present: T, private limit = 200) {}
  push(next: T) { if (next === this.present) return; this.past.push(this.present); if (this.past.length > this.limit) this.past.shift(); this.present = next; this.future = []; }
  undo(): T { const prev = this.past.pop(); if (prev !== undefined) { this.future.push(this.present); this.present = prev; } return this.present; }
  redo(): T { const nxt = this.future.pop(); if (nxt !== undefined) { this.past.push(this.present); this.present = nxt; } return this.present; }
  get canUndo() { return this.past.length > 0; }
  get canRedo() { return this.future.length > 0; }
  reset(p: T) { this.past = []; this.future = []; this.present = p; }
}

/** Segmenta una línea en tramos {chord?, text} para mostrar acordes sobre la letra. */
export function lyricSegments(text: string, anchors: Anchor[]): { chord: Anchor | null; text: string }[] {
  const sorted = [...anchors].sort((a, b) => a.pos - b.pos);
  const segs: { chord: Anchor | null; text: string }[] = [];
  const first = sorted[0]?.pos ?? text.length;
  if (first > 0) segs.push({ chord: null, text: text.slice(0, Math.min(first, text.length)) });
  sorted.forEach((a, i) => {
    const end = sorted[i + 1]?.pos ?? Math.max(text.length, a.pos);
    segs.push({ chord: a, text: a.pos < text.length ? text.slice(a.pos, Math.min(end, text.length)) : "" });
  });
  return segs;
}

/** Compás que suena en el tiempo t (para seguir la reproducción). */
export function barAt(v: Version, t: number): number {
  let lo = 0, hi = v.bars.length - 1, ans = 0;
  while (lo <= hi) { const m = (lo + hi) >> 1; if (v.bars[m]!.start <= t) { ans = m; lo = m + 1; } else hi = m - 1; }
  return ans;
}

export function lowConfidenceCount(v: Version): number {
  return v.chords.filter((c) => c.confidence < LOW_CONFIDENCE && c.symbol !== "N.C.").length
    + v.lyrics.lines.filter((l) => l.uncertain).length;
}
