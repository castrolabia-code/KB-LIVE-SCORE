"""Importación y decodificación de audio.

El audio original nunca se modifica: se lee y se decodifica a memoria
(mono float32) para el análisis. Se usa FFmpeg (ejecutable externo, build LGPL
en la distribución Windows) y, si no está disponible, ``soundfile`` para los
formatos que libsndfile soporta (WAV, FLAC, OGG, AIFF).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SUPPORTED_EXTENSIONS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".oga", ".aiff", ".aif"}
_SOUNDFILE_EXT = {".wav", ".flac", ".ogg", ".oga", ".aiff", ".aif"}
ANALYSIS_SR = 22050


class AudioImportError(RuntimeError):
    pass


@dataclass
class AudioInfo:
    path: str
    file_name: str
    size_bytes: int
    sha256: str
    duration_sec: float
    sample_rate: int | None
    channels: int | None
    codec: str | None
    tags: dict[str, str] = field(default_factory=dict)

    @property
    def title(self) -> str:
        return self.tags.get("title") or Path(self.file_name).stem

    @property
    def artist(self) -> str:
        return self.tags.get("artist", "")


def find_ffmpeg(name: str = "ffmpeg") -> str | None:
    env = os.environ.get("KBLS_FFMPEG_DIR")
    if env:
        cand = Path(env) / (name + (".exe" if os.name == "nt" else ""))
        if cand.exists():
            return str(cand)
    return shutil.which(name)


def file_sha256(path: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def _check_path(path: str | Path) -> Path:
    p = Path(path)
    if not p.is_file():
        raise AudioImportError(f"No existe el archivo: {p}")
    if p.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise AudioImportError(f"Formato no soportado: {p.suffix}")
    return p


def probe(path: str | Path) -> AudioInfo:
    p = _check_path(path)
    ffprobe = find_ffmpeg("ffprobe")
    tags: dict[str, str] = {}
    duration = 0.0
    sr = ch = None
    codec = None
    if ffprobe:
        r = subprocess.run(
            [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
             "-select_streams", "a:0", str(p)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if r.returncode != 0:
            raise AudioImportError(f"Archivo de audio ilegible: {r.stderr.strip()[:300]}")
        info = json.loads(r.stdout or "{}")
        streams = info.get("streams") or []
        if not streams:
            raise AudioImportError("El archivo no contiene pistas de audio")
        st = streams[0]
        fmt = info.get("format", {})
        duration = float(st.get("duration") or fmt.get("duration") or 0.0)
        sr = int(st["sample_rate"]) if st.get("sample_rate") else None
        ch = st.get("channels")
        codec = st.get("codec_name")
        for src in (fmt.get("tags") or {}, st.get("tags") or {}):
            for k, v in src.items():
                tags.setdefault(k.lower(), str(v))
    elif p.suffix.lower() in _SOUNDFILE_EXT:
        import soundfile as sf
        try:
            i = sf.info(str(p))
        except Exception as e:  # noqa: BLE001
            raise AudioImportError(f"Archivo de audio ilegible: {e}") from e
        duration, sr, ch, codec = i.duration, i.samplerate, i.channels, i.subtype
    else:
        raise AudioImportError("FFmpeg no está instalado y es necesario para este formato")
    return AudioInfo(str(p), p.name, p.stat().st_size, file_sha256(p), duration, sr, ch, codec, tags)


def load_audio(path: str | Path, sr: int = ANALYSIS_SR) -> np.ndarray:
    """Decodifica a mono float32 en ``sr`` Hz. No escribe nada en disco."""
    p = _check_path(path)
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        cmd = [ffmpeg, "-nostdin", "-v", "error", "-i", str(p), "-vn", "-ac", "1", "-ar", str(sr),
               "-f", "f32le", "-acodec", "pcm_f32le", "pipe:1"]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode != 0:
            raise AudioImportError("Error al decodificar: " + r.stderr.decode("utf-8", "replace")[:300])
        y = np.frombuffer(r.stdout, dtype="<f4").astype(np.float32)
    elif p.suffix.lower() in _SOUNDFILE_EXT:
        import soundfile as sf
        import librosa
        data, file_sr = sf.read(str(p), dtype="float32", always_2d=True)
        y = data.mean(axis=1)
        if file_sr != sr:
            y = librosa.resample(y, orig_sr=file_sr, target_sr=sr).astype(np.float32)
    else:
        raise AudioImportError("FFmpeg no está instalado y es necesario para este formato")
    if y.size < sr // 2:
        raise AudioImportError("Audio demasiado corto o vacío")
    if not np.all(np.isfinite(y)):
        y = np.nan_to_num(y)
    return y
