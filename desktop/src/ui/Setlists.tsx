import { useEffect, useMemo, useState } from "react";
import { backend, type Setlist, type SongSummary } from "../api";
import { useLang } from "../i18n";

const fmt = (s: number) => `${Math.floor(s / 3600) ? Math.floor(s / 3600) + ":" : ""}${String(Math.floor((s % 3600) / 60)).padStart(Math.floor(s / 3600) ? 2 : 1, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export function Setlists({ songs, onOpenSong, onError }: { songs: SongSummary[]; onOpenSong: (id: string) => void; onError: (m: string) => void }) {
  const [t, lang] = useLang();
  const [lists, setLists] = useState<Setlist[]>([]);
  const [sel, setSel] = useState<Setlist | null>(null);
  const [filter, setFilter] = useState("");
  const [dragIdx, setDragIdx] = useState<number | null>(null);
  const [cur, setCur] = useState(0);
  const byId = useMemo(() => new Map(songs.map((s) => [s.id, s])), [songs]);
  // Versiones por canción (solo se cargan las que tienen más de una)
  const [vers, setVers] = useState<Record<string, { id: string; name: string }[]>>({});
  useEffect(() => {
    if (!sel) return;
    const need = [...new Set(sel.items.map((it) => it.songId))].filter((id) => (byId.get(id)?.versions ?? 0) > 1 && !vers[id]);
    for (const id of need) {
      backend.loadProject(id).then((p) => setVers((v) => ({ ...v, [id]: p.versions.map((x) => ({ id: x.id, name: x.name })) })))
        .catch((e) => onError((e as Error).message));
    }
  }, [sel, byId]); // eslint-disable-line react-hooks/exhaustive-deps

  const reload = async (keep?: string) => {
    const ls = await backend.listSetlists();
    setLists(ls);
    setSel(ls.find((x) => x.id === (keep ?? sel?.id)) ?? null);
  };
  useEffect(() => { void reload(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async (s: Setlist) => {
    try { const r = await backend.saveSetlist(s); setSel(r); setLists((ls) => [...ls.filter((x) => x.id !== r.id), r].sort((a, b) => a.name.localeCompare(b.name))); }
    catch (e) { onError((e as Error).message); }
  };
  const move = (from: number, to: number) => {
    if (!sel || from === to) return;
    const items = [...sel.items];
    const [it] = items.splice(from, 1);
    items.splice(to, 0, it!);
    void save({ ...sel, items });
  };
  const total = sel ? sel.items.reduce((acc, it) => acc + (byId.get(it.songId)?.durationSec ?? 0), 0) : 0;
  const norm = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const candidates = filter ? songs.filter((s) => norm(`${s.title} ${s.artist}`).includes(norm(filter))).slice(0, 8) : [];

  return <div className="setlists">
    <div className="sl-list">
      <button className="primary" onClick={() => { const n = prompt(t.newSetlist); if (n) void save({ id: "", name: n, items: [], modifiedAt: "" }); }}>＋ {t.newSetlist}</button>
      <ul>{lists.map((l) => <li key={l.id} className={sel?.id === l.id ? "active" : ""}><button className="link" onClick={() => { setSel(l); setCur(0); }}>{l.name} <span className="muted">({l.items.length})</span></button></li>)}</ul>
    </div>
    {sel && <div className="sl-edit">
      <div className="row wrap">
        <h3 onDoubleClick={() => { const n = prompt(t.rename, sel.name); if (n) void save({ ...sel, name: n }); }}>{sel.name}</h3>
        <span className="muted">{sel.items.length} · {t.totalDuration}: {fmt(total)}</span>
        <button onClick={async () => { const n = prompt(t.duplicate, `${sel.name} (2)`); if (n) { const r = await backend.duplicateSetlist(sel.id, n); await reload(r.id); } }}>{t.duplicate}</button>
        <button disabled={backend.demo} title={backend.demo ? t.demo : undefined} onClick={async () => { try { await backend.exportSetlistPdf(sel.id, lang); } catch (e) { onError((e as Error).message); } }}>{t.exportPdf}</button>
        <button onClick={async () => { if (confirm(`${t.delete} "${sel.name}"?`)) { await backend.deleteSetlist(sel.id); setSel(null); await reload(); } }}>{t.delete}</button>
      </div>
      {sel.items.length > 0 && <div className="now-next">
        <span>{t.current}: <b>{byId.get(sel.items[cur]?.songId ?? "")?.title ?? "—"}</b></span>
        <span>{t.next}: <b>{byId.get(sel.items[cur + 1]?.songId ?? "")?.title ?? "—"}</b></span>
        <button onClick={() => setCur((c) => Math.max(0, c - 1))}>◀</button><button onClick={() => setCur((c) => Math.min(sel.items.length - 1, c + 1))}>▶</button>
      </div>}
      <ol className="sl-items">{sel.items.map((it, i) => {
        const s = byId.get(it.songId);
        return <li key={i} draggable onDragStart={() => setDragIdx(i)} onDragOver={(e) => e.preventDefault()}
          onDrop={() => { if (dragIdx !== null) move(dragIdx, i); setDragIdx(null); }} className={i === cur ? "cur" : ""}>
          {it.block && <div className="block-name">{t.block}: {it.block}</div>}
          <span className="grip">⋮⋮</span>
          <span className="num">{i + 1}.</span>
          <button className="link" onClick={() => onOpenSong(it.songId)}>{s?.title ?? "(?)"}</button>
          <span className="muted">{s?.key} · {s ? Math.round(s.bpm) : "—"} BPM · {s ? fmt(s.durationSec) : ""}</span>
          {vers[it.songId] && <select value={it.versionId ?? ""} title={t.versions}
            onChange={(e) => { const items = [...sel.items]; items[i] = { ...it, versionId: e.target.value || null }; void save({ ...sel, items }); }}>
            <option value="">{t.activeVersion}</option>
            {vers[it.songId]!.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
          </select>}
          <span className="sl-tools">
            <button onClick={() => { const b = prompt(t.block, it.block ?? ""); const items = [...sel.items]; items[i] = { ...it, block: b || null }; void save({ ...sel, items }); }}>{t.block}</button>
            <button onClick={() => move(i, Math.max(0, i - 1))}>↑</button>
            <button onClick={() => move(i, Math.min(sel.items.length - 1, i + 1))}>↓</button>
            <button onClick={() => void save({ ...sel, items: sel.items.filter((_, k) => k !== i) })}>✕</button>
          </span>
        </li>;
      })}</ol>
      <input className="search" placeholder={`${t.add}: ${t.search}`} value={filter} onChange={(e) => setFilter(e.target.value)} />
      <ul className="cands">{candidates.map((s) => <li key={s.id}><button className="link" onClick={() => { void save({ ...sel, items: [...sel.items, { songId: s.id, versionId: null, block: null, note: null }] }); setFilter(""); }}>＋ {s.title} <span className="muted">{s.artist}</span></button></li>)}</ul>
    </div>}
  </div>;
}
