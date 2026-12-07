import { describe, expect, it } from "vitest";
import fixtures from "../../../spec/fixtures/transpose_cases.json";
import { parseChord, pcOf, semitonesBetween, transposeCell, transposeChord, transposeKey, type Mode,
  type Prefer } from "./chords";

describe("transporte (fixture compartido con Python/Kotlin)", () => {
  for (const c of fixtures.cases) {
    it(`${c.in} ${c.semitones >= 0 ? "+" : ""}${c.semitones}`, () => {
      const key = c.key ? ([pcOf(c.key[0]!), c.key[1] as Mode] as [number, Mode]) : null;
      expect(transposeChord(c.in, c.semitones, c.prefer as Prefer, key)).toBe(c.out);
    });
  }
  for (const k of fixtures.keys) {
    it(`tonalidad ${k.tonic} ${k.mode} ${k.semitones}`, () => {
      expect(transposeKey(k.tonic, k.mode as Mode, k.semitones, k.prefer as Prefer)).toBe(k.out);
    });
  }
});

describe("parseo", () => {
  it("bajo alternativo vs 6/9", () => {
    expect(parseChord("C6/9").bass).toBeNull();
    expect(parseChord("Bbm7b5/Ab").bass).toBe(8);
  });
  it("celdas de compás", () => {
    expect(transposeCell("Am7 . G/B .", 2, "auto", [11, "minor"])).toBe("Bm7 . A/C# .");
  });
  it("distancia", () => {
    expect(semitonesBetween("A", "Eb")).toBe(6);
  });
});
