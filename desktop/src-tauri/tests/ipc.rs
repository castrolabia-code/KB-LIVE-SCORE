//! Pruebas de los comandos por IPC con el runtime simulado de Tauri: verifican nombres de
//! comandos y argumentos tal como los envía `src/api.ts`, y el efecto en disco.
//! (No reemplaza la validación de la app real en Windows.)

use kb_live_score_lib::{init_state, with_commands};
use kbls_core::engine::EngineCommand;
use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use tauri::test::{get_ipc_response, mock_builder, MockRuntime, INVOKE_KEY};
use tauri::webview::InvokeRequest;
use tauri::WebviewWindow;

fn fixture() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../core-rs/tests/fixtures/demo.kbls")
}

struct Ctx {
    _app: tauri::App<MockRuntime>,
    win: WebviewWindow<MockRuntime>,
    dir: tempfile::TempDir,
}

fn setup(engine: EngineCommand) -> Ctx {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().join("lib");
    std::fs::create_dir_all(root.join("songs")).unwrap();
    std::fs::copy(fixture(), root.join("songs").join("demo.kbls")).unwrap();
    let app = with_commands(mock_builder()).build(tauri::generate_context!()).unwrap();
    init_state(app.handle(), root, dir.path().join("cache"), engine).unwrap();
    let win = tauri::WebviewWindowBuilder::new(&app, "main", Default::default()).build().unwrap();
    Ctx { _app: app, win, dir }
}

fn call(c: &Ctx, cmd: &str, args: Value) -> Result<Value, Value> {
    get_ipc_response(&c.win, InvokeRequest {
        cmd: cmd.into(),
        callback: tauri::ipc::CallbackFn(0),
        error: tauri::ipc::CallbackFn(1),
        // origen propio de la app (devUrl en compilación de depuración); un origen remoto sería rechazado
        url: "http://localhost:5173".parse().unwrap(),
        body: tauri::ipc::InvokeBody::Json(args),
        headers: Default::default(),
        invoke_key: INVOKE_KEY.to_string(),
    }).map(|b| b.deserialize::<Value>().unwrap())
}

fn default_engine() -> EngineCommand {
    match std::env::var("KBLS_TEST_PYTHON") {
        Ok(py) => EngineCommand { program: py.into(), prefix_args: vec!["-m".into(), "kbls_engine.cli".into()], env: vec![] },
        Err(_) => EngineCommand { program: "motor-inexistente".into(), prefix_args: vec![], env: vec![] },
    }
}

#[test]
fn library_project_and_setlist_commands() {
    let c = setup(default_engine());
    let r = call(&c, "rescan", json!({})).unwrap();
    assert_eq!(r["indexed"], 1, "{r}");
    let songs = call(&c, "list_songs", json!({"query": {}})).unwrap();
    let id = songs[0]["id"].as_str().unwrap().to_string();
    assert_eq!(songs[0]["key"], "C");
    // búsqueda sin tildes, como en la UI
    assert_eq!(call(&c, "list_songs", json!({"query": {"text": "noche"}})).unwrap().as_array().unwrap().len(), 1);
    assert_eq!(call(&c, "list_songs", json!({"query": {"text": "zzz"}})).unwrap().as_array().unwrap().len(), 0);

    // cargar, editar y guardar: el cambio persiste en el .kbls y en el índice
    let mut p = call(&c, "load_project", json!({"id": id})).unwrap();
    p["metadata"]["title"] = json!("Título editado");
    p["metadata"]["favorite"] = json!(true);
    let s = call(&c, "save_project", json!({"project": p})).unwrap();
    assert_eq!(s["title"], "Título editado");
    assert_eq!(call(&c, "list_songs", json!({"query": {"favorite": true}})).unwrap()[0]["id"], id.as_str());
    let reloaded = kbls_core::package::load(Path::new(s["path"].as_str().unwrap()), None).unwrap();
    assert_eq!(reloaded["metadata"]["title"], "Título editado");

    // un proyecto inválido se rechaza y no toca el archivo
    let mut bad = reloaded.clone();
    bad["activeVersionId"] = json!("no-existe");
    assert!(call(&c, "save_project", json!({"project": bad})).is_err());
    assert_eq!(kbls_core::package::load(Path::new(s["path"].as_str().unwrap()), None).unwrap()["metadata"]["title"],
               "Título editado");

    // repertorios
    let sl = call(&c, "save_setlist", json!({"setlist": {"id": "", "name": "Show", "modifiedAt": "",
        "items": [{"songId": id, "versionId": null, "block": "Tanda 1", "note": null}]}})).unwrap();
    let sid = sl["id"].as_str().unwrap().to_string();
    let dup = call(&c, "duplicate_setlist", json!({"id": sid, "name": "Show (2)"})).unwrap();
    assert_eq!(call(&c, "list_setlists", json!({})).unwrap().as_array().unwrap().len(), 2);
    call(&c, "delete_setlist", json!({"id": dup["id"]})).unwrap();
    assert_eq!(call(&c, "list_setlists", json!({})).unwrap().as_array().unwrap().len(), 1);

    // sin audio embebido ni original disponible: no hay audio (no se inventa una ruta)
    assert_eq!(call(&c, "audio_path", json!({"id": id})).unwrap(), Value::Null);
    assert!(call(&c, "library_path", json!({})).unwrap().as_str().unwrap().ends_with("lib"));

    // borrar mueve a la papelera, no destruye
    call(&c, "delete_song", json!({"id": id})).unwrap();
    assert!(call(&c, "list_songs", json!({"query": {}})).unwrap().as_array().unwrap().is_empty());
    assert!(c.dir.path().join("lib/Papelera").read_dir().unwrap().count() == 1);
}

#[test]
fn export_errors_are_reported() {
    let c = setup(EngineCommand { program: "motor-inexistente".into(), prefix_args: vec![], env: vec![] });
    call(&c, "rescan", json!({})).unwrap();
    let id = call(&c, "list_songs", json!({"query": {}})).unwrap()[0]["id"].as_str().unwrap().to_string();
    let out = c.dir.path().join("x.txt");
    let e = call(&c, "export_song", json!({"id": id, "format": "txt", "output": out, "transpose": 0, "lang": "es"}));
    assert!(e.unwrap_err().as_str().unwrap().contains("motor"));
    let e = call(&c, "export_song", json!({"id": id, "format": "exe", "output": out, "transpose": 0, "lang": "es"}));
    assert!(e.unwrap_err().as_str().unwrap().contains("Formato"));
    let sl = call(&c, "save_setlist", json!({"setlist": {"id": "", "name": "Vacío", "modifiedAt": "", "items": []}})).unwrap();
    let e = call(&c, "export_setlist_pdf", json!({"setlistId": sl["id"], "output": out, "lang": "es"}));
    assert!(e.unwrap_err().as_str().unwrap().contains("vacío"));
}

/// Con el motor real (KBLS_TEST_PYTHON): exportación de canción y repertorio por IPC.
#[test]
fn real_engine_exports_via_ipc() {
    if std::env::var("KBLS_TEST_PYTHON").is_err() {
        eprintln!("KBLS_TEST_PYTHON no definido: se omite");
        return;
    }
    let c = setup(default_engine());
    call(&c, "rescan", json!({})).unwrap();
    let id = call(&c, "list_songs", json!({"query": {}})).unwrap()[0]["id"].as_str().unwrap().to_string();
    let txt = c.dir.path().join("s.cho");
    call(&c, "export_song", json!({"id": id, "format": "chordpro", "output": txt, "transpose": -3, "lang": "en"})).unwrap();
    assert!(std::fs::read_to_string(&txt).unwrap().contains("{title"));
    let sl = call(&c, "save_setlist", json!({"setlist": {"id": "", "name": "Show", "modifiedAt": "",
        "items": [{"songId": id, "versionId": null, "block": "Tanda 1", "note": null}]}})).unwrap();
    let pdf = c.dir.path().join("set.pdf");
    call(&c, "export_setlist_pdf", json!({"setlistId": sl["id"], "output": pdf, "lang": "es"})).unwrap();
    assert!(std::fs::read(&pdf).unwrap().starts_with(b"%PDF"));
}

/// analyze_files por IPC (con canal de progreso) usando un motor simulado que respeta el
/// protocolo JSONL y escribe un .kbls real: el resultado queda indexado en la biblioteca.
#[test]
fn analyze_files_streams_and_indexes() {
    let d = tempfile::tempdir().unwrap();
    let script = d.path().join("fake_engine.py");
    std::fs::write(&script, format!(r#"import json, shutil, sys
a = sys.argv[1:]
out = a[a.index("-o") + 1]
assert "--jsonl" in a
f = a[1]
print(json.dumps({{"event": "progress", "file": f, "stage": "rhythm", "progress": 0.3}}), flush=True)
dst = out + "/analizada.kbls"
shutil.copy(r"{}", dst)
print(json.dumps({{"event": "done", "file": f, "output": dst}}), flush=True)
"#, fixture().display())).unwrap();
    let py = if cfg!(windows) { "python" } else { "python3" };
    let c = setup(EngineCommand { program: py.into(), prefix_args: vec![script.to_string_lossy().into()], env: vec![] });
    let outs = call(&c, "analyze_files", json!({"files": ["cancion.mp3"],
        "options": {"lyrics": false, "language": null, "meter": null, "embedAudio": false},
        "onEvent": "__CHANNEL__:7"})).unwrap();
    assert!(outs[0].as_str().unwrap().ends_with("analizada.kbls"), "{outs}");
    let songs = call(&c, "list_songs", json!({"query": {}})).unwrap();
    assert_eq!(songs.as_array().unwrap().len(), 1, "indexada sin necesidad de reescanear");
    // un segundo análisis puede comenzar (la marca de ocupado se liberó)
    call(&c, "cancel_analysis", json!({})).unwrap();
}
