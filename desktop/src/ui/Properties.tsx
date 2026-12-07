import { useState } from "react";
import { addAnnotation, deleteVersion, lowConfidenceCount, renameVersion, setActiveVersion, setTempoMeterKey,
  transposeToNewVersion, type Project, type Version } from "../core/doc";
import type { Prefer } from "../core/chords";
import { useLang } from "../i18n";
import { backend } from "../api";

const TONICS = ["C", "C#", "Db", "D", "Eb", "E", "F", "F#", "Gb", "G", "Ab", "A", "Bb", "B"];

export function Properties({ project, version, onChange, onError, onExport }: {
  project: Project; version: Version; onChange: (p: Project) => void; onError: (m: string) => void;
  onExport: (format: "pdf" | "chordpro" | "txt" | "json") => void;
}) {
  const [t, lang] = useLang();
  const [semis, setSemis] = useState(0);
  const [prefer, setPrefer] = useState<Prefer>("auto");
  const apply = (f: () => Project) => { try { onChange(f()); } catch (e) { onError((e as Error).message); } };
  const a = project.analysis;
  const pct = (x?: number) => (x === undefined ? "—" : `${Math.round(x * 100)}%`);
  const low = lowConfidenceCount(version);
  const mode = version.key.mode === "minor" ? (lang === "es" ? "menor" : "minor") : (lang === "es" ? "mayor" : "major");

  return <aside className="props">
    <h3>{project.metadata.title}</h3>
    <div className="muted">{project.metadata.artist}</div>
    <dl className="kv">
      <dt>{t.key}</dt>
      <dd>
        <select value={version.key.tonic} onChange={(e) => apply(() => setTempoMeterKey(project, { key: { tonic: e.target.value, mode: version.key.mode } }))}>
          {TONICS.map((x) => <option key={x}>{x}</option>)}
        </select>
        <select value={version.key.mode} onChange={(e) => apply(() => setTempoMeterKey(project, { key: { tonic: version.key.tonic, mode: e.target.value as "major" | "minor" } }))}>
          <option value="major">{lang === "es" ? "mayor" : "major"}</option><option value="minor">{lang === "es" ? "menor" : "minor"}</option>
        </select>
        {a && <span className="conf" title={t.confidence}>{pct(a.key?.confidence)}</span>}
      </dd>
      <dt>{t.tempo}</dt>
      <dd><input type="number" min={20} max={300} step={0.5} defaultValue={version.bpm} key={version.id + version.bpm}
        onBlur={(e) => { const b = Number(e.target.value); if (b !== version.bpm) apply(() => setTempoMeterKey(project, { bpm: b })); }} /> BPM
        {a && <span className="conf">{pct(a.tempo?.confidence)}</span>}</dd>
      <dt>{t.meter}</dt>
      <dd><select value={version.meter.join("/")} onChange={(e) => apply(() => setTempoMeterKey(project, { meter: e.target.value.split("/").map(Number) as [number, number] }))}>
        {["4/4", "3/4", "2/4", "6/8", "12/8", "5/4", "7/8"].map((m) => <option key={m}>{m}</option>)}
      </select>{a && <span className="conf">{pct(a.meter?.confidence)}</span>}</dd>
    </dl>
    {a && a.tempo?.changes?.length > 1 && <div className="muted small">Δ tempo: {a.tempo.changes.map((c: { time: number; bpm: number }) => `${Math.floor(c.time / 60)}:${String(Math.floor(c.time % 60)).padStart(2, "0")} → ${c.bpm}`).join(" · ")}</div>}
    {a && a.key?.modulations?.length > 1 && <div className="muted small">Mod.: {a.key.modulations.map((m: { tonic: string; mode: string }) => m.tonic + (m.mode === "minor" ? "m" : "")).join(" → ")}</div>}
    <div className="muted small">{version.key.tonic} {mode}</div>

    {a?.warnings?.includes("lyrics_model_missing") && <div className="review">ⓘ {t.lyricsModelMissing}</div>}
    {low > 0 && <div className="review">⚠ {t.lowConfidence}: <b>{low}</b></div>}

    <h4>{t.transpose}</h4>
    <div className="row">
      <button onClick={() => setSemis((s) => Math.max(-11, s - 1))}>−</button>
      <span className="semis">{semis > 0 ? `+${semis}` : semis}</span>
      <button onClick={() => setSemis((s) => Math.min(11, s + 1))}>+</button>
      <select value={prefer} onChange={(e) => setPrefer(e.target.value as Prefer)} title={t.accidentals}>
        <option value="auto">{t.auto}</option><option value="sharp">♯ {t.sharps}</option><option value="flat">♭ {t.flats}</option>
      </select>
      <button className="primary" disabled={semis === 0 && prefer === "auto"} onClick={() => { apply(() => transposeToNewVersion(project, semis, prefer)); setSemis(0); }}>OK</button>
    </div>

    <h4>{t.versions}</h4>
    <ul className="versions">{project.versions.map((v) => <li key={v.id} className={v.id === project.activeVersionId ? "active" : ""}>
      <button className="link" onClick={() => onChange(setActiveVersion(project, v.id))}>{v.name}{v.readOnly ? " 🔒" : ""}</button>
      {!v.readOnly && <>
        <button className="mini" title={t.rename} onClick={() => { const n = prompt(t.rename, v.name); if (n) apply(() => renameVersion(project, v.id, n)); }}>✎</button>
        <button className="mini" title={t.delete} onClick={() => confirm(`${t.delete} "${v.name}"?`) && apply(() => deleteVersion(project, v.id))}>✕</button>
      </>}
    </li>)}</ul>

    <h4>{t.annotation}</h4>
    <button onClick={() => { const txt = prompt(t.annotation); if (txt) apply(() => addAnnotation(project, null, txt)); }}>+ {t.annotation}</button>
    <ul className="annots">{version.annotations.filter((x) => !x.sectionId).map((x) => <li key={x.id}>{x.text}</li>)}</ul>

    <h4>{t.export}</h4>
    <div className="row wrap">{(["pdf", "chordpro", "txt", "json"] as const).map((f) => <button key={f} disabled={backend.demo} title={backend.demo ? t.demo : undefined} onClick={() => onExport(f)}>{f.toUpperCase()}</button>)}</div>
  </aside>;
}
