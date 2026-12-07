//! Biblioteca musical en SQLite (índice de proyectos `.kbls` + repertorios).
//! Los proyectos viven como archivos `.kbls` en la carpeta de biblioteca; la base
//! es un índice reconstruible y guarda los repertorios (que nunca modifican los
//! archivos musicales).

use rusqlite::{params, Connection, OptionalExtension};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::path::{Path, PathBuf};

use crate::error::{Error, Result};
use crate::package;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct SongSummary {
    pub id: String,
    pub path: String,
    pub title: String,
    pub artist: String,
    pub genre: String,
    pub key: String,
    pub bpm: f64,
    pub duration_sec: f64,
    pub tags: Vec<String>,
    pub favorite: bool,
    pub versions: i64,
    pub modified_at: String,
    pub analysis: String, // "done" | "none"
    pub sync_revision: i64,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SongQuery {
    pub text: Option<String>,
    pub key: Option<String>,
    pub genre: Option<String>,
    pub tag: Option<String>,
    pub favorite: Option<bool>,
    pub bpm_min: Option<f64>,
    pub bpm_max: Option<f64>,
    pub limit: Option<i64>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct SetlistItem {
    pub song_id: String,
    pub version_id: Option<String>,
    pub block: Option<String>, // nombre de tanda que comienza en este ítem
    pub note: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct Setlist {
    pub id: String,
    pub name: String,
    pub items: Vec<SetlistItem>,
    pub modified_at: String,
}

pub struct Library {
    pub root: PathBuf,
    db: Connection,
}

const SCHEMA: &str = r#"
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS songs(
  id TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE, title TEXT NOT NULL, artist TEXT NOT NULL DEFAULT '',
  genre TEXT NOT NULL DEFAULT '', key TEXT NOT NULL DEFAULT '', bpm REAL NOT NULL DEFAULT 0,
  duration REAL NOT NULL DEFAULT 0, tags TEXT NOT NULL DEFAULT '[]', favorite INTEGER NOT NULL DEFAULT 0,
  versions INTEGER NOT NULL DEFAULT 0, modified TEXT NOT NULL DEFAULT '', analysis TEXT NOT NULL DEFAULT 'none',
  revision INTEGER NOT NULL DEFAULT 1, file_mtime INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS songs_title ON songs(title COLLATE NOCASE);
CREATE VIRTUAL TABLE IF NOT EXISTS songs_fts USING fts5(id UNINDEXED, title, artist, tags, tokenize='unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS setlists(id TEXT PRIMARY KEY, name TEXT NOT NULL, modified TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS setlist_items(
  setlist_id TEXT NOT NULL REFERENCES setlists(id) ON DELETE CASCADE, position INTEGER NOT NULL,
  song_id TEXT NOT NULL, version_id TEXT, block TEXT, note TEXT, PRIMARY KEY(setlist_id, position)
);
PRAGMA foreign_keys=ON;
"#;

fn now() -> String {
    // Segundos desde época, suficiente para ordenar; el formato ISO lo da el proyecto.
    let s = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    s.to_string()
}

fn mtime(p: &Path) -> i64 {
    std::fs::metadata(p).and_then(|m| m.modified()).ok()
        .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok()).map(|d| d.as_millis() as i64).unwrap_or(0)
}

pub fn summarize(project: &Value, path: &Path) -> SongSummary {
    let md = &project["metadata"];
    let active = project["activeVersionId"].as_str().unwrap_or("");
    let v = project["versions"].as_array().and_then(|vs| vs.iter().find(|v| v["id"] == active)).cloned()
        .unwrap_or(Value::Null);
    let key = match (v["key"]["tonic"].as_str(), v["key"]["mode"].as_str()) {
        (Some(t), Some("minor")) => format!("{t}m"),
        (Some(t), _) => t.to_string(),
        _ => String::new(),
    };
    SongSummary {
        id: project["id"].as_str().unwrap_or_default().to_string(),
        path: path.to_string_lossy().to_string(),
        title: md["title"].as_str().unwrap_or_default().to_string(),
        artist: md["artist"].as_str().unwrap_or_default().to_string(),
        genre: md["genre"].as_str().unwrap_or_default().to_string(),
        key,
        bpm: v["bpm"].as_f64().unwrap_or(0.0),
        duration_sec: md["durationSec"].as_f64().unwrap_or(0.0),
        tags: md["tags"].as_array().map(|a| a.iter().filter_map(|t| t.as_str().map(String::from)).collect())
            .unwrap_or_default(),
        favorite: md["favorite"].as_bool().unwrap_or(false),
        versions: project["versions"].as_array().map(|a| a.len() as i64).unwrap_or(0),
        modified_at: project["modifiedAt"].as_str().unwrap_or_default().to_string(),
        analysis: if project["analysis"].is_object() { "done".into() } else { "none".into() },
        sync_revision: project["sync"]["revision"].as_i64().unwrap_or(1),
    }
}

impl Library {
    pub fn open(root: &Path) -> Result<Self> {
        std::fs::create_dir_all(root.join("songs"))?;
        let db = Connection::open(root.join("library.db"))?;
        db.execute_batch(SCHEMA)?;
        Ok(Self { root: root.to_path_buf(), db })
    }

    pub fn songs_dir(&self) -> PathBuf {
        self.root.join("songs")
    }

    /// Indexa (o reindexa si cambió) un archivo .kbls.
    pub fn index_file(&mut self, path: &Path) -> Result<SongSummary> {
        let project = package::load(path, None)?;
        let s = summarize(&project, path);
        let tx = self.db.transaction()?;
        // si existía otro registro con el mismo id en otra ruta, se reemplaza
        tx.execute("DELETE FROM songs WHERE id=?1 OR path=?2", params![s.id, s.path])?;
        tx.execute("DELETE FROM songs_fts WHERE id=?1", params![s.id])?;
        tx.execute(
            "INSERT INTO songs(id,path,title,artist,genre,key,bpm,duration,tags,favorite,versions,modified,analysis,revision,file_mtime)
             VALUES(?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15)",
            params![s.id, s.path, s.title, s.artist, s.genre, s.key, s.bpm, s.duration_sec,
                    serde_json::to_string(&s.tags)?, s.favorite as i64, s.versions, s.modified_at, s.analysis,
                    s.sync_revision, mtime(path)],
        )?;
        tx.execute("INSERT INTO songs_fts(id,title,artist,tags) VALUES(?1,?2,?3,?4)",
                   params![s.id, s.title, s.artist, s.tags.join(" ")])?;
        tx.commit()?;
        Ok(s)
    }

    /// Recorre la carpeta de canciones: agrega nuevos, actualiza modificados, quita borrados.
    /// Devuelve (indexados, errores [(ruta, mensaje)]).
    pub fn rescan(&mut self) -> Result<(usize, Vec<(String, String)>)> {
        let mut known: std::collections::HashMap<String, i64> = std::collections::HashMap::new();
        {
            let mut st = self.db.prepare("SELECT path, file_mtime FROM songs")?;
            let rows = st.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, i64>(1)?)))?;
            for r in rows {
                let (p, m) = r?;
                known.insert(p, m);
            }
        }
        let mut seen = std::collections::HashSet::new();
        let mut n = 0;
        let mut errors = Vec::new();
        for e in std::fs::read_dir(self.songs_dir())? {
            let p = e?.path();
            if p.extension().and_then(|x| x.to_str()) != Some("kbls") {
                continue;
            }
            let key = p.to_string_lossy().to_string();
            seen.insert(key.clone());
            if known.get(&key) == Some(&mtime(&p)) {
                continue;
            }
            match self.index_file(&p) {
                Ok(_) => n += 1,
                Err(err) => errors.push((key, err.to_string())),
            }
        }
        for p in known.keys().filter(|p| !seen.contains(*p)) {
            let id: Option<String> = self.db.query_row("SELECT id FROM songs WHERE path=?1", [p], |r| r.get(0)).optional()?;
            self.db.execute("DELETE FROM songs WHERE path=?1", [p])?;
            if let Some(id) = id {
                self.db.execute("DELETE FROM songs_fts WHERE id=?1", [id])?;
            }
        }
        Ok((n, errors))
    }

    pub fn get(&self, id: &str) -> Result<Option<SongSummary>> {
        let mut st = self.db.prepare(&format!("{SELECT} WHERE s.id=?1"))?;
        Ok(st.query_row([id], row_to_summary).optional()?)
    }

    pub fn query(&self, q: &SongQuery) -> Result<Vec<SongSummary>> {
        let mut sql = format!("{SELECT} WHERE 1=1");
        let mut args: Vec<Box<dyn rusqlite::ToSql>> = Vec::new();
        if let Some(t) = q.text.as_deref().map(str::trim).filter(|t| !t.is_empty()) {
            // búsqueda instantánea por prefijo de cada palabra, sin acentos
            let fts: String = t.split_whitespace()
                .map(|w| format!("\"{}\"*", w.replace('"', "")))
                .collect::<Vec<_>>().join(" ");
            sql += " AND s.id IN (SELECT id FROM songs_fts WHERE songs_fts MATCH ?)";
            args.push(Box::new(fts));
        }
        if let Some(k) = &q.key {
            sql += " AND s.key=?";
            args.push(Box::new(k.clone()));
        }
        if let Some(g) = &q.genre {
            sql += " AND s.genre=? COLLATE NOCASE";
            args.push(Box::new(g.clone()));
        }
        if let Some(tag) = &q.tag {
            sql += " AND EXISTS (SELECT 1 FROM json_each(s.tags) WHERE value=?)";
            args.push(Box::new(tag.clone()));
        }
        if let Some(f) = q.favorite {
            sql += " AND s.favorite=?";
            args.push(Box::new(f as i64));
        }
        if let Some(m) = q.bpm_min {
            sql += " AND s.bpm>=?";
            args.push(Box::new(m));
        }
        if let Some(m) = q.bpm_max {
            sql += " AND s.bpm<=?";
            args.push(Box::new(m));
        }
        sql += " ORDER BY s.title COLLATE NOCASE LIMIT ?";
        args.push(Box::new(q.limit.unwrap_or(10000)));
        let mut st = self.db.prepare(&sql)?;
        let rows = st.query_map(rusqlite::params_from_iter(args.iter().map(|b| b.as_ref())), row_to_summary)?;
        Ok(rows.collect::<std::result::Result<Vec<_>, _>>()?)
    }

    pub fn remove(&mut self, id: &str, delete_file: bool) -> Result<()> {
        if let Some(s) = self.get(id)? {
            if delete_file {
                std::fs::remove_file(&s.path).ok();
            }
        }
        self.db.execute("DELETE FROM songs WHERE id=?1", [id])?;
        self.db.execute("DELETE FROM songs_fts WHERE id=?1", [id])?;
        Ok(())
    }

    // ---------------- Repertorios ----------------

    pub fn save_setlist(&mut self, s: &Setlist) -> Result<Setlist> {
        if s.name.trim().is_empty() || s.name.len() > 200 {
            return Err(Error::Invalid("Nombre de repertorio inválido".into()));
        }
        let id = if s.id.is_empty() { uuid::Uuid::new_v4().to_string() } else { s.id.clone() };
        let tx = self.db.transaction()?;
        tx.execute("INSERT INTO setlists(id,name,modified) VALUES(?1,?2,?3)
                    ON CONFLICT(id) DO UPDATE SET name=excluded.name, modified=excluded.modified",
                   params![id, s.name, now()])?;
        tx.execute("DELETE FROM setlist_items WHERE setlist_id=?1", [&id])?;
        for (i, it) in s.items.iter().enumerate() {
            tx.execute("INSERT INTO setlist_items(setlist_id,position,song_id,version_id,block,note) VALUES(?1,?2,?3,?4,?5,?6)",
                       params![id, i as i64, it.song_id, it.version_id, it.block, it.note])?;
        }
        tx.commit()?;
        self.get_setlist(&id)?.ok_or_else(|| Error::Invalid("repertorio no guardado".into()))
    }

    pub fn get_setlist(&self, id: &str) -> Result<Option<Setlist>> {
        let head: Option<(String, String)> = self.db
            .query_row("SELECT name, modified FROM setlists WHERE id=?1", [id], |r| Ok((r.get(0)?, r.get(1)?)))
            .optional()?;
        let Some((name, modified)) = head else { return Ok(None) };
        let mut st = self.db.prepare(
            "SELECT song_id, version_id, block, note FROM setlist_items WHERE setlist_id=?1 ORDER BY position")?;
        let items = st.query_map([id], |r| Ok(SetlistItem {
            song_id: r.get(0)?, version_id: r.get(1)?, block: r.get(2)?, note: r.get(3)?,
        }))?.collect::<std::result::Result<Vec<_>, _>>()?;
        Ok(Some(Setlist { id: id.into(), name, items, modified_at: modified }))
    }

    pub fn list_setlists(&self) -> Result<Vec<Setlist>> {
        let ids: Vec<String> = self.db.prepare("SELECT id FROM setlists ORDER BY name COLLATE NOCASE")?
            .query_map([], |r| r.get(0))?.collect::<std::result::Result<_, _>>()?;
        Ok(ids.iter().filter_map(|i| self.get_setlist(i).ok().flatten()).collect())
    }

    pub fn duplicate_setlist(&mut self, id: &str, new_name: &str) -> Result<Setlist> {
        let mut s = self.get_setlist(id)?.ok_or_else(|| Error::Invalid("repertorio inexistente".into()))?;
        s.id = String::new();
        s.name = new_name.to_string();
        self.save_setlist(&s)
    }

    pub fn delete_setlist(&mut self, id: &str) -> Result<()> {
        self.db.execute("DELETE FROM setlist_items WHERE setlist_id=?1", [id])?;
        self.db.execute("DELETE FROM setlists WHERE id=?1", [id])?;
        Ok(())
    }
}

const SELECT: &str = "SELECT s.id,s.path,s.title,s.artist,s.genre,s.key,s.bpm,s.duration,s.tags,s.favorite,s.versions,s.modified,s.analysis,s.revision FROM songs s";

fn row_to_summary(r: &rusqlite::Row) -> rusqlite::Result<SongSummary> {
    let tags: String = r.get(8)?;
    Ok(SongSummary {
        id: r.get(0)?, path: r.get(1)?, title: r.get(2)?, artist: r.get(3)?, genre: r.get(4)?, key: r.get(5)?,
        bpm: r.get(6)?, duration_sec: r.get(7)?, tags: serde_json::from_str(&tags).unwrap_or_default(),
        favorite: r.get::<_, i64>(9)? != 0, versions: r.get(10)?, modified_at: r.get(11)?, analysis: r.get(12)?,
        sync_revision: r.get(13)?,
    })
}
