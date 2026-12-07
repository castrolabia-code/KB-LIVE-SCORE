/**
 * Cifrado americano: parseo y transporte. Port fiel de engine/kbls_engine/theory/chords.py.
 * Debe pasar spec/fixtures/transpose_cases.json (misma referencia que Python y Kotlin).
 */
export const SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"] as const;
export const FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"] as const;
const LETTER_PC: Record<string, number> = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
const FLAT_MAJOR = new Set([5, 10, 3, 8, 1]);
const FLAT_MINOR = new Set([2, 7, 0, 5, 10, 3]);
const ROOT_RE = /^([A-Ga-g])([#b♯♭]{0,2})/;
const BASS_RE = /\/([A-Ga-g][#b♯♭]{0,2})$/;

export type Mode = "major" | "minor";
export type Prefer = "auto" | "sharp" | "flat";

export class ChordParseError extends Error {}

export interface ParsedChord {
  root: number;
  rootName: string;
  suffix: string; // escritura original del usuario (se conserva al transportar)
  bass: number | null;
  bassName: string | null;
}

const mod12 = (n: number) => ((n % 12) + 12) % 12;
const normAcc = (s: string) => s.replace(/♯/g, "#").replace(/♭/g, "b");

export function pcOf(name: string): number {
  const m = ROOT_RE.exec(name);
  if (!m || m[0].length !== name.length) throw new ChordParseError(`Nota inválida: ${name}`);
  let pc = LETTER_PC[m[1]!.toUpperCase()]!;
  for (const a of m[2]!) pc += a === "#" || a === "♯" ? 1 : -1;
  return mod12(pc);
}

export function parseChord(symbol: string): ParsedChord {
  const text = symbol.trim();
  if (!text) throw new ChordParseError("Acorde vacío");
  if (["N", "N.C.", "NC", "X"].includes(text)) throw new ChordParseError("N.C. no es transportable");
  const m = ROOT_RE.exec(text);
  if (!m) throw new ChordParseError(`Acorde inválido: ${symbol}`);
  const rootName = m[1]!.toUpperCase() + normAcc(m[2]!);
  let rest = text.slice(m[0].length);
  let bass: number | null = null;
  let bassName: string | null = null;
  const b = BASS_RE.exec(rest);
  if (b) {
    bassName = b[1]![0]!.toUpperCase() + normAcc(b[1]!.slice(1));
    bass = pcOf(bassName);
    rest = rest.slice(0, b.index);
  }
  return { root: pcOf(rootName), rootName, suffix: rest, bass, bassName };
}

export function keyPrefersFlats(tonicPc: number, mode: Mode): boolean {
  return (mode === "minor" ? FLAT_MINOR : FLAT_MAJOR).has(tonicPc);
}

export function spell(pc: number, prefer: "sharp" | "flat"): string {
  return (prefer === "flat" ? FLAT_NAMES : SHARP_NAMES)[mod12(pc)]!;
}

export function transposeChord(symbol: string, semitones: number, prefer: Prefer = "auto",
                               key: [number, Mode] | null = null): string {
  const c = parseChord(symbol);
  let pref: "sharp" | "flat";
  if (prefer !== "auto") pref = prefer;
  else if (key) pref = keyPrefersFlats(key[0], key[1]) ? "flat" : "sharp";
  else pref = c.rootName.slice(1, 2) === "b" ? "flat" : "sharp";
  let out = spell(c.root + semitones, pref) + c.suffix;
  if (c.bass !== null) out += "/" + spell(c.bass + semitones, pref);
  return out;
}

export function transposeKey(tonic: string, mode: Mode, semitones: number, prefer: Prefer = "auto"): string {
  const pc = mod12(pcOf(tonic) + semitones);
  if (prefer !== "auto") return spell(pc, prefer);
  if (pc === 6 && mode === "major") return "F#";
  return spell(pc, keyPrefersFlats(pc, mode) ? "flat" : "sharp");
}

export function semitonesBetween(from: string, to: string): number {
  const d = mod12(pcOf(to) - pcOf(from));
  return d > 6 ? d - 12 : d;
}

/** Transporta el texto de una celda de compás: "Am7 . G/B ." */
export function transposeCell(text: string, semitones: number, prefer: Prefer, key: [number, Mode] | null): string {
  return text.split(" ").map((t) => (t === "." || t === "%" || t === "N.C." || t === "" ? t
    : transposeChord(t, semitones, prefer, key))).join(" ");
}
