"""Formato de proyecto portable ``.kbls`` (esquema v1).

Contenedor ZIP:
    manifest.json   -> {format, schemaVersion, entries: {nombre: sha256}}
    project.json    -> documento del proyecto (ver spec/kbls-format.md)
    audio/<archivo> -> opcional (audio original embebido)

La lectura valida rutas (sin "zip slip"), tamaños (anti zip-bomb), hashes y
estructura antes de devolver datos. Escritura atómica (archivo temporal +
reemplazo) para no corromper proyectos ante cortes.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from kbls_engine.chart.layout import symbol_is_valid

FORMAT = "kbls"
SCHEMA_VERSION = 1
MAX_PROJECT_JSON = 32 * 1024 * 1024
MAX_AUDIO = 400 * 1024 * 1024
MAX_ENTRIES = 16
SECTION_TYPES = {"intro", "verse", "prechorus", "chorus", "bridge", "interlude", "solo", "break", "outro",
                 "section", "tag", "coda"}


class ProjectError(ValueError):
    pass


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def new_project(title: str, artist: str = "") -> dict[str, Any]:
    return {
        "format": FORMAT, "schemaVersion": SCHEMA_VERSION, "id": str(uuid.uuid4()),
        "createdAt": now_iso(), "modifiedAt": now_iso(),
        "metadata": {"title": title, "artist": artist, "album": "", "genre": "", "tags": [], "favorite": False,
                     "durationSec": 0.0},
        "source": None, "analysis": None, "versions": [], "activeVersionId": None,
        "sync": {"revision": 1, "origin": "windows", "updatedAt": now_iso()},
    }


# --- Validación ------------------------------------------------------------

def _req(cond: bool, msg: str) -> None:
    if not cond:
        raise ProjectError(msg)


def _num(x, name):
    _req(isinstance(x, (int, float)) and not isinstance(x, bool) and x == x, f"{name}: número inválido")


def validate_project(p: Any) -> None:
    _req(isinstance(p, dict), "El proyecto debe ser un objeto")
    _req(p.get("format") == FORMAT, "No es un proyecto KB LIVE SCORE")
    sv = p.get("schemaVersion")
    _req(isinstance(sv, int), "schemaVersion ausente")
    _req(sv <= SCHEMA_VERSION, f"Proyecto creado con una versión más nueva (esquema {sv})")
    _req(isinstance(p.get("id"), str) and len(p["id"]) <= 64, "id inválido")
    md = p.get("metadata")
    _req(isinstance(md, dict) and isinstance(md.get("title"), str), "metadata.title requerido")
    _req(len(md["title"]) <= 500, "Título demasiado largo")
    vers = p.get("versions")
    _req(isinstance(vers, list) and len(vers) <= 200, "versions inválido")
    ids = set()
    for v in vers:
        _validate_version(v)
        _req(v["id"] not in ids, "id de versión duplicado")
        ids.add(v["id"])
    if vers:
        _req(p.get("activeVersionId") in ids, "activeVersionId no corresponde a ninguna versión")


def _validate_version(v: Any) -> None:
    _req(isinstance(v, dict) and isinstance(v.get("id"), str), "versión inválida")
    _req(isinstance(v.get("name"), str), "versión sin nombre")
    meter = v.get("meter")
    _req(isinstance(meter, list) and len(meter) == 2 and all(isinstance(x, int) and 1 <= x <= 32 for x in meter),
         "métrica inválida")
    _num(v.get("bpm"), "bpm")
    _req(0 < v["bpm"] < 400, "bpm fuera de rango")
    bars = v.get("bars")
    _req(isinstance(bars, list), "bars inválido")
    nb = len(bars)
    for b in bars:
        _num(b.get("start"), "bar.start")
        _num(b.get("end"), "bar.end")
        _req(isinstance(b.get("beats"), int) and 1 <= b["beats"] <= 32, "bar.beats inválido")
    chord_ids = set()
    for c in v.get("chords", []):
        _req(isinstance(c.get("symbol"), str) and symbol_is_valid(c["symbol"]), f"acorde inválido: {c.get('symbol')!r}")
        _req(isinstance(c.get("bar"), int) and 0 <= c["bar"] < max(nb, 1), "acorde fuera de compás")
        _num(c.get("beat"), "chord.beat")
        chord_ids.add(c.get("id"))
    for s in v.get("sections", []):
        _req(s.get("type") in SECTION_TYPES, f"tipo de sección inválido: {s.get('type')!r}")
        _req(isinstance(s.get("startBar"), int) and isinstance(s.get("endBar"), int)
             and 0 <= s["startBar"] < s["endBar"] <= nb, "rango de compases de sección inválido")
        for ln in s.get("lines", []):
            _req(ln.get("kind") in ("lyric", "bars", "note"), "línea inválida")
    lyr = v.get("lyrics", {})
    _req(isinstance(lyr, dict), "lyrics inválido")
    for ln in lyr.get("lines", []):
        _req(isinstance(ln.get("text"), str) and len(ln["text"]) <= 2000, "línea de letra inválida")
    for a in v.get("annotations", []):
        _req(isinstance(a.get("text"), str) and len(a["text"]) <= 5000, "anotación inválida")


# --- Lectura / escritura ---------------------------------------------------

def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def save(project: dict, path: str | Path, audio_path: str | Path | None = None) -> None:
    validate_project(project)
    project["modifiedAt"] = now_iso()
    body = json.dumps(project, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    entries = {"project.json": _sha(body)}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".kbls_", dir=str(path.parent))
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("project.json", body)
            if audio_path:
                ap = Path(audio_path)
                data = ap.read_bytes()
                name = "audio/" + _safe_name(ap.name)
                entries[name] = _sha(data)
                z.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_STORED)
            z.writestr("manifest.json", json.dumps({"format": FORMAT, "schemaVersion": SCHEMA_VERSION,
                                                    "entries": entries}))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _safe_name(name: str) -> str:
    keep = "".join(c for c in name if c.isalnum() or c in "._- ")
    return keep.strip(". ")[:120] or "audio"


def _check_member(name: str) -> None:
    p = PurePosixPath(name)
    _req(not p.is_absolute() and ".." not in p.parts and "\\" not in name and ":" not in name,
         f"Ruta insegura en el paquete: {name!r}")
    _req(name in ("project.json", "manifest.json") or (len(p.parts) == 2 and p.parts[0] == "audio"),
         f"Entrada no permitida: {name!r}")


def load(path: str | Path, extract_audio_to: str | Path | None = None) -> dict:
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise ProjectError("Archivo .kbls dañado o inválido") from e
    with z:
        infos = z.infolist()
        _req(len(infos) <= MAX_ENTRIES, "Demasiadas entradas en el paquete")
        for i in infos:
            _check_member(i.filename)
            lim = MAX_PROJECT_JSON if not i.filename.startswith("audio/") else MAX_AUDIO
            _req(i.file_size <= lim, f"Entrada demasiado grande: {i.filename}")
        names = {i.filename for i in infos}
        _req("project.json" in names and "manifest.json" in names, "Faltan project.json o manifest.json")
        manifest = json.loads(_read_limited(z, "manifest.json", 1 << 20))
        body = _read_limited(z, "project.json", MAX_PROJECT_JSON)
        entries = manifest.get("entries", {})
        _req(entries.get("project.json") == _sha(body), "project.json no coincide con su hash (archivo corrupto)")
        try:
            project = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise ProjectError("project.json mal formado") from e
        validate_project(project)
        if extract_audio_to:
            for n in names:
                if n.startswith("audio/"):
                    data = _read_limited(z, n, MAX_AUDIO)
                    _req(entries.get(n) == _sha(data), f"{n} corrupto")
                    out = Path(extract_audio_to) / _safe_name(PurePosixPath(n).name)
                    out.write_bytes(data)
                    if not isinstance(project.get("source"), dict):
                        project["source"] = {}
                    project["source"]["localPath"] = str(out)
        return project


def _read_limited(z: zipfile.ZipFile, name: str, limit: int) -> bytes:
    buf = io.BytesIO()
    with z.open(name) as f:
        while chunk := f.read(1 << 16):
            buf.write(chunk)
            _req(buf.tell() <= limit, f"{name} excede el tamaño permitido")
    return buf.getvalue()


def dumps_json(project: dict) -> str:
    validate_project(project)
    return json.dumps(project, ensure_ascii=False, indent=2)
