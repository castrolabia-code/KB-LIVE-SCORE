import { useState } from "react";
import {
  addNote, isValidSymbol, lyricSegments, LOW_CONFIDENCE, mergeWithNext, moveSection, setBarCell, setChord,
  setLyricText, setSection, splitSection, type Project, type Section, type SectionType, type Version,
} from "../core/doc";
import { useLang } from "../i18n";

const TYPES: SectionType[] = ["intro", "verse", "prechorus", "chorus", "bridge", "interlude", "solo", "break", "outro", "tag", "coda", "section"];

interface Props {
  project: Project; version: Version; currentBar: number | null; fontScale: number;
  onChange: (p: Project) => void; onError: (m: string) => void; onSeekBar: (bar: number) => void;
}

function InlineEdit({ value, onSave, onCancel, validate, wide }: { value: string; onSave: (v: string) => void; onCancel: () => void; validate?: (v: string) => boolean; wide?: boolean }) {
  const [v, setV] = useState(value);
  const ok = !validate || validate(v);
  return <input className={`inline-edit ${ok ? "" : "bad"} ${wide ? "wide" : ""}`} autoFocus value={v} size={Math.max(4, v.length + 1)}
    onChange={(e) => setV(e.target.value)} onBlur={onCancel}
    onKeyDown={(e) => { if (e.key === "Enter" && ok) onSave(v); if (e.key === "Escape") onCancel(); e.stopPropagation(); }} />;
}

export function Chart({ project, version, currentBar, fontScale, onChange, onError, onSeekBar }: Props) {
  const [t] = useLang();
  const [editing, setEditing] = useState<string | null>(null);
  const conf = new Map(version.chords.map((c) => [c.id, c.confidence]));
  const titles = sectionTitles(version.sections, t.sectionTypes as Record<string, string>);
  const apply = (f: () => Project) => { try { onChange(f()); setEditing(null); } catch (e) { onError(String((e as Error).message)); } };

  return <div className="chart" style={{ fontSize: `${fontScale}rem` }}>
    {version.sections.map((s, si) => {
      const nb = s.endBar - s.startBar;
      const onlyBars = s.lines.every((l) => l.kind === "bars");
      const playing = currentBar !== null && currentBar >= s.startBar && currentBar < s.endBar;
      return <section key={s.id} className={`sec ${playing ? "playing" : ""}`}>
        <header className="sec-head">
          <select className="sec-type" value={s.type} onChange={(e) => apply(() => setSection(project, s.id, { type: e.target.value as SectionType }))}>
            {TYPES.map((ty) => <option key={ty} value={ty}>{(t.sectionTypes as Record<string, string>)[ty]}</option>)}
          </select>
          <span className="sec-title">{titles[si]}{onlyBars ? ` — ${nb} ${t.bars.toUpperCase()}` : ""}{s.repeat > 1 ? ` ×${s.repeat}` : ""}</span>
          {s.suggested && <button className="chip warn" title={`${t.confidence} ${Math.round(s.confidence * 100)}%`}
            onClick={() => apply(() => setSection(project, s.id, { type: s.type }))}>{t.suggested} · {t.confirm}</button>}
          <span className="sec-tools">
            <button title={t.repeat} onClick={() => apply(() => setSection(project, s.id, { repeat: s.repeat >= 4 ? 1 : s.repeat + 1 }))}>×{s.repeat}</button>
            <button title={t.up} onClick={() => apply(() => moveSection(project, s.id, -1))}>↑</button>
            <button title={t.down} onClick={() => apply(() => moveSection(project, s.id, 1))}>↓</button>
            {nb > 1 && <button title={t.split} onClick={() => {
              const at = Number(prompt(`${t.split} (${s.startBar + 2}–${s.endBar})`, String(s.startBar + Math.floor(nb / 2) + 1)));
              if (at) apply(() => splitSection(project, s.id, at - 1));
            }}>✂</button>}
            {si < version.sections.length - 1 && <button title={t.merge} onClick={() => apply(() => mergeWithNext(project, s.id))}>⊕</button>}
            <button title={t.note} onClick={() => { const n = prompt(t.note); if (n) apply(() => addNote(project, s.id, n)); }}>✎</button>
            <button title={t.play} onClick={() => onSeekBar(s.startBar)}>▶</button>
          </span>
        </header>
        {s.lines.map((ln, li) => {
          if (ln.kind === "bars") return <div key={li} className="bar-row">{ln.bars.map((c) => {
            const id = `bar:${c.bar}`;
            const chordHere = version.chords.find((x) => x.bar === c.bar);
            const low = chordHere ? chordHere.confidence < LOW_CONFIDENCE : false;
            return <div key={c.bar} className={`bar-cell ${currentBar === c.bar ? "now" : ""} ${low ? "low" : ""}`}
              onClick={() => setEditing(id)} title={`${t.editBar}`}>
              <span className="bar-no">{c.bar + 1}</span>
              {editing === id ? <InlineEdit value={c.text} wide validate={(v) => v.trim().split(/\s+/).every((x) => x === "." || isValidSymbol(x))}
                onSave={(v) => apply(() => setBarCell(project, c.bar, v))} onCancel={() => setEditing(null)} />
                : <span className="bar-text">{c.repeat ? "%" : c.text.split(" ").map((x, i) => x === "." ? <i key={i} className="dot">·</i> : <b key={i}>{x}</b>)}</span>}
            </div>;
          })}</div>;
          if (ln.kind === "note") return <div key={li} className="note">✎ {ln.text}</div>;
          const id = `line:${ln.lineId}`;
          return <div key={li} className={`lyric ${ln.uncertain ? "uncertain" : ""}`} title={ln.uncertain ? t.lowConfidence : undefined}>
            {editing === id ? <InlineEdit value={ln.text} wide onSave={(v) => apply(() => setLyricText(project, ln.lineId, v))} onCancel={() => setEditing(null)} />
              : lyricSegments(ln.text, ln.chords).map((seg, k) => {
                const cid = seg.chord ? `chord:${seg.chord.chordId}` : "";
                const low = seg.chord ? (conf.get(seg.chord.chordId) ?? 1) < LOW_CONFIDENCE : false;
                return <span key={k} className="seg">
                  <span className={`ch ${low ? "low" : ""}`} onClick={() => seg.chord && setEditing(cid)}>
                    {seg.chord ? (editing === cid ? <InlineEdit value={seg.chord.symbol} validate={isValidSymbol}
                      onSave={(v) => apply(() => setChord(project, seg.chord!.chordId, v))} onCancel={() => setEditing(null)} />
                      : seg.chord.symbol) : " "}
                  </span>
                  <span className="ly" onDoubleClick={() => setEditing(id)}>{seg.text || " "}</span>
                </span>;
              })}
          </div>;
        })}
        {version.annotations.filter((a) => a.sectionId === s.id).map((a) => <div key={a.id} className="annotation">✎ {a.text}</div>)}
      </section>;
    })}
  </div>;
}

export function sectionTitles(sections: Section[], names: Record<string, string>): string[] {
  const total: Record<string, number> = {};
  sections.forEach((s) => { total[s.type] = (total[s.type] ?? 0) + 1; });
  const count: Record<string, number> = {};
  return sections.map((s) => {
    count[s.type] = (count[s.type] ?? 0) + 1;
    if (s.label) return s.label;
    const base = (names[s.type] ?? s.type).toUpperCase();
    return total[s.type]! > 1 && ["verse", "chorus", "interlude", "solo"].includes(s.type) ? `${base} ${count[s.type]}` : base;
  });
}
