//! KB LIVE SCORE — aplicación de escritorio (Tauri 2).
//!
//! Capa delgada: toda la lógica de archivos/biblioteca vive en `kbls-core` (probado aparte) y el
//! análisis/exportación en el motor Python (`kbls_engine`), ejecutado como proceso externo.

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};

use kbls_core::engine::{run_analysis, AnalyzeRequest, EngineCommand, EngineEvent};
use kbls_core::library::{Library, Setlist, SongQuery, SongSummary};
use kbls_core::package;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use tauri::ipc::Channel;
use tauri::{AppHandle, Manager, Runtime, State};

type CmdResult<T> = std::result::Result<T, String>;

fn e<E: std::fmt::Display>(err: E) -> String {
    err.to_string()
}

pub struct AppState {
    lib: Mutex<Library>,
    engine: EngineCommand,
    cancel: Arc<AtomicBool>,
    busy: AtomicBool,
    cache: PathBuf,
    whisper_model: Option<PathBuf>,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AnalyzeOptions {
    lyrics: bool,
    language: Option<String>,
    meter: Option<String>,
    embed_audio: bool,
}

#[derive(Debug, Serialize)]
pub struct RescanResult {
    indexed: usize,
    errors: Vec<(String, String)>,
}

/// Carpeta de la biblioteca: `KBLS_LIBRARY` o `Documentos/KB LIVE SCORE`.
fn library_root<R: Runtime>(app: &AppHandle<R>) -> PathBuf {
    if let Ok(p) = std::env::var("KBLS_LIBRARY") {
        return PathBuf::from(p);
    }
    app.path().document_dir().map(|d| d.join("KB LIVE SCORE"))
        .or_else(|_| app.path().app_data_dir().map(|d| d.join("library")))
        .unwrap_or_else(|_| PathBuf::from("KB LIVE SCORE"))
}

/// Modelo faster-whisper local: `KBLS_WHISPER_MODEL` o `<datos de la app>/models/whisper`.
/// Sin modelo, el motor no transcribe y el proyecto lo declara (`analysis.warnings`).
fn find_whisper_model<R: Runtime>(app: &AppHandle<R>) -> Option<PathBuf> {
    let cand = std::env::var("KBLS_WHISPER_MODEL").ok().map(PathBuf::from)
        .or_else(|| app.path().app_data_dir().ok().map(|d| d.join("models").join("whisper")));
    cand.filter(|p| p.join("model.bin").exists())
}

/// Motor: el empaquetado con la app (Python embebible + FFmpeg LGPL en `<recursos>/engine`);
/// si no está (desarrollo), `KBLS_ENGINE` / `KBLS_PYTHON` / python del PATH.
fn find_engine<R: Runtime>(app: &AppHandle<R>) -> EngineCommand {
    if std::env::var("KBLS_PYTHON").is_err() && std::env::var("KBLS_ENGINE").is_err() {
        if let Some(mut c) = app.path().resource_dir().ok().and_then(|d| EngineCommand::bundled_python(&d.join("engine"))) {
            // numba (usado por librosa) escribe caché: a la carpeta de caché del usuario, no a la de instalación
            if let Ok(cache) = app.path().app_cache_dir() {
                c.env.push(("NUMBA_CACHE_DIR".into(), cache.join("numba").to_string_lossy().into()));
            }
            return c;
        }
    }
    EngineCommand::discover(None)
}

fn lock(state: &AppState) -> CmdResult<std::sync::MutexGuard<'_, Library>> {
    state.lib.lock().map_err(|_| "La biblioteca quedó en un estado inválido; reinicie la aplicación".to_string())
}

fn song_path(lib: &Library, id: &str) -> CmdResult<PathBuf> {
    lib.get(id).map_err(e)?.map(|s| PathBuf::from(s.path)).ok_or_else(|| format!("Canción no encontrada: {id}"))
}

#[tauri::command]
fn list_songs(state: State<'_, AppState>, query: SongQuery) -> CmdResult<Vec<SongSummary>> {
    lock(&state)?.query(&query).map_err(e)
}

#[tauri::command]
fn load_project(state: State<'_, AppState>, id: String) -> CmdResult<Value> {
    let path = song_path(&*lock(&state)?, &id)?;
    package::load(&path, None).map_err(e)
}

#[tauri::command]
fn save_project(state: State<'_, AppState>, project: Value) -> CmdResult<SongSummary> {
    let id = project["id"].as_str().ok_or("Proyecto sin id")?.to_string();
    let mut lib = lock(&state)?;
    let path = match lib.get(&id).map_err(e)? {
        Some(s) => PathBuf::from(s.path),
        None => {
            let title = project["metadata"]["title"].as_str().unwrap_or("cancion");
            lib.songs_dir().join(format!("{}-{}.kbls", package::safe_name(title), &id[..id.len().min(8)]))
        }
    };
    // Conserva el audio embebido del archivo anterior (guardado atómico)
    package::save(&project, &path, None, Some(&path)).map_err(e)?;
    lib.index_file(&path).map_err(e)
}

/// No borra definitivamente: mueve el archivo a `<biblioteca>/Papelera`.
#[tauri::command]
fn delete_song(state: State<'_, AppState>, id: String) -> CmdResult<()> {
    let mut lib = lock(&state)?;
    let path = song_path(&lib, &id)?;
    let trash = lib.root.join("Papelera");
    std::fs::create_dir_all(&trash).map_err(e)?;
    if path.exists() {
        let name = path.file_name().map(|n| n.to_owned()).unwrap_or_default();
        let mut dest = trash.join(&name);
        let mut n = 2;
        while dest.exists() {
            dest = trash.join(format!("{n}-{}", name.to_string_lossy()));
            n += 1;
        }
        std::fs::rename(&path, &dest).map_err(e)?;
    }
    lib.remove(&id, false).map_err(e)
}

#[tauri::command]
fn rescan(state: State<'_, AppState>) -> CmdResult<RescanResult> {
    let (indexed, errors) = lock(&state)?.rescan().map_err(e)?;
    Ok(RescanResult { indexed, errors })
}

#[tauri::command]
async fn analyze_files<R: Runtime>(app: AppHandle<R>, files: Vec<String>, options: AnalyzeOptions,
                       on_event: Channel<EngineEvent>) -> CmdResult<Vec<String>> {
    let state = app.state::<AppState>();
    if state.busy.swap(true, Ordering::SeqCst) {
        return Err("Ya hay un análisis en curso".into());
    }
    state.cancel.store(false, Ordering::SeqCst);
    let out_dir = lock(&state)?.songs_dir();
    let req = AnalyzeRequest {
        files,
        out_dir: out_dir.to_string_lossy().into(),
        lyrics: options.lyrics,
        language: options.language,
        whisper_model: state.whisper_model.as_ref().map(|p| p.to_string_lossy().into()),
        meter: options.meter,
        lyrics_file: None,
        embed_audio: options.embed_audio,
    };
    let engine = state.engine.clone();
    let cancel = state.cancel.clone();
    let res = tauri::async_runtime::spawn_blocking(move || {
        run_analysis(&engine, &req, cancel, |ev| { let _ = on_event.send(ev); })
    }).await;
    state.busy.store(false, Ordering::SeqCst);
    let outputs = res.map_err(e)?.map_err(e)?;
    let mut lib = lock(&state)?;
    for o in &outputs {
        lib.index_file(Path::new(o)).map_err(e)?;
    }
    Ok(outputs)
}

#[tauri::command]
fn cancel_analysis(state: State<'_, AppState>) {
    state.cancel.store(true, Ordering::SeqCst);
}

#[tauri::command]
fn list_setlists(state: State<'_, AppState>) -> CmdResult<Vec<Setlist>> {
    lock(&state)?.list_setlists().map_err(e)
}

#[tauri::command]
fn save_setlist(state: State<'_, AppState>, setlist: Setlist) -> CmdResult<Setlist> {
    lock(&state)?.save_setlist(&setlist).map_err(e)
}

#[tauri::command]
fn duplicate_setlist(state: State<'_, AppState>, id: String, name: String) -> CmdResult<Setlist> {
    lock(&state)?.duplicate_setlist(&id, &name).map_err(e)
}

#[tauri::command]
fn delete_setlist(state: State<'_, AppState>, id: String) -> CmdResult<()> {
    lock(&state)?.delete_setlist(&id).map_err(e)
}

fn check_lang(lang: &str) -> CmdResult<()> {
    if lang == "es" || lang == "en" { Ok(()) } else { Err(format!("Idioma no soportado: {lang}")) }
}

#[tauri::command]
async fn export_song<R: Runtime>(app: AppHandle<R>, id: String, format: String, output: String, transpose: i32,
                     lang: String) -> CmdResult<()> {
    if !["pdf", "chordpro", "txt", "json"].contains(&format.as_str()) {
        return Err(format!("Formato no soportado: {format}"));
    }
    check_lang(&lang)?;
    let state = app.state::<AppState>();
    let path = song_path(&*lock(&state)?, &id)?;
    let engine = state.engine.clone();
    tauri::async_runtime::spawn_blocking(move || {
        engine.export(&path.to_string_lossy(), &format, &output, transpose.clamp(-11, 11), &lang)
    }).await.map_err(e)?.map_err(e)
}

#[tauri::command]
async fn export_setlist_pdf<R: Runtime>(app: AppHandle<R>, setlist_id: String, output: String, lang: String) -> CmdResult<()> {
    check_lang(&lang)?;
    let state = app.state::<AppState>();
    let spec = {
        let lib = lock(&state)?;
        let sl = lib.get_setlist(&setlist_id).map_err(e)?.ok_or("Repertorio no encontrado")?;
        if sl.items.is_empty() {
            return Err("El repertorio está vacío".into());
        }
        let mut items = Vec::new();
        for it in &sl.items {
            let p = song_path(&lib, &it.song_id)?;
            items.push(json!({"path": p, "versionId": it.version_id, "block": it.block}));
        }
        json!({"name": sl.name, "items": items})
    };
    let engine = state.engine.clone();
    tauri::async_runtime::spawn_blocking(move || engine.export_setlist(&spec, &output, &lang, "light"))
        .await.map_err(e)?.map_err(e)
}

/// Ruta reproducible del audio: el embebido se extrae a la caché; si no, el archivo original
/// (si sigue existiendo). Solo esa ruta concreta se habilita en el protocolo `asset`.
#[tauri::command]
fn audio_path<R: Runtime>(app: AppHandle<R>, state: State<'_, AppState>, id: String) -> CmdResult<Option<String>> {
    let path = song_path(&*lock(&state)?, &id)?;
    let dir = state.cache.join("audio").join(package::safe_name(&id));
    std::fs::create_dir_all(&dir).map_err(e)?;
    let p = package::load(&path, Some(&dir)).map_err(e)?;
    let candidate = p["source"]["localPath"].as_str().map(PathBuf::from)
        .or_else(|| p["source"]["originalPath"].as_str().map(PathBuf::from))
        .filter(|a| a.is_file());
    let Some(audio) = candidate else { return Ok(None) };
    if !audio.starts_with(&state.cache) {
        app.asset_protocol_scope().allow_file(&audio).map_err(e)?;
    }
    Ok(Some(audio.to_string_lossy().into()))
}

#[tauri::command]
fn library_path(state: State<'_, AppState>) -> CmdResult<String> {
    Ok(lock(&state)?.root.to_string_lossy().into())
}

/// Crea el estado de la aplicación (biblioteca, motor, caché). Separado de `run` para las pruebas.
pub fn init_state<R: Runtime>(app: &AppHandle<R>, root: PathBuf, cache: PathBuf, engine: EngineCommand)
                              -> Result<(), Box<dyn std::error::Error>> {
    let lib = Library::open(&root)?;
    std::fs::create_dir_all(&cache)?;
    app.manage(AppState {
        lib: Mutex::new(lib),
        engine,
        cancel: Arc::new(AtomicBool::new(false)),
        busy: AtomicBool::new(false),
        cache,
        whisper_model: find_whisper_model(app),
    });
    Ok(())
}

/// Registra los comandos. Las pruebas lo usan con el runtime simulado de Tauri.
pub fn with_commands<R: Runtime>(b: tauri::Builder<R>) -> tauri::Builder<R> {
    b.invoke_handler(tauri::generate_handler![
            list_songs, load_project, save_project, delete_song, rescan, analyze_files, cancel_analysis,
            list_setlists, save_setlist, duplicate_setlist, delete_setlist, export_song,
            export_setlist_pdf, audio_path, library_path
        ])
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    with_commands(tauri::Builder::default())
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let handle = app.handle();
            let root = library_root(handle);
            let cache = handle.path().app_cache_dir()?;
            init_state(handle, root, cache, find_engine(handle))
        })
        .run(tauri::generate_context!())
        .expect("error al iniciar KB LIVE SCORE");
}
