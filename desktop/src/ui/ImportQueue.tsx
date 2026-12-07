import { useEffect, useState } from "react";
import { backend, type AnalyzeOptions, type EngineEvent } from "../api";
import { useLang } from "../i18n";

interface Job { file: string; stage: string; progress: number; status: "queued" | "running" | "done" | "error" | "cancelled"; message?: string }

const AUDIO = /\.(mp3|wav|flac|m4a|aac|ogg|aiff?)$/i;

export function ImportQueue({ onImported, onError }: { onImported: () => void; onError: (m: string) => void }) {
  const [t] = useLang();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [busy, setBusy] = useState(false);
  const [opts, setOpts] = useState<AnalyzeOptions>({ lyrics: true, language: null, meter: null, embedAudio: false });
  const [drag, setDrag] = useState(false);

  const run = async (files: string[]) => {
    const audio = files.filter((f) => AUDIO.test(f));
    if (!audio.length || busy) return;
    setJobs(audio.map((f) => ({ file: f, stage: "", progress: 0, status: "queued" })));
    setBusy(true);
    const upd = (file: string, patch: Partial<Job>) => setJobs((js) => js.map((j) => (j.file === file ? { ...j, ...patch } : j)));
    try {
      await backend.analyze(audio, opts, (e: EngineEvent) => {
        if (e.event === "progress") upd(e.file, { stage: e.stage, progress: e.progress, status: "running" });
        else if (e.event === "done") upd(e.file, { progress: 1, status: "done" });
        else if (e.event === "error") upd(e.file, { status: "error", message: e.message });
        else if (e.event === "cancelled") upd(e.file, { status: "cancelled" });
      });
    } catch (e) {
      onError(String((e as Error).message ?? e));
      setJobs((js) => js.map((j) => (j.status === "queued" || j.status === "running" ? { ...j, status: "cancelled" } : j)));
    } finally {
      setBusy(false);
      onImported();
    }
  };

  // Arrastrar y soltar (Tauri entrega rutas reales del sistema de archivos)
  useEffect(() => {
    if (backend.demo) return;
    let un: (() => void) | undefined;
    void import("@tauri-apps/api/webview").then(({ getCurrentWebview }) =>
      getCurrentWebview().onDragDropEvent((ev) => {
        if (ev.payload.type === "over") setDrag(true);
        else if (ev.payload.type === "drop") { setDrag(false); void run(ev.payload.paths); }
        else setDrag(false);
      }).then((f) => { un = f; }));
    return () => un?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opts, busy]);

  const base = (f: string) => f.split(/[\\/]/).pop();
  return <div className={`import ${drag ? "drag" : ""}`}>
    <div className="row wrap">
      <button className="primary" disabled={busy || backend.demo} title={backend.demo ? t.demo : undefined} onClick={async () => {
        try { await run(await backend.pickAudioFiles()); } catch (e) { onError((e as Error).message); }
      }}>＋ {t.import}</button>
      <label><input type="checkbox" checked={opts.lyrics} onChange={(e) => setOpts({ ...opts, lyrics: e.target.checked })} /> {t.withLyrics}</label>
      <select value={opts.language ?? ""} onChange={(e) => setOpts({ ...opts, language: e.target.value || null })} title={t.language}>
        <option value="">{t.language}: {t.auto}</option><option value="es">Español</option><option value="en">English</option>
      </select>
      <select value={opts.meter ?? ""} onChange={(e) => setOpts({ ...opts, meter: e.target.value || null })} title={t.meter}>
        <option value="">{t.meter}: {t.auto}</option>{["4/4", "3/4", "6/8", "2/4"].map((m) => <option key={m}>{m}</option>)}
      </select>
      <label><input type="checkbox" checked={opts.embedAudio} onChange={(e) => setOpts({ ...opts, embedAudio: e.target.checked })} /> {t.embedAudio}</label>
      {busy && <button onClick={() => void backend.cancelAnalysis()}>{t.cancel}</button>}
    </div>
    {jobs.length > 0 && <ul className="jobs">{jobs.map((j) => <li key={j.file} className={j.status}>
      <span className="jf">{base(j.file)}</span>
      <progress value={j.progress} max={1} />
      <span className="js">{j.status === "running" ? (t.stages as Record<string, string>)[j.stage] ?? j.stage
        : j.status === "done" ? t.done : j.status === "error" ? `${t.error}: ${j.message}` : j.status === "cancelled" ? t.cancel : "…"}</span>
    </li>)}</ul>}
  </div>;
}
