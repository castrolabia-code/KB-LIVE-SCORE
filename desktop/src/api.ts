/**
 * Acceso al backend. En la app de escritorio usa comandos Tauri (Rust).
 * Abierto en un navegador (desarrollo/capturas) funciona en "modo demostración":
 * biblioteca en memoria con un proyecto real generado por el motor; el análisis
 * de audio y la exportación NO están disponibles y lo informan.
 */
import type { Project } from "./core/doc";
import demoProject from "./fixtures/demo-project.json";

export interface SongSummary {
  id: string; path: string; title: string; artist: string; genre: string; key: string; bpm: number;
  durationSec: number; tags: string[]; favorite: boolean; versions: number; modifiedAt: string;
  analysis: string; syncRevision: number;
}
export interface SongQuery { text?: string; key?: string; genre?: string; tag?: string; favorite?: boolean; bpmMin?: number; bpmMax?: number }
export interface SetlistItem { songId: string; versionId: string | null; block: string | null; note: string | null }
export interface Setlist { id: string; name: string; items: SetlistItem[]; modifiedAt: string }
export type EngineEvent =
  | { event: "progress"; file: string; stage: string; progress: number }
  | { event: "done"; file: string; output: string }
  | { event: "error"; file: string; message: string }
  | { event: "cancelled"; file: string };
export interface AnalyzeOptions { lyrics: boolean; language: string | null; meter: string | null; embedAudio: boolean }
export interface PdfRequest { songIds: string[]; output: string; setlistName: string | null; lang: string; theme: string; pageSize: string; columns: number; transposes: Record<string, number>; blocks: [string, number][] }

export interface Backend {
  readonly demo: boolean;
  listSongs(q: SongQuery): Promise<SongSummary[]>;
  loadProject(id: string): Promise<Project>;
  saveProject(p: Project): Promise<SongSummary>;
  deleteSong(id: string): Promise<void>;
  rescan(): Promise<{ indexed: number; errors: [string, string][] }>;
  pickAudioFiles(): Promise<string[]>;
  analyze(files: string[], opts: AnalyzeOptions, onEvent: (e: EngineEvent) => void): Promise<string[]>;
  cancelAnalysis(): Promise<void>;
  listSetlists(): Promise<Setlist[]>;
  saveSetlist(s: Setlist): Promise<Setlist>;
  duplicateSetlist(id: string, name: string): Promise<Setlist>;
  deleteSetlist(id: string): Promise<void>;
  exportSong(id: string, format: "pdf" | "chordpro" | "txt" | "json", transpose: number, lang: string): Promise<string | null>;
  exportSetlistPdf(setlistId: string, lang: string): Promise<string | null>;
  audioUrl(p: Project): Promise<string | null>;
  libraryPath(): Promise<string>;
}

const isTauri = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

class TauriBackend implements Backend {
  readonly demo = false;
  private async inv<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
    const { invoke } = await import("@tauri-apps/api/core");
    return invoke<T>(cmd, args);
  }
  listSongs(q: SongQuery) { return this.inv<SongSummary[]>("list_songs", { query: q }); }
  loadProject(id: string) { return this.inv<Project>("load_project", { id }); }
  saveProject(p: Project) { return this.inv<SongSummary>("save_project", { project: p }); }
  deleteSong(id: string) { return this.inv<void>("delete_song", { id }); }
  rescan() { return this.inv<{ indexed: number; errors: [string, string][] }>("rescan"); }
  async pickAudioFiles() {
    const { open } = await import("@tauri-apps/plugin-dialog");
    const r = await open({ multiple: true, filters: [{ name: "Audio", extensions: ["mp3", "wav", "flac", "m4a", "aac", "ogg", "aiff", "aif"] }] });
    return r === null ? [] : Array.isArray(r) ? r : [r];
  }
  async analyze(files: string[], opts: AnalyzeOptions, onEvent: (e: EngineEvent) => void) {
    const { Channel } = await import("@tauri-apps/api/core");
    const ch = new Channel<EngineEvent>();
    ch.onmessage = onEvent;
    return this.inv<string[]>("analyze_files", { files, options: opts, onEvent: ch });
  }
  cancelAnalysis() { return this.inv<void>("cancel_analysis"); }
  listSetlists() { return this.inv<Setlist[]>("list_setlists"); }
  saveSetlist(s: Setlist) { return this.inv<Setlist>("save_setlist", { setlist: s }); }
  duplicateSetlist(id: string, name: string) { return this.inv<Setlist>("duplicate_setlist", { id, name }); }
  deleteSetlist(id: string) { return this.inv<void>("delete_setlist", { id }); }
  async exportSong(id: string, format: string, transpose: number, lang: string) {
    const { save } = await import("@tauri-apps/plugin-dialog");
    const ext = format === "chordpro" ? "cho" : format;
    const out = await save({ filters: [{ name: format.toUpperCase(), extensions: [ext] }] });
    if (!out) return null;
    await this.inv("export_song", { id, format, output: out, transpose, lang });
    return out;
  }
  async exportSetlistPdf(setlistId: string, lang: string) {
    const { save } = await import("@tauri-apps/plugin-dialog");
    const out = await save({ filters: [{ name: "PDF", extensions: ["pdf"] }] });
    if (!out) return null;
    await this.inv("export_setlist_pdf", { setlistId, output: out, lang });
    return out;
  }
  async audioUrl(p: Project) {
    const path = await this.inv<string | null>("audio_path", { id: p.id });
    if (!path) return null;
    const { convertFileSrc } = await import("@tauri-apps/api/core");
    return convertFileSrc(path);
  }
  libraryPath() { return this.inv<string>("library_path"); }
}

const NOT_DESKTOP = "Disponible solo en la aplicación de escritorio";

class DemoBackend implements Backend {
  readonly demo = true;
  private projects = new Map<string, Project>();
  private setlists = new Map<string, Setlist>();
  constructor() {
    const p = structuredClone(demoProject) as unknown as Project;
    this.projects.set(p.id, p);
  }
  private summary(p: Project): SongSummary {
    const v = p.versions.find((x) => x.id === p.activeVersionId)!;
    return { id: p.id, path: `(memoria)/${p.id}.kbls`, title: p.metadata.title, artist: p.metadata.artist,
      genre: p.metadata.genre, key: v.key.tonic + (v.key.mode === "minor" ? "m" : ""), bpm: v.bpm,
      durationSec: p.metadata.durationSec, tags: p.metadata.tags, favorite: p.metadata.favorite,
      versions: p.versions.length, modifiedAt: p.modifiedAt, analysis: p.analysis ? "done" : "none",
      syncRevision: p.sync.revision };
  }
  async listSongs(q: SongQuery) {
    const norm = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
    return [...this.projects.values()].map((p) => this.summary(p)).filter((s) =>
      (!q.text || norm(`${s.title} ${s.artist} ${s.tags.join(" ")}`).includes(norm(q.text)))
      && (!q.key || s.key === q.key) && (q.favorite === undefined || s.favorite === q.favorite));
  }
  async loadProject(id: string) { return structuredClone(this.projects.get(id)!); }
  async saveProject(p: Project) { this.projects.set(p.id, structuredClone(p)); return this.summary(p); }
  async deleteSong(id: string) { this.projects.delete(id); }
  async rescan() { return { indexed: 0, errors: [] as [string, string][] }; }
  async pickAudioFiles(): Promise<string[]> { throw new Error(NOT_DESKTOP); }
  async analyze(): Promise<string[]> { throw new Error(NOT_DESKTOP); }
  async cancelAnalysis() {}
  async listSetlists() { return [...this.setlists.values()]; }
  async saveSetlist(s: Setlist) {
    const id = s.id || `set_${Date.now()}`;
    const v = { ...structuredClone(s), id, modifiedAt: String(Date.now()) };
    this.setlists.set(id, v);
    return v;
  }
  async duplicateSetlist(id: string, name: string) { return this.saveSetlist({ ...this.setlists.get(id)!, id: "", name }); }
  async deleteSetlist(id: string) { this.setlists.delete(id); }
  async exportSong(): Promise<string | null> { throw new Error(NOT_DESKTOP); }
  async exportSetlistPdf(): Promise<string | null> { throw new Error(NOT_DESKTOP); }
  async audioUrl() { return null; }
  async libraryPath() { return "(modo demostración)"; }
}

export const backend: Backend = isTauri ? new TauriBackend() : new DemoBackend();
