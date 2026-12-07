//! Lectura/escritura de paquetes `.kbls` (ZIP + manifiesto + hashes).
//! Mismas reglas que `engine/kbls_engine/project/kbls.py` (ver spec/kbls-format.md).

use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};

use crate::error::{Error, Result};
use crate::validate::validate_project;

pub const MAX_PROJECT_JSON: u64 = 32 * 1024 * 1024;
pub const MAX_AUDIO: u64 = 400 * 1024 * 1024;
pub const MAX_ENTRIES: usize = 16;

pub fn sha256_hex(data: &[u8]) -> String {
    hex::encode(Sha256::digest(data))
}

fn check_member(name: &str) -> Result<()> {
    let bad = name.starts_with('/') || name.contains('\\') || name.contains(':')
        || name.split('/').any(|p| p == ".." || p.is_empty());
    if bad {
        return Err(Error::Invalid(format!("Ruta insegura en el paquete: {name:?}")));
    }
    let parts: Vec<&str> = name.split('/').collect();
    let ok = name == "project.json" || name == "manifest.json" || (parts.len() == 2 && parts[0] == "audio");
    if !ok {
        return Err(Error::Invalid(format!("Entrada no permitida: {name:?}")));
    }
    Ok(())
}

fn read_limited<R: Read>(r: R, limit: u64, name: &str) -> Result<Vec<u8>> {
    let mut buf = Vec::new();
    r.take(limit + 1).read_to_end(&mut buf)?;
    if buf.len() as u64 > limit {
        return Err(Error::Invalid(format!("{name} excede el tamaño permitido")));
    }
    Ok(buf)
}

/// Carga y valida un proyecto. Si `audio_dir` se indica, extrae el audio embebido.
pub fn load(path: &Path, audio_dir: Option<&Path>) -> Result<Value> {
    let f = fs::File::open(path)?;
    let mut z = zip::ZipArchive::new(f).map_err(|_| Error::Invalid("Archivo .kbls dañado o inválido".into()))?;
    if z.len() > MAX_ENTRIES {
        return Err(Error::Invalid("Demasiadas entradas en el paquete".into()));
    }
    let mut names = Vec::new();
    for i in 0..z.len() {
        let e = z.by_index(i).map_err(|e| Error::Invalid(e.to_string()))?;
        let name = e.name().to_string();
        check_member(&name)?;
        let lim = if name.starts_with("audio/") { MAX_AUDIO } else { MAX_PROJECT_JSON };
        if e.size() > lim {
            return Err(Error::Invalid(format!("Entrada demasiado grande: {name}")));
        }
        names.push(name);
    }
    let read = |z: &mut zip::ZipArchive<fs::File>, n: &str, lim: u64| -> Result<Vec<u8>> {
        let e = z.by_name(n).map_err(|_| Error::Invalid(format!("Falta {n}")))?;
        read_limited(e, lim, n)
    };
    let manifest: Value = serde_json::from_slice(&read(&mut z, "manifest.json", 1 << 20)?)
        .map_err(|_| Error::Invalid("manifest.json mal formado".into()))?;
    let body = read(&mut z, "project.json", MAX_PROJECT_JSON)?;
    let entries = manifest.get("entries").cloned().unwrap_or(json!({}));
    if entries.get("project.json").and_then(Value::as_str) != Some(sha256_hex(&body).as_str()) {
        return Err(Error::Invalid("project.json no coincide con su hash (archivo corrupto)".into()));
    }
    let mut project: Value =
        serde_json::from_slice(&body).map_err(|_| Error::Invalid("project.json mal formado".into()))?;
    validate_project(&project)?;
    if let Some(dir) = audio_dir {
        for n in names.iter().filter(|n| n.starts_with("audio/")) {
            let data = read(&mut z, n, MAX_AUDIO)?;
            if entries.get(n.as_str()).and_then(Value::as_str) != Some(sha256_hex(&data).as_str()) {
                return Err(Error::Invalid(format!("{n} corrupto")));
            }
            let out = dir.join(safe_name(n.rsplit('/').next().unwrap_or("audio")));
            fs::write(&out, data)?;
            if !project.get("source").map(Value::is_object).unwrap_or(false) {
                project["source"] = json!({});
            }
            project["source"]["localPath"] = json!(out.to_string_lossy());
        }
    }
    Ok(project)
}

pub fn safe_name(name: &str) -> String {
    let s: String = name.chars().filter(|c| c.is_alphanumeric() || "._- ".contains(*c)).collect();
    let s = s.trim_matches(|c| c == '.' || c == ' ').chars().take(120).collect::<String>();
    if s.is_empty() { "audio".into() } else { s }
}

/// Guarda de forma atómica (temporal en la misma carpeta + renombrado).
/// Si `keep_audio_from` apunta a un .kbls existente, conserva su audio embebido.
pub fn save(project: &Value, path: &Path, audio: Option<&Path>, keep_audio_from: Option<&Path>) -> Result<()> {
    validate_project(project)?;
    let body = serde_json::to_vec(project)?;
    let mut entries = BTreeMap::new();
    entries.insert("project.json".to_string(), sha256_hex(&body));
    let dir = path.parent().unwrap_or(Path::new("."));
    fs::create_dir_all(dir)?;
    let tmp = tempfile::NamedTempFile::new_in(dir)?;
    {
        let mut w = zip::ZipWriter::new(tmp.as_file());
        let deflate = zip::write::SimpleFileOptions::default().compression_method(zip::CompressionMethod::Deflated);
        let stored = zip::write::SimpleFileOptions::default().compression_method(zip::CompressionMethod::Stored)
            .large_file(true);
        w.start_file("project.json", deflate).map_err(zerr)?;
        w.write_all(&body)?;
        let mut audio_blobs: Vec<(String, Vec<u8>)> = Vec::new();
        if let Some(a) = audio {
            let name = format!("audio/{}", safe_name(&a.file_name().unwrap_or_default().to_string_lossy()));
            audio_blobs.push((name, fs::read(a)?));
        } else if let Some(old) = keep_audio_from.filter(|p| p.exists()) {
            if let Ok(mut z) = zip::ZipArchive::new(fs::File::open(old)?) {
                for i in 0..z.len() {
                    let e = z.by_index(i).map_err(zerr)?;
                    let n = e.name().to_string();
                    if n.starts_with("audio/") && check_member(&n).is_ok() {
                        audio_blobs.push((n.clone(), read_limited(e, MAX_AUDIO, &n)?));
                    }
                }
            }
        }
        for (name, data) in &audio_blobs {
            entries.insert(name.clone(), sha256_hex(data));
            w.start_file(name.as_str(), stored).map_err(zerr)?;
            w.write_all(data)?;
        }
        w.start_file("manifest.json", deflate).map_err(zerr)?;
        w.write_all(serde_json::to_string(&json!({"format": "kbls", "schemaVersion": 1, "entries": entries}))?.as_bytes())?;
        w.finish().map_err(zerr)?;
    }
    tmp.as_file().sync_all()?;
    tmp.persist(path).map_err(|e| Error::Io(e.error))?;
    Ok(())
}

fn zerr(e: zip::result::ZipError) -> Error {
    Error::Invalid(e.to_string())
}

/// Copia de recuperación (autoguardado) junto al proyecto: `<nombre>.kbls.autosave`.
pub fn autosave_path(path: &Path) -> PathBuf {
    let mut p = path.as_os_str().to_owned();
    p.push(".autosave");
    PathBuf::from(p)
}
