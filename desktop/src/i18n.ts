import { useSyncExternalStore } from "react";

const es = {
  library: "Biblioteca", setlists: "Repertorios", search: "Buscar título, artista, etiqueta…", import: "Importar audio",
  favorites: "Favoritos", all: "Todas", key: "Tonalidad", tempo: "Tempo", meter: "Compás", transpose: "Transportar",
  versions: "Versiones", activeVersion: "Versión activa", unreadable: "Archivos que no se pudieron leer", lyricsModelMissing: "Letra no transcripta: no hay modelo de reconocimiento instalado.", original: "Original", undo: "Deshacer", redo: "Rehacer", saved: "Guardado", saving: "Guardando…",
  unsaved: "Sin guardar", lowConfidence: "Resultados a revisar", suggested: "sugerida", confirm: "Confirmar",
  sectionTypes: { intro: "Introducción", verse: "Estrofa", prechorus: "Preestribillo", chorus: "Estribillo", bridge: "Puente",
    interlude: "Interludio", solo: "Solo", break: "Corte", outro: "Final", section: "Sección", tag: "Tag", coda: "Coda" },
  bars: "compases", noSong: "Elegí una canción de la biblioteca o importá un audio.", empty: "La biblioteca está vacía.",
  analyzing: "Analizando", cancel: "Cancelar", done: "Listo", error: "Error", queue: "Cola de análisis",
  stages: { decode: "Decodificando", rhythm: "Pulso y compás", harmony: "Acordes", key: "Tonalidad", lyrics: "Letra", structure: "Estructura", layout: "Documento" },
  withLyrics: "Transcribir letra", language: "Idioma", auto: "Automático", embedAudio: "Incluir audio en el proyecto",
  export: "Exportar", newSetlist: "Nuevo repertorio", duplicate: "Duplicar", delete: "Eliminar", add: "Agregar",
  totalDuration: "Duración total", current: "Actual", next: "Siguiente", block: "Tanda", exportPdf: "PDF del repertorio",
  demo: "Modo demostración (navegador): el análisis de audio y la exportación requieren la aplicación de escritorio.",
  split: "Dividir en compás", merge: "Unir con la siguiente", note: "Nota", annotation: "Anotación", repeat: "Repetir",
  editChord: "Editar acorde", editBar: "Editar compás (un acorde o uno por pulso: Am7 . G/B .)", invalid: "Inválido",
  play: "Reproducir", pause: "Pausa", loop: "Bucle", speed: "Velocidad", noAudio: "Audio original no disponible",
  confidence: "confianza", rename: "Renombrar", up: "Subir", down: "Bajar", rescan: "Reindexar",
  semitones: "semitonos", accidentals: "Alteraciones", sharps: "Sostenidos", flats: "Bemoles",
} as const;

type Dict = { [K in keyof typeof es]: (typeof es)[K] extends string ? string : { [k: string]: string } };

const en: Dict = {
  library: "Library", setlists: "Setlists", search: "Search title, artist, tag…", import: "Import audio",
  favorites: "Favorites", all: "All", key: "Key", tempo: "Tempo", meter: "Time", transpose: "Transpose",
  versions: "Versions", activeVersion: "Active version", unreadable: "Files that could not be read", lyricsModelMissing: "Lyrics not transcribed: no speech-recognition model installed.", original: "Original", undo: "Undo", redo: "Redo", saved: "Saved", saving: "Saving…",
  unsaved: "Unsaved", lowConfidence: "Results to review", suggested: "suggested", confirm: "Confirm",
  sectionTypes: { intro: "Intro", verse: "Verse", prechorus: "Pre-chorus", chorus: "Chorus", bridge: "Bridge",
    interlude: "Interlude", solo: "Solo", break: "Break", outro: "Outro", section: "Section", tag: "Tag", coda: "Coda" },
  bars: "bars", noSong: "Pick a song from the library or import audio.", empty: "The library is empty.",
  analyzing: "Analyzing", cancel: "Cancel", done: "Done", error: "Error", queue: "Analysis queue",
  stages: { decode: "Decoding", rhythm: "Beat & meter", harmony: "Chords", key: "Key", lyrics: "Lyrics", structure: "Structure", layout: "Document" },
  withLyrics: "Transcribe lyrics", language: "Language", auto: "Automatic", embedAudio: "Embed audio in project",
  export: "Export", newSetlist: "New setlist", duplicate: "Duplicate", delete: "Delete", add: "Add",
  totalDuration: "Total duration", current: "Current", next: "Next", block: "Set", exportPdf: "Setlist PDF",
  demo: "Demo mode (browser): audio analysis and export require the desktop app.",
  split: "Split at bar", merge: "Merge with next", note: "Note", annotation: "Annotation", repeat: "Repeat",
  editChord: "Edit chord", editBar: "Edit bar (one chord or one per beat: Am7 . G/B .)", invalid: "Invalid",
  play: "Play", pause: "Pause", loop: "Loop", speed: "Speed", noAudio: "Original audio not available",
  confidence: "confidence", rename: "Rename", up: "Up", down: "Down", rescan: "Reindex",
  semitones: "semitones", accidentals: "Accidentals", sharps: "Sharps", flats: "Flats",
};

export type Lang = "es" | "en";
let lang: Lang = (localStorage.getItem("kbls.lang") as Lang) || (navigator.language.startsWith("es") ? "es" : "en");
const subs = new Set<() => void>();
export function setLang(l: Lang) { lang = l; localStorage.setItem("kbls.lang", l); subs.forEach((f) => f()); }
export function useLang(): [Dict, Lang] {
  const l = useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f); }, () => lang);
  return [l === "es" ? (es as unknown as Dict) : en, l];
}
