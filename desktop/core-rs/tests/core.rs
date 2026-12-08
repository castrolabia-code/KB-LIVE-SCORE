use kbls_core::library::{Library, Setlist, SetlistItem, SongQuery};
use kbls_core::package;
use serde_json::{json, Value};
use std::io::Write;

fn project(id: &str, title: &str, artist: &str, key: &str, bpm: f64) -> Value {
    json!({
        "format": "kbls", "schemaVersion": 1, "id": id, "createdAt": "", "modifiedAt": "",
        "metadata": {"title": title, "artist": artist, "genre": "Pop", "tags": ["show"], "favorite": false, "durationSec": 180.0},
        "source": null, "analysis": {"engine": "kbls-engine"},
        "versions": [{"id": "v1", "name": "Original", "key": {"tonic": key, "mode": "major"}, "bpm": bpm, "meter": [4, 4],
            "bars": [{"index": 0, "start": 0.0, "end": 2.4, "beats": 4}],
            "chords": [{"id": "c1", "bar": 0, "beat": 1.0, "symbol": "C", "start": 0.0, "end": 2.4}],
            "sections": [{"id": "s1", "type": "verse", "startBar": 0, "endBar": 1, "lines": []}],
            "lyrics": {"lines": []}, "annotations": []}],
        "activeVersionId": "v1", "sync": {"revision": 3}
    })
}

#[test]
fn package_roundtrip_and_audio_preserved() {
    let d = tempfile::tempdir().unwrap();
    let audio = d.path().join("song.wav");
    std::fs::write(&audio, b"RIFFfake").unwrap();
    let p = d.path().join("a.kbls");
    package::save(&project("x", "Hola", "", "C", 100.0), &p, Some(&audio), None).unwrap();
    // re-guardar conservando el audio embebido
    let mut pr = package::load(&p, None).unwrap();
    pr["metadata"]["title"] = json!("Hola 2");
    package::save(&pr, &p, None, Some(&p.clone())).unwrap();
    let out = d.path().join("ext");
    std::fs::create_dir(&out).unwrap();
    let back = package::load(&p, Some(&out)).unwrap();
    assert_eq!(back["metadata"]["title"], "Hola 2");
    assert_eq!(std::fs::read(out.join("song.wav")).unwrap(), b"RIFFfake");
}

#[test]
fn python_engine_package_is_readable() {
    // Paquete escrito con el mismo formato que el motor Python (manifest + hash)
    let d = tempfile::tempdir().unwrap();
    let body = serde_json::to_vec(&project("py", "Desde Python", "", "A", 90.0)).unwrap();
    let p = d.path().join("py.kbls");
    let mut z = zip::ZipWriter::new(std::fs::File::create(&p).unwrap());
    let o = zip::write::SimpleFileOptions::default();
    z.start_file("project.json", o).unwrap();
    z.write_all(&body).unwrap();
    z.start_file("manifest.json", o).unwrap();
    z.write_all(json!({"format":"kbls","schemaVersion":1,"entries":{"project.json": package::sha256_hex(&body)}}).to_string().as_bytes()).unwrap();
    z.finish().unwrap();
    assert_eq!(package::load(&p, None).unwrap()["metadata"]["title"], "Desde Python");
}

#[test]
fn malicious_packages_rejected() {
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("evil.kbls");
    let mut z = zip::ZipWriter::new(std::fs::File::create(&p).unwrap());
    let o = zip::write::SimpleFileOptions::default();
    z.start_file("../evil.txt", o).unwrap();
    z.write_all(b"x").unwrap();
    z.finish().unwrap();
    let e = package::load(&p, None).unwrap_err().to_string();
    assert!(e.contains("insegura"), "{e}");
    std::fs::write(d.path().join("g.kbls"), b"garbage").unwrap();
    assert!(package::load(&d.path().join("g.kbls"), None).is_err());
    let mut bad = project("x", "T", "", "C", 100.0);
    bad["versions"][0]["chords"][0]["symbol"] = json!("<script>");
    assert!(package::save(&bad, &d.path().join("b.kbls"), None, None).is_err());
}

#[test]
fn library_index_search_filters_and_setlists() {
    let d = tempfile::tempdir().unwrap();
    let mut lib = Library::open(d.path()).unwrap();
    let songs = [("a", "Canción del Mar", "Ana", "C", 100.0), ("b", "Noche de Tango", "Bruno", "Am", 70.0),
                 ("c", "Mar de fondo", "Carla", "G", 128.0)];
    for (id, t, a, k, bpm) in songs {
        let tonic = k.trim_end_matches('m');
        let mut p = project(id, t, a, tonic, bpm);
        if k.ends_with('m') { p["versions"][0]["key"]["mode"] = json!("minor"); }
        package::save(&p, &lib.songs_dir().join(format!("{id}.kbls")), None, None).unwrap();
    }
    std::fs::write(lib.songs_dir().join("broken.kbls"), b"nope").unwrap();
    let (n, errs) = lib.rescan().unwrap();
    assert_eq!(n, 3);
    assert_eq!(errs.len(), 1);
    // búsqueda sin acentos y por prefijo
    let r = lib.query(&SongQuery { text: Some("cancion".into()), ..Default::default() }).unwrap();
    assert_eq!(r.len(), 1);
    let r = lib.query(&SongQuery { text: Some("mar".into()), ..Default::default() }).unwrap();
    assert_eq!(r.iter().map(|s| s.id.as_str()).collect::<Vec<_>>(), ["a", "c"]);
    let r = lib.query(&SongQuery { key: Some("Am".into()), ..Default::default() }).unwrap();
    assert_eq!(r[0].title, "Noche de Tango");
    let r = lib.query(&SongQuery { bpm_min: Some(90.0), tag: Some("show".into()), ..Default::default() }).unwrap();
    assert_eq!(r.len(), 2);
    // rescan incremental: nada nuevo
    assert_eq!(lib.rescan().unwrap().0, 0);
    // repertorio: orden, tandas, duplicado
    let s = lib.save_setlist(&Setlist { id: String::new(), name: "Sábado".into(), modified_at: String::new(), items: vec![
        SetlistItem { song_id: "c".into(), version_id: None, block: Some("Tanda 1".into()), note: None },
        SetlistItem { song_id: "a".into(), version_id: Some("v1".into()), block: None, note: Some("bajar 1 tono".into()) },
    ]}).unwrap();
    let mut s2 = lib.duplicate_setlist(&s.id, "Domingo").unwrap();
    s2.items.reverse();
    lib.save_setlist(&s2).unwrap();
    assert_eq!(lib.get_setlist(&s.id).unwrap().unwrap().items[0].song_id, "c");
    assert_eq!(lib.get_setlist(&s2.id).unwrap().unwrap().items[0].song_id, "a");
    assert_eq!(lib.list_setlists().unwrap().len(), 2);
    // borrar archivo -> sale del índice
    std::fs::remove_file(lib.songs_dir().join("b.kbls")).unwrap();
    lib.rescan().unwrap();
    assert!(lib.get("b").unwrap().is_none());
}

#[test]
fn library_scales_to_5000_songs() {
    let d = tempfile::tempdir().unwrap();
    let mut lib = Library::open(d.path()).unwrap();
    let p0 = project("seed", "x", "", "C", 100.0);
    let dir = lib.songs_dir();
    for i in 0..5000 {
        let mut p = p0.clone();
        p["id"] = json!(format!("id{i}"));
        p["metadata"]["title"] = json!(format!("Canción número {i}"));
        package::save(&p, &dir.join(format!("{i}.kbls")), None, None).unwrap();
    }
    let t = std::time::Instant::now();
    assert_eq!(lib.rescan().unwrap().0, 5000);
    let scan = t.elapsed();
    let t = std::time::Instant::now();
    let r = lib.query(&SongQuery { text: Some("numero 4999".into()), ..Default::default() }).unwrap();
    let q = t.elapsed();
    assert_eq!(r.len(), 1);
    println!("rescan 5000: {scan:?}, búsqueda: {q:?}");
    assert!(q.as_millis() < 100, "búsqueda lenta: {q:?}");
}

#[test]
fn engine_runner_streams_progress_and_cancels() {
    use kbls_core::engine::*;
    use std::sync::{atomic::AtomicBool, Arc};
    let d = tempfile::tempdir().unwrap();
    // motor simulado: script que emite eventos JSONL (prueba del protocolo, no del análisis)
    let script = d.path().join("fake_engine.py");
    std::fs::write(&script, r#"import json,sys,time
args=sys.argv[1:]
f=args[1]
for p in (0.1,0.5,1.0):
    print(json.dumps({"event":"progress","file":f,"stage":"harmony","progress":p}),flush=True)
    time.sleep(float(__import__('os').environ.get('FAKE_DELAY','0')))
print(json.dumps({"event":"done","file":f,"output":"/tmp/x.kbls"}),flush=True)
"#).unwrap();
    let py = if cfg!(windows) { "python" } else { "python3" };
    let cmd = EngineCommand { program: py.into(), prefix_args: vec![script.to_string_lossy().into()], env: vec![] };
    let req = AnalyzeRequest { files: vec!["song.mp3".into()], out_dir: ".".into(), ..Default::default() };
    let mut evs = vec![];
    let outs = run_analysis(&cmd, &req, Arc::new(AtomicBool::new(false)), |e| evs.push(e)).unwrap();
    assert_eq!(outs, vec!["/tmp/x.kbls".to_string()]);
    assert_eq!(evs.len(), 4);
    std::env::set_var("FAKE_DELAY", "2");
    let cancel = Arc::new(AtomicBool::new(true));
    let r = run_analysis(&cmd, &req, cancel, |_| {});
    assert!(matches!(r, Err(kbls_core::Error::Cancelled)));
}

#[test]
fn real_engine_output_loads_and_indexes() {
    // Salida real del motor Python (audio sintético + letra simulada)
    let fx = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/demo.kbls");
    let p = package::load(&fx, None).unwrap();
    let s = kbls_core::library::summarize(&p, &fx);
    assert_eq!(s.key, "C");
    assert!((s.bpm - 100.0).abs() < 1.0);
    assert!(p["versions"][0]["sections"].as_array().unwrap().len() >= 5);
}

#[test]
fn engine_errors_are_reported_not_hidden() {
    use kbls_core::engine::*;
    let d = tempfile::tempdir().unwrap();
    let script = d.path().join("failing.py");
    std::fs::write(&script, "import sys\nprint('Traceback...', file=sys.stderr)\nprint('El repertorio está vacío', file=sys.stderr)\nsys.exit(2)\n").unwrap();
    let py = if cfg!(windows) { "python" } else { "python3" };
    let cmd = EngineCommand { program: py.into(), prefix_args: vec![script.to_string_lossy().into()], env: vec![] };
    let r = cmd.export_setlist(&json!({"name": "x", "items": []}), "out.pdf", "es", "light");
    match r {
        Err(kbls_core::Error::Engine(m)) => assert!(m.contains("vacío"), "{m}"),
        other => panic!("se esperaba error del motor, llegó {other:?}"),
    }
    let missing = EngineCommand { program: "no-existe-kbls-engine".into(), prefix_args: vec![], env: vec![] };
    assert!(matches!(missing.export("a.kbls", "txt", "o.txt", 0, "es"), Err(kbls_core::Error::Engine(_))));
}

/// Integración con el motor Python real. Se ejecuta solo si `KBLS_TEST_PYTHON` apunta a un
/// intérprete con `kbls_engine` instalado (en CI se configura; localmente es opcional).
#[test]
fn real_engine_exports_song_and_setlist() {
    let Ok(py) = std::env::var("KBLS_TEST_PYTHON") else {
        eprintln!("KBLS_TEST_PYTHON no definido: se omite la integración con el motor real");
        return;
    };
    use kbls_core::engine::*;
    let fx = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/demo.kbls");
    let d = tempfile::tempdir().unwrap();
    let cmd = EngineCommand { program: py.into(), prefix_args: vec!["-m".into(), "kbls_engine.cli".into()], env: vec![] };
    let txt = d.path().join("s.txt");
    cmd.export(&fx.to_string_lossy(), "txt", &txt.to_string_lossy(), 2, "es").unwrap();
    let t = std::fs::read_to_string(&txt).unwrap();
    assert!(t.contains("Bm"), "transporte +2 de Am debe dar Bm:\n{t}");
    let pdf = d.path().join("set.pdf");
    let spec = json!({"name": "Show", "items": [{"path": fx, "block": "Tanda 1"}, {"path": fx, "transpose": 2}]});
    cmd.export_setlist(&spec, &pdf.to_string_lossy(), "es", "dark").unwrap();
    assert!(std::fs::read(&pdf).unwrap().starts_with(b"%PDF"));
}

#[test]
fn bundled_engine_layout_is_discovered_and_isolated() {
    use kbls_core::engine::EngineCommand;
    let d = tempfile::tempdir().unwrap();
    let eng = d.path().join("engine");
    assert!(EngineCommand::bundled_python(&eng).is_none(), "sin motor empaquetado no se inventa uno");
    let exe = eng.join("python").join(if cfg!(windows) { "python.exe" } else { "bin/python3" });
    std::fs::create_dir_all(exe.parent().unwrap()).unwrap();
    std::fs::create_dir_all(eng.join("ffmpeg")).unwrap();
    // intérprete real en la ruta empaquetada (copia en Windows, enlace en Unix)
    let real = std::env::var("KBLS_TEST_PYTHON").ok();
    match &real {
        #[cfg(unix)]
        Some(py) => std::os::unix::fs::symlink(py, &exe).unwrap(),
        #[cfg(windows)]
        Some(_) => std::fs::write(&exe, b"").unwrap(),
        None => std::fs::write(&exe, b"").unwrap(),
    }
    let c = EngineCommand::bundled_python(&eng).unwrap();
    assert_eq!(c.program, exe);
    assert_eq!(c.prefix_args, vec!["-I", "-X", "utf8", "-m", "kbls_engine.cli"]);
    assert!(c.env.iter().any(|(k, v)| k == "KBLS_FFMPEG_DIR" && v.ends_with("ffmpeg")));
    #[cfg(unix)]
    if real.is_some() {
        let fx = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/demo.kbls");
        let out = d.path().join("o.txt");
        c.export(&fx.to_string_lossy(), "txt", &out.to_string_lossy(), 0, "en").unwrap();
        assert!(std::fs::read_to_string(out).unwrap().contains("Am"));
    }
}

#[test]
fn invalid_utf8_progress_does_not_break_the_pipe() {
    // Regresión (Windows, archivo "Café"): una línea con bytes cp1252 hacía que la app dejara de
    // leer; el motor fallaba con "OSError: [Errno 22] Invalid argument" al seguir escribiendo.
    use kbls_core::engine::*;
    use std::sync::{atomic::AtomicBool, Arc};
    let d = tempfile::tempdir().unwrap();
    let script = d.path().join("cp1252_engine.py");
    std::fs::write(&script, r#"import sys, json
out = sys.stdout.buffer
out.write(b'{"event":"progress","file":"Caf\xe9.mp3","stage":"decode","progress":0.1}\n')
for i in range(2000):
    out.write(b'{"event":"progress","file":"x","stage":"rhythm","progress":0.5}\n')
out.write(json.dumps({"event":"done","file":"x","output":"ok.kbls"}).encode() + b"\n")
out.flush()
"#).unwrap();
    let py = if cfg!(windows) { "python" } else { "python3" };
    let cmd = EngineCommand { program: py.into(), prefix_args: vec![script.to_string_lossy().into()], env: vec![] };
    let req = AnalyzeRequest { files: vec!["Café.mp3".into()], out_dir: ".".into(), ..Default::default() };
    let mut n = 0;
    let outs = run_analysis(&cmd, &req, Arc::new(AtomicBool::new(false)), |_| n += 1).unwrap();
    assert_eq!(outs, vec!["ok.kbls".to_string()]);
    assert!(n >= 2000);
}

#[test]
fn engine_error_message_includes_location() {
    let tb = "Traceback (most recent call last):\n  File \"C:\\x\\cli.py\", line 15, in _emit\n    sys.stdout.flush()\nOSError: [Errno 22] Invalid argument\n";
    let m = kbls_core::engine::summarize_stderr(tb);
    assert!(m.starts_with("OSError: [Errno 22] Invalid argument — en File"), "{m}");
    assert!(kbls_core::engine::summarize_stderr("").contains("sin mensaje"));
}

/// Motor INSTALADO por el instalador (solo en CI Windows: `KBLS_TEST_BUNDLED_ENGINE=<instalación>\engine`).
/// Mismo camino que la app: `bundled_python` + `run_analysis` con progreso JSONL, archivo con acentos.
#[test]
fn installed_bundled_engine_analyzes_non_ascii_file() {
    let Ok(dir) = std::env::var("KBLS_TEST_BUNDLED_ENGINE") else {
        eprintln!("KBLS_TEST_BUNDLED_ENGINE no definido: se omite");
        return;
    };
    use kbls_core::engine::*;
    use std::sync::{atomic::AtomicBool, Arc};
    let mut cmd = EngineCommand::bundled_python(std::path::Path::new(&dir)).expect("motor empaquetado no encontrado");
    let d = tempfile::tempdir().unwrap();
    cmd.env.push(("NUMBA_CACHE_DIR".into(), d.path().join("numba").to_string_lossy().into()));
    let wav = d.path().join("Café ñandú.wav");
    let st = std::process::Command::new(&cmd.program)
        .args(["-I", "-X", "utf8", "-c",
               "import sys, soundfile as sf\nfrom kbls_engine.testing.synth import pop_song\ns = pop_song(90, seed=4)\nsf.write(sys.argv[1], s.y[: s.sr * 30], s.sr)",
               &wav.to_string_lossy()])
        .status().unwrap();
    assert!(st.success());
    let req = AnalyzeRequest { files: vec![wav.to_string_lossy().into()], out_dir: d.path().to_string_lossy().into(),
                               lyrics: false, ..Default::default() };
    let mut progress = 0;
    let outs = run_analysis(&cmd, &req, Arc::new(AtomicBool::new(false)), |e| {
        if matches!(e, EngineEvent::Progress { .. }) { progress += 1 }
    }).unwrap();
    assert_eq!(outs.len(), 1, "{outs:?}");
    assert!(progress > 3);
    let p = kbls_core::package::load(std::path::Path::new(&outs[0]), None).unwrap();
    assert_eq!(p["source"]["fileName"], "Café ñandú.wav");
    let pdf = d.path().join("Café.pdf");
    cmd.export(&outs[0], "pdf", &pdf.to_string_lossy(), 2, "es").unwrap();
    assert!(std::fs::read(&pdf).unwrap().starts_with(b"%PDF"));
}
