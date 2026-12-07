import { describe, expect, it } from "vitest";
import demo from "../fixtures/demo-project.json";
import {
  activeVersion, addAnnotation, barAt, History, lyricSegments, mergeWithNext, moveSection, setBarCell, setChord,
  setLyricText, setSection, splitSection, transposeToNewVersion, type Project,
} from "./doc";

const base = demo as unknown as Project;

describe("edición", () => {
  it("la primera edición crea una versión editable y la Original queda intacta", () => {
    const v0 = activeVersion(base);
    const c = v0.chords.find((x) => x.symbol === "E7")!;
    const p = setChord(base, c.id, "E7b9");
    expect(p.versions).toHaveLength(2);
    expect(activeVersion(p).name).toBe("Editada");
    expect(p.versions[0]!.chords.find((x) => x.id === c.id)!.symbol).toBe("E7");
    const anchors = activeVersion(p).sections.flatMap((s) => s.lines).flatMap((l) => l.kind === "lyric" ? l.chords : []);
    expect(anchors.filter((a) => a.chordId === c.id).every((a) => a.symbol === "E7b9")).toBe(true);
    // segunda edición: misma versión
    const p2 = setChord(p, c.id, "E7");
    expect(p2.versions).toHaveLength(2);
    expect(p2.sync.revision).toBeGreaterThan(base.sync.revision);
  });

  it("rechaza acordes inválidos", () => {
    expect(() => setChord(base, activeVersion(base).chords[0]!.id, "H7")).toThrow();
  });

  it("celdas de compás con varios acordes por pulso", () => {
    const p = setBarCell(base, 1, "Am7 . G/B .");
    const v = activeVersion(p);
    const cs = v.chords.filter((c) => c.bar === 1);
    expect(cs.map((c) => [c.symbol, c.beat, c.durBeats])).toEqual([["Am7", 1, 2], ["G/B", 3, 2]]);
    const cell = v.sections[0]!.lines.flatMap((l) => l.kind === "bars" ? l.bars : []).find((c) => c.bar === 1)!;
    expect(cell.text).toBe("Am7 . G/B .");
    expect(() => setBarCell(base, 1, "Xyz")).toThrow();
  });

  it("editar letra conserva acordes y limpia la marca de duda", () => {
    const v = activeVersion(base);
    const ln = v.lyrics.lines.find((l) => l.uncertain)!;
    const p = setLyricText(base, ln.id, "buscando algo que no se ve");
    const sl = activeVersion(p).sections.flatMap((s) => s.lines).find((l) => l.kind === "lyric" && l.lineId === ln.id)!;
    expect(sl.kind === "lyric" && sl.text).toBe("buscando algo que no se ve");
    expect(sl.kind === "lyric" && sl.uncertain).toBe(false);
  });

  it("secciones: tipo confirmado, dividir, unir, reordenar, repetir", () => {
    const s0 = activeVersion(base).sections[1]!;
    let p = setSection(base, s0.id, { type: "verse", label: "Estrofa A", repeat: 2 });
    expect(activeVersion(p).sections[1]!.suggested).toBe(false);
    p = splitSection(p, s0.id, s0.startBar + 4);
    const n = activeVersion(p).sections.length;
    expect(n).toBe(activeVersion(base).sections.length + 1);
    p = mergeWithNext(p, s0.id);
    expect(activeVersion(p).sections.length).toBe(n - 1);
    p = moveSection(p, s0.id, 1);
    expect(activeVersion(p).sections[2]!.id).toBe(s0.id);
  });

  it("transporte crea versión nueva con enarmonía de la tonalidad", () => {
    const p = transposeToNewVersion(base, 3);
    const v = activeVersion(p);
    expect(v.key.tonic).toBe("Eb");
    expect(v.name).toBe("Original (Eb)");
    expect(new Set(v.chords.map((c) => c.symbol))).toContain("Cm");
    const cells = v.sections[0]!.lines.flatMap((l) => l.kind === "bars" ? l.bars : []);
    expect(cells[0]!.text).toBe("Cm7");
    expect(activeVersion(base).key.tonic).toBe("C");
    const back = transposeToNewVersion(p, -3);
    expect(activeVersion(back).chords.map((c) => c.symbol)).toEqual(activeVersion(base).chords.map((c) => c.symbol));
  });

  it("anotaciones", () => {
    const p = addAnnotation(base, activeVersion(base).sections[0]!.id, "Rhodes");
    expect(activeVersion(p).annotations[0]!.text).toBe("Rhodes");
  });
});

describe("utilidades", () => {
  it("deshacer / rehacer", () => {
    const h = new History(base);
    const c = activeVersion(base).chords[0]!;
    h.push(setChord(base, c.id, "A7"));
    h.push(setChord(h.present, c.id, "A9"));
    expect(activeVersion(h.undo()).chords[0]!.symbol).toBe("A7");
    expect(h.undo()).toBe(base);
    expect(h.canUndo).toBe(false);
    expect(activeVersion(h.redo()).chords[0]!.symbol).toBe("A7");
  });

  it("segmentos de acordes sobre la letra", () => {
    const segs = lyricSegments("Cuando la noche", [{ pos: 0, chordId: "a", symbol: "Am" }, { pos: 10, chordId: "b", symbol: "F" },
      { pos: 20, chordId: "c", symbol: "G" }]);
    expect(segs.map((s) => [s.chord?.symbol ?? null, s.text])).toEqual([["Am", "Cuando la "], ["F", "noche"], ["G", ""]]);
  });

  it("compás en reproducción", () => {
    const v = activeVersion(base);
    expect(barAt(v, v.bars[5]!.start + 0.1)).toBe(5);
    expect(barAt(v, 0)).toBe(0);
  });
});
