//! Validación estructural de project.json (espejo de kbls.validate_project en Python).
use serde_json::Value;
use std::collections::HashSet;

use crate::error::{Error, Result};

const SECTION_TYPES: &[&str] = &["intro", "verse", "prechorus", "chorus", "bridge", "interlude", "solo", "break",
    "outro", "section", "tag", "coda"];

fn req(cond: bool, msg: &str) -> Result<()> {
    if cond { Ok(()) } else { Err(Error::Invalid(msg.to_string())) }
}

fn num(v: Option<&Value>) -> Option<f64> {
    v.and_then(Value::as_f64).filter(|x| x.is_finite())
}

/// Validación mínima de un cifrado (raíz A-G, sostenido/bemol opcional) o N.C./%.
pub fn symbol_is_valid(s: &str) -> bool {
    if s == "N.C." || s == "%" {
        return true;
    }
    let mut ch = s.chars();
    match ch.next() {
        Some(c) if ('A'..='G').contains(&c.to_ascii_uppercase()) => {}
        _ => return false,
    }
    s.len() <= 32 && !s.chars().any(|c| c.is_control() || c == '<' || c == '>')
}

pub fn validate_project(p: &Value) -> Result<()> {
    req(p.is_object(), "El proyecto debe ser un objeto")?;
    req(p["format"] == "kbls", "No es un proyecto KB LIVE SCORE")?;
    let sv = p["schemaVersion"].as_i64().ok_or_else(|| Error::Invalid("schemaVersion ausente".into()))?;
    req(sv <= 1, &format!("Proyecto creado con una versión más nueva (esquema {sv})"))?;
    req(p["id"].as_str().map(|s| s.len() <= 64).unwrap_or(false), "id inválido")?;
    let title = p["metadata"]["title"].as_str().ok_or_else(|| Error::Invalid("metadata.title requerido".into()))?;
    req(title.chars().count() <= 500, "Título demasiado largo")?;
    let vers = p["versions"].as_array().ok_or_else(|| Error::Invalid("versions inválido".into()))?;
    req(vers.len() <= 200, "Demasiadas versiones")?;
    let mut ids = HashSet::new();
    for v in vers {
        validate_version(v)?;
        req(ids.insert(v["id"].as_str().unwrap_or_default().to_string()), "id de versión duplicado")?;
    }
    if !vers.is_empty() {
        req(p["activeVersionId"].as_str().map(|s| ids.contains(s)).unwrap_or(false),
            "activeVersionId no corresponde a ninguna versión")?;
    }
    Ok(())
}

fn validate_version(v: &Value) -> Result<()> {
    req(v["id"].is_string() && v["name"].is_string(), "versión inválida")?;
    let m = v["meter"].as_array();
    req(m.map(|m| m.len() == 2 && m.iter().all(|x| x.as_i64().map(|n| (1..=32).contains(&n)).unwrap_or(false)))
        .unwrap_or(false), "métrica inválida")?;
    let bpm = num(v.get("bpm")).unwrap_or(-1.0);
    req(bpm > 0.0 && bpm < 400.0, "bpm fuera de rango")?;
    let bars = v["bars"].as_array().ok_or_else(|| Error::Invalid("bars inválido".into()))?;
    let nb = bars.len() as i64;
    for b in bars {
        req(num(b.get("start")).is_some() && num(b.get("end")).is_some(), "compás inválido")?;
        req(b["beats"].as_i64().map(|n| (1..=32).contains(&n)).unwrap_or(false), "bar.beats inválido")?;
    }
    for c in v["chords"].as_array().map(|a| a.as_slice()).unwrap_or(&[]) {
        let s = c["symbol"].as_str().unwrap_or("");
        req(symbol_is_valid(s), &format!("acorde inválido: {s:?}"))?;
        req(c["bar"].as_i64().map(|b| b >= 0 && b < nb.max(1)).unwrap_or(false), "acorde fuera de compás")?;
        req(num(c.get("beat")).is_some(), "chord.beat inválido")?;
    }
    for s in v["sections"].as_array().map(|a| a.as_slice()).unwrap_or(&[]) {
        req(s["type"].as_str().map(|t| SECTION_TYPES.contains(&t)).unwrap_or(false), "tipo de sección inválido")?;
        let (a, b) = (s["startBar"].as_i64().unwrap_or(-1), s["endBar"].as_i64().unwrap_or(-1));
        req(0 <= a && a < b && b <= nb, "rango de compases de sección inválido")?;
        for ln in s["lines"].as_array().map(|a| a.as_slice()).unwrap_or(&[]) {
            req(matches!(ln["kind"].as_str(), Some("lyric" | "bars" | "note")), "línea inválida")?;
        }
    }
    for ln in v["lyrics"]["lines"].as_array().map(|a| a.as_slice()).unwrap_or(&[]) {
        req(ln["text"].as_str().map(|t| t.len() <= 2000).unwrap_or(false), "línea de letra inválida")?;
    }
    for a in v["annotations"].as_array().map(|a| a.as_slice()).unwrap_or(&[]) {
        req(a["text"].as_str().map(|t| t.len() <= 5000).unwrap_or(false), "anotación inválida")?;
    }
    Ok(())
}
