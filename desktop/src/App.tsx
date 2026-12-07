import { useCallback, useEffect, useRef, useState } from "react";
import { backend, type SongSummary } from "./api";
import { activeVersion, barAt, History, type Project } from "./core/doc";
import { setLang, useLang } from "./i18n";
import { Chart } from "./ui/Chart";
import { ImportQueue } from "./ui/ImportQueue";
import { Player } from "./ui/Player";
import { Properties } from "./ui/Properties";
import { Setlists } from "./ui/Setlists";

type SaveState = "saved" | "saving" | "unsaved";
const BACKUP = (id: string) => `kbls.unsaved.${id}`;

export function App() {
  const [t, lang] = useLang();
  const [tab, setTab] = useState<"library" | "setlists">("library");
  const [songs, setSongs] = useState<SongSummary[]>([]);
  const [query, setQuery] = useState("");
  const [favOnly, setFavOnly] = useState(false);
  const [project, setProject] = useState<Project | null>(null);
  const hist = useRef<History<Project> | null>(null);
  const [, force] = useState(0);
  const [saveState, setSaveState] = useState<SaveState>("saved");
  const [recover, setRecover] = useState<Project | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [time, setTime] = useState<number | null>(null);
  const [seek, setSeek] = useState<{ t: number; n: number } | null>(null);
  const [scale, setScale] = useState(1);
  const saveTimer = useRef<number | undefined>(undefined);

  const err = useCallback((m: string) => { setToast(m); window.setTimeout(() => setToast(null), 5000); }, []);
  const refresh = useCallback(async () => {
    try { setSongs(await backend.listSongs({ text: query || undefined, favorite: favOnly || undefined })); } catch (e) { err(String(e)); }
  }, [query, favOnly, err]);
  useEffect(() => { void refresh(); }, [refresh]);
  // Al iniciar: sincroniza el índice con la carpeta de la biblioteca e informa archivos ilegibles.
  useEffect(() => {
    if (backend.demo) return;
    backend.rescan().then((r) => {
      if (r.errors.length) err(`${t.unreadable}: ${r.errors.map(([f, m]) => `${f.split(/[\\/]/).pop()} (${m})`).join("; ")}`);
      void refresh();
    }).catch((e) => err(String(e)));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const open = async (id: string) => {
    try {
      const p = await backend.loadProject(id);
      hist.current = new History(p);
      setProject(p); setSaveState("saved"); setTime(null);
      const bk = localStorage.getItem(BACKUP(id));
      const parsed = bk ? (JSON.parse(bk) as Project) : null;
      setRecover(parsed && parsed.sync.revision > p.sync.revision ? parsed : null);
      setAudioUrl(await backend.audioUrl(p).catch(() => null));
    } catch (e) { err(String((e as Error).message ?? e)); }
  };

  // Guardado automático (debounce) + copia de recuperación local inmediata
  const persist = useCallback((p: Project) => {
    localStorage.setItem(BACKUP(p.id), JSON.stringify(p));
    setSaveState("unsaved");
    window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(async () => {
      setSaveState("saving");
      try { await backend.saveProject(p); localStorage.removeItem(BACKUP(p.id)); setSaveState("saved"); void refresh(); }
      catch (e) { setSaveState("unsaved"); err(String((e as Error).message ?? e)); }
    }, 1200);
  }, [err, refresh]);

  const change = (p: Project) => { hist.current?.push(p); setProject(p); persist(p); };
  const undo = () => { if (hist.current?.canUndo) { const p = hist.current.undo(); setProject(p); persist(p); force((x) => x + 1); } };
  const redo = () => { if (hist.current?.canRedo) { const p = hist.current.redo(); setProject(p); persist(p); force((x) => x + 1); } };

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); }
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  });

  const v = project ? activeVersion(project) : null;
  const currentBar = v && time !== null ? barAt(v, time) : null;

  return <div className="app">
    <header className="top">
      <div className="brand"><span className="logo">KB</span> LIVE SCORE <small>CASTRO LABS</small></div>
      {project && <div className="row">
        <button disabled={!hist.current?.canUndo} onClick={undo} title="Ctrl+Z">↶ {t.undo}</button>
        <button disabled={!hist.current?.canRedo} onClick={redo} title="Ctrl+Y">↷ {t.redo}</button>
        <span className={`save ${saveState}`}>{saveState === "saved" ? t.saved : saveState === "saving" ? t.saving : t.unsaved}</span>
        <button onClick={() => setScale((s) => Math.max(0.7, s - 0.1))}>A−</button>
        <button onClick={() => setScale((s) => Math.min(2, s + 0.1))}>A+</button>
      </div>}
      <select value={lang} onChange={(e) => setLang(e.target.value as "es" | "en")}><option value="es">ES</option><option value="en">EN</option></select>
    </header>
    {backend.demo && <div className="demo-banner">{t.demo}</div>}
    <nav className="side">
      <div className="tabs">
        <button className={tab === "library" ? "on" : ""} onClick={() => setTab("library")}>{t.library}</button>
        <button className={tab === "setlists" ? "on" : ""} onClick={() => setTab("setlists")}>{t.setlists}</button>
      </div>
      <input className="search" placeholder={t.search} value={query} onChange={(e) => setQuery(e.target.value)} />
      <label className="small"><input type="checkbox" checked={favOnly} onChange={(e) => setFavOnly(e.target.checked)} /> ★ {t.favorites}</label>
      <ul className="songs">{songs.length === 0 && <li className="muted">{t.empty}</li>}
        {songs.map((s) => <li key={s.id} className={project?.id === s.id ? "active" : ""} onClick={() => void open(s.id)}>
          <div className="st">{s.favorite ? "★ " : ""}{s.title}</div>
          <div className="sm">{s.artist} <span className="badge">{s.key}</span> <span className="badge">{Math.round(s.bpm)}</span>{s.versions > 1 && <span className="badge">v{s.versions}</span>}</div>
        </li>)}
      </ul>
    </nav>
    <main className="center">
      <ImportQueue onImported={() => void backend.rescan().then(refresh)} onError={err} />
      {tab === "setlists" ? <Setlists songs={songs} onOpenSong={(id) => { setTab("library"); void open(id); }} onError={err} />
        : project && v ? <>
          {recover && <div className="recover">⚠ Hay cambios no guardados de una sesión anterior.
            <button onClick={() => { change(recover); setRecover(null); }}>Recuperar</button>
            <button onClick={() => { localStorage.removeItem(BACKUP(project.id)); setRecover(null); }}>Descartar</button></div>}
          <div className="song-head">
            <h1>{project.metadata.title}</h1>
            <div className="meta">{project.metadata.artist && <>{project.metadata.artist} · </>}<b>{v.key.tonic}{v.key.mode === "minor" ? "m" : ""}</b> · {Math.round(v.bpm)} BPM · {v.meter.join("/")} · <span className="muted">{v.name}</span></div>
          </div>
          <Chart project={project} version={v} currentBar={currentBar} fontScale={scale} onChange={change} onError={err}
            onSeekBar={(bar) => setSeek({ t: v.bars[bar]?.start ?? 0, n: Date.now() })} />
        </> : <div className="placeholder">{t.noSong}</div>}
    </main>
    {project && v && tab === "library" && <Properties project={project} version={v} onChange={change} onError={err}
      onExport={async (f) => { try { await backend.exportSong(project.id, f, 0, lang); } catch (e) { err((e as Error).message); } }} />}
    {project && v && tab === "library" && <footer className="bottom"><Player url={audioUrl} version={v} seekTo={seek} onTime={setTime} /></footer>}
    {toast && <div className="toast" onClick={() => setToast(null)}>{toast}</div>}
  </div>;
}
