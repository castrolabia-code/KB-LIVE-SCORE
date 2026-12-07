import { useEffect, useRef, useState } from "react";
import type { Section, Version } from "../core/doc";
import { useLang } from "../i18n";

/** Reproductor sincronizado: navegación por secciones, bucle y velocidad sin cambiar el tono. */
export function Player({ url, version, seekTo, onTime }: { url: string | null; version: Version; seekTo: { t: number; n: number } | null; onTime: (t: number) => void }) {
  const [t] = useLang();
  const a = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [dur, setDur] = useState(0);
  const [rate, setRate] = useState(1);
  const [loop, setLoop] = useState<Section | null>(null);

  useEffect(() => { if (seekTo && a.current) { a.current.currentTime = seekTo.t; void a.current.play(); } }, [seekTo]);
  useEffect(() => { if (a.current) { a.current.playbackRate = rate; a.current.preservesPitch = true; } }, [rate]);

  if (!url) return <div className="player disabled">{t.noAudio}</div>;
  const total = dur || version.bars.at(-1)?.end || 1;
  const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  return <div className="player">
    <audio ref={a} src={url} preload="metadata"
      onLoadedMetadata={(e) => setDur(e.currentTarget.duration)}
      onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)}
      onTimeUpdate={(e) => {
        let ct = e.currentTarget.currentTime;
        if (loop) {
          const ls = version.bars[loop.startBar]!.start, le = version.bars[loop.endBar - 1]!.end;
          if (ct >= le || ct < ls - 0.5) { e.currentTarget.currentTime = ls; ct = ls; }
        }
        setTime(ct); onTime(ct);
      }} />
    <button className="play" onClick={() => (playing ? a.current?.pause() : a.current?.play())}>{playing ? "❚❚" : "▶"}</button>
    <span className="time">{fmt(time)} / {fmt(total)}</span>
    <div className="timeline" onClick={(e) => {
      const r = e.currentTarget.getBoundingClientRect();
      if (a.current) a.current.currentTime = ((e.clientX - r.left) / r.width) * total;
    }}>
      {version.sections.map((s) => {
        const st = version.bars[s.startBar]?.start ?? 0, en = version.bars[s.endBar - 1]?.end ?? st;
        return <div key={s.id} className={`tl-sec t-${s.type} ${loop?.id === s.id ? "looped" : ""}`}
          style={{ left: `${(st / total) * 100}%`, width: `${((en - st) / total) * 100}%` }}
          title={(t.sectionTypes as Record<string, string>)[s.type]}
          onDoubleClick={(e) => { e.stopPropagation(); setLoop(loop?.id === s.id ? null : s); }} />;
      })}
      <div className="tl-head" style={{ left: `${(time / total) * 100}%` }} />
    </div>
    <button className={loop ? "on" : ""} title={`${t.loop} (doble clic en una sección)`} onClick={() => setLoop(null)}>⟲{loop ? " ✕" : ""}</button>
    <label className="speed">{t.speed}
      <select value={rate} onChange={(e) => setRate(Number(e.target.value))}>
        {[0.5, 0.6, 0.7, 0.75, 0.8, 0.9, 1].map((r) => <option key={r} value={r}>{Math.round(r * 100)}%</option>)}
      </select></label>
  </div>;
}
