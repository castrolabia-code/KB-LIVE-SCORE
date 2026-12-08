//! Ejecución del motor de análisis (`kbls-engine`) como proceso auxiliar.
//! Lee eventos JSON por línea, permite cancelar y nunca bloquea la interfaz.

use serde::{Deserialize, Serialize};
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;

use crate::error::{Error, Result};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase", tag = "event")]
pub enum EngineEvent {
    Progress { file: String, stage: String, progress: f64 },
    Done { file: String, output: String },
    Error { file: String, message: String },
    Cancelled { file: String },
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AnalyzeRequest {
    pub files: Vec<String>,
    pub out_dir: String,
    pub lyrics: bool,
    pub language: Option<String>,
    pub whisper_model: Option<String>,
    pub meter: Option<String>,
    pub lyrics_file: Option<String>,
    pub embed_audio: bool,
}

/// Cómo invocar el motor: ejecutable empaquetado o `python -m kbls_engine.cli` en desarrollo.
#[derive(Debug, Clone, Default)]
pub struct EngineCommand {
    pub program: PathBuf,
    pub prefix_args: Vec<String>,
    /// Variables de entorno extra para el proceso (p. ej. `KBLS_FFMPEG_DIR` del motor empaquetado).
    pub env: Vec<(String, String)>,
}

impl EngineCommand {
    pub fn discover(bundled: Option<&Path>) -> Self {
        if let Some(b) = bundled.filter(|b| b.exists()) {
            return Self { program: b.to_path_buf(), ..Default::default() };
        }
        if let Ok(p) = std::env::var("KBLS_ENGINE") {
            return Self { program: p.into(), ..Default::default() };
        }
        let py = std::env::var("KBLS_PYTHON").unwrap_or_else(|_| if cfg!(windows) { "python".into() } else { "python3".into() });
        Self::python(py.into())
    }

    /// Motor como módulo de un intérprete Python.
    pub fn python(interpreter: PathBuf) -> Self {
        Self { program: interpreter, prefix_args: vec!["-m".into(), "kbls_engine.cli".into()], env: vec![] }
    }

    /// Motor empaquetado con la app: `<recursos>/engine/python/python(.exe)` (Python embebible)
    /// y `<recursos>/engine/ffmpeg/` (FFmpeg LGPL). Devuelve `None` si no está.
    pub fn bundled_python(engine_dir: &Path) -> Option<Self> {
        let exe = engine_dir.join("python").join(if cfg!(windows) { "python.exe" } else { "bin/python3" });
        if !exe.exists() {
            return None;
        }
        let mut c = Self::python(exe);
        // aislado del Python del usuario (-I ignora también PYTHONIOENCODING): forzar UTF-8 con -X utf8
        c.prefix_args.splice(0..0, ["-I".to_string(), "-X".into(), "utf8".into()]);
        let ff = engine_dir.join("ffmpeg");
        if ff.is_dir() {
            c.env.push(("KBLS_FFMPEG_DIR".into(), ff.to_string_lossy().into()));
        }
        Some(c)
    }

    fn analyze_args(&self, r: &AnalyzeRequest) -> Vec<String> {
        let mut a = self.prefix_args.clone();
        a.push("analyze".into());
        a.extend(r.files.iter().cloned());
        a.extend(["-o".into(), r.out_dir.clone(), "--jsonl".into()]);
        if !r.lyrics {
            a.push("--no-lyrics".into());
        }
        if let Some(l) = &r.language { a.extend(["--language".into(), l.clone()]); }
        if let Some(m) = &r.whisper_model { a.extend(["--whisper-model".into(), m.clone()]); }
        if let Some(m) = &r.meter { a.extend(["--meter".into(), m.clone()]); }
        if let Some(f) = &r.lyrics_file { a.extend(["--lyrics-file".into(), f.clone()]); }
        if r.embed_audio { a.push("--embed-audio".into()); }
        a
    }

    pub fn export(&self, project: &str, format: &str, output: &str, transpose: i32, lang: &str) -> Result<()> {
        self.run(vec!["export".into(), project.into(), "--format".into(), format.into(), "-o".into(), output.into(),
                      "--transpose".into(), transpose.to_string(), "--lang".into(), lang.into()])
    }

    /// PDF de repertorio. `spec` = `{name, items:[{path, versionId?, transpose?, block?}]}` (ver CLI `export-setlist`).
    pub fn export_setlist(&self, spec: &serde_json::Value, output: &str, lang: &str, theme: &str) -> Result<()> {
        let mut f = tempfile::Builder::new().prefix("kbls-setlist-").suffix(".json").tempfile()?;
        std::io::Write::write_all(&mut f, serde_json::to_string(spec)?.as_bytes())?;
        let spec_path = f.path().to_string_lossy().to_string();
        self.run(vec!["export-setlist".into(), spec_path, "-o".into(), output.into(), "--lang".into(), lang.into(),
                      "--theme".into(), theme.into()])
    }

    fn run(&self, args: Vec<String>) -> Result<()> {
        let mut a = self.prefix_args.clone();
        a.extend(args);
        let out = hidden(Command::new(&self.program)).args(a).env("PYTHONIOENCODING", "utf-8")
            .envs(self.env.iter().map(|(k, v)| (k, v))).output()
            .map_err(|e| Error::Engine(format!("No se pudo iniciar el motor: {e}")))?;
        if !out.status.success() {
            return Err(Error::Engine(summarize_stderr(&String::from_utf8_lossy(&out.stderr))));
        }
        Ok(())
    }
}

#[cfg(windows)]
fn hidden(mut c: Command) -> Command {
    use std::os::windows::process::CommandExt;
    c.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    c
}
#[cfg(not(windows))]
fn hidden(c: Command) -> Command {
    c
}

/// Ejecuta un análisis por lotes. `on_event` recibe cada evento; `cancel` detiene el proceso.
pub fn run_analysis(cmd: &EngineCommand, req: &AnalyzeRequest, cancel: Arc<AtomicBool>,
                    mut on_event: impl FnMut(EngineEvent)) -> Result<Vec<String>> {
    let mut child: Child = hidden(Command::new(&cmd.program))
        .args(cmd.analyze_args(req))
        .stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped())
        .env("PYTHONIOENCODING", "utf-8")
        .envs(cmd.env.iter().map(|(k, v)| (k, v)))
        .spawn()
        .map_err(|e| Error::Engine(format!("No se pudo iniciar el motor de análisis: {e}")))?;
    let stdout = child.stdout.take().expect("stdout");
    let stderr = child.stderr.take().expect("stderr");
    let err_thread = std::thread::spawn(move || {
        // Se guarda el final (donde está la excepción), tolerando bytes no UTF-8
        let mut s = String::new();
        for l in lossy_lines(stderr) {
            s.push_str(&l);
            s.push('\n');
            if s.len() > 16000 { s.drain(..s.len() - 8000); }
        }
        s
    });
    // Hilo vigilante de cancelación
    let pid_child = Arc::new(std::sync::Mutex::new(child));
    let watcher = {
        let c = pid_child.clone();
        let cancel = cancel.clone();
        std::thread::spawn(move || loop {
            std::thread::sleep(std::time::Duration::from_millis(150));
            let mut g = c.lock().unwrap();
            if matches!(g.try_wait(), Ok(Some(_))) { break; }
            if cancel.load(Ordering::Relaxed) { let _ = g.kill(); break; }
        })
    };
    let mut outputs = Vec::new();
    // Nunca dejar de leer ante una línea inválida: cerrar la tubería haría fallar al motor
    // (en Windows: "OSError: [Errno 22] Invalid argument" al escribir).
    for line in lossy_lines(stdout) {
        if let Ok(ev) = serde_json::from_str::<EngineEvent>(&line) {
            if let EngineEvent::Done { output, .. } = &ev { outputs.push(output.clone()); }
            on_event(ev);
        }
    }
    let status = pid_child.lock().unwrap().wait()?;
    let _ = watcher.join();
    let stderr_txt = err_thread.join().unwrap_or_default();
    if cancel.load(Ordering::Relaxed) {
        return Err(Error::Cancelled);
    }
    if !status.success() && outputs.is_empty() {
        return Err(Error::Engine(summarize_stderr(&stderr_txt)));
    }
    Ok(outputs)
}

/// Líneas de un flujo, decodificando con reemplazo los bytes que no son UTF-8.
fn lossy_lines<R: std::io::Read>(r: R) -> impl Iterator<Item = String> {
    let mut br = BufReader::new(r);
    std::iter::from_fn(move || {
        let mut buf = Vec::new();
        match br.read_until(b'\n', &mut buf) {
            Ok(0) | Err(_) => None,
            Ok(_) => Some(String::from_utf8_lossy(&buf).trim_end_matches(['\r', '\n']).to_string()),
        }
    })
}

/// Mensaje de error útil: la excepción final y, si hay traza, el último lugar del código.
pub fn summarize_stderr(stderr: &str) -> String {
    let lines: Vec<&str> = stderr.lines().filter(|l| !l.trim().is_empty()).collect();
    let Some(last) = lines.last() else { return "error desconocido (el motor terminó sin mensaje)".into() };
    let place = lines.iter().rev().find(|l| l.trim_start().starts_with("File \"")).map(|l| l.trim());
    match place {
        Some(p) => format!("{} — en {}", last.trim(), p).chars().take(800).collect(),
        None => last.trim().chars().take(800).collect(),
    }
}
