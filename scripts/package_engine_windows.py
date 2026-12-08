"""Empaqueta el motor kbls-engine para el instalador de Windows (se ejecuta en CI, windows-latest).

Resultado en ``desktop/engine-dist/`` (la app lo instala como ``<recursos>/engine``):

    python/    Python embebible oficial (licencia PSF) + dependencias en Lib/site-packages
    ffmpeg/    ffmpeg.exe y ffprobe.exe, compilación **LGPL** (se rechaza si declara --enable-gpl)
    LICENSES-engine.txt   licencia de cada paquete incluido

Al final ejecuta una prueba de humo con el motor empaquetado (no con el Python del sistema):
análisis de audio sintético + exportación PDF. Cualquier fallo detiene el proceso.

Uso:  python scripts/package_engine_windows.py   (con GITHUB_TOKEN para consultar la API de GitHub)
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "desktop" / "engine-dist"
FFMPEG_REPO = "BtbN/FFmpeg-Builds"  # compilaciones automáticas; variante "lgpl" sin componentes GPL
FFMPEG_VERSION = re.compile(r"ffmpeg-n(\d+)\.(\d+)")


def log(msg: str) -> None:
    print(f"[empaquetado] {msg}", flush=True)


def fetch(url: str, token: str | None = None) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "kbls-packager"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    log(" ".join(str(c) for c in cmd))
    return subprocess.run(cmd, check=True, text=True, capture_output=kw.pop("capture", False), **kw)


def python_embed(manifest: dict) -> Path:
    v = sys.version_info
    ver = f"{v.major}.{v.minor}.{v.micro}"
    url = f"https://www.python.org/ftp/python/{ver}/python-{ver}-embed-amd64.zip"
    data = fetch(url)
    manifest["python"] = {"version": ver, "url": url, "sha256": hashlib.sha256(data).hexdigest()}
    dest = OUT / "python"
    zipfile.ZipFile(io.BytesIO(data)).extractall(dest)
    # Habilitar site-packages en el intérprete embebible
    pth = next(dest.glob("python*._pth"))
    lines = [ln for ln in pth.read_text().splitlines() if ln.strip() and ln.strip() != "#import site"]
    lines += ["Lib\\site-packages", "import site"]
    pth.write_text("\n".join(lines) + "\n")
    log(f"Python embebible {ver} -> {dest}")
    return dest / "python.exe"


def install_engine(manifest: dict) -> None:
    site = OUT / "python" / "Lib" / "site-packages"
    site.mkdir(parents=True, exist_ok=True)
    # Mismo Python (versión y ABI) que el embebible → ruedas compatibles.
    run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "--prefer-binary", "--target", str(site),
         f"{ROOT / 'engine'}[pdf]"])
    # Reducir tamaño: pruebas internas de las bibliotecas y cachés de compilación
    removed = 0
    for pat in ("*/tests", "*/*/tests", "**/__pycache__"):
        for p in site.glob(pat):
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
                removed += 1
    manifest["prunedDirs"] = removed


def ffmpeg(manifest: dict, token: str | None) -> None:
    rel = json.loads(fetch(f"https://api.github.com/repos/{FFMPEG_REPO}/releases/latest", token))
    names = [a["name"] for a in rel["assets"]]
    # estática (no "shared"), win64, variante lgpl; preferir una versión numerada sobre "master"
    assets = [a for a in rel["assets"] if "win64-lgpl" in a["name"] and a["name"].endswith(".zip")
              and "shared" not in a["name"]]
    if not assets:
        raise SystemExit("No hay compilación LGPL win64 de FFmpeg. Disponibles: " + ", ".join(names))

    def rank(a):
        m = FFMPEG_VERSION.search(a["name"])
        return (1, int(m.group(1)), int(m.group(2))) if m else (0, 0, 0)
    asset = max(assets, key=rank)
    log("Compilaciones LGPL win64 disponibles: " + ", ".join(a["name"] for a in assets))
    data = fetch(asset["browser_download_url"], token)
    manifest["ffmpeg"] = {"asset": asset["name"], "release": rel["tag_name"], "repo": FFMPEG_REPO,
                          "sha256": hashlib.sha256(data).hexdigest()}
    dest = OUT / "ffmpeg"
    dest.mkdir(parents=True, exist_ok=True)
    z = zipfile.ZipFile(io.BytesIO(data))
    for n in z.namelist():
        base = n.rsplit("/", 1)[-1]
        is_bin = base in ("ffmpeg.exe", "ffprobe.exe") and "/bin/" in n
        if is_bin or base == "LICENSE.txt":
            (dest / base).write_bytes(z.read(n))
    for exe in ("ffmpeg.exe", "ffprobe.exe"):
        if not (dest / exe).exists():
            raise SystemExit(f"Falta {exe} en {asset['name']}")
    conf = run([str(dest / "ffmpeg.exe"), "-hide_banner", "-version"], capture=True).stdout
    if "--enable-gpl" in conf or "--enable-nonfree" in conf:
        raise SystemExit("La compilación de FFmpeg incluye componentes GPL/nonfree: rechazada")
    manifest["ffmpeg"]["configuration"] = next((ln for ln in conf.splitlines() if ln.startswith("configuration:")), "")
    (dest / "SOURCE.txt").write_text(
        "FFmpeg se distribuye bajo LGPL-2.1-or-later como ejecutable separado (no enlazado a la app).\n"
        f"Compilación: {asset['name']} ({FFMPEG_REPO}, release {rel['tag_name']}).\n"
        f"Código fuente y scripts de compilación: https://github.com/{FFMPEG_REPO} y https://ffmpeg.org/download.html\n",
        "utf-8")
    log(f"FFmpeg {asset['name']} (LGPL verificado)")


def licenses(py: Path, manifest: dict) -> None:
    # Verificación con el intérprete EMPAQUETADO (lo que realmente se distribuye)
    run([str(py), "-I", str(ROOT / "scripts" / "check_licenses.py")])
    out = run([str(py), "-I", "-c",
               "import importlib.metadata as m\n"
               "for d in sorted(m.distributions(), key=lambda d: d.metadata['Name'].lower()):\n"
               "  md=d.metadata; lic=md.get('License-Expression') or (md.get('License') or '').split('\\n')[0][:120]\n"
               "  cls=[c.split('::')[-1].strip() for c in (md.get_all('Classifier') or []) if c.startswith('License')]\n"
               "  print(f\"{md['Name']} {md['Version']}: {lic or ', '.join(cls) or 'ver paquete'}\")"],
              capture=True).stdout
    (OUT / "LICENSES-engine.txt").write_text(
        "Componentes de terceros incluidos en el motor de KB LIVE SCORE\n\n"
        f"Python {manifest['python']['version']} (PSF License, ver python/LICENSE.txt)\n"
        f"FFmpeg ({manifest['ffmpeg']['asset']}): LGPL-2.1-or-later, ver ffmpeg/LICENSE.txt y ffmpeg/SOURCE.txt\n\n"
        "Paquetes Python:\n" + out, "utf-8")


def smoke_test(py: Path) -> None:
    tmp = OUT.parent / "engine-smoke"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env["KBLS_FFMPEG_DIR"] = str(OUT / "ffmpeg")
    env["NUMBA_CACHE_DIR"] = str(tmp / "numba")
    env["PATH"] = r"C:\Windows\System32;C:\Windows"  # sin el Python ni el FFmpeg del sistema
    wav = tmp / "Café ñandú.wav"  # nombre con acentos: caso real que falló en Windows
    run([str(py), "-I", "-c",
         "import sys, soundfile as sf\nfrom kbls_engine.testing.synth import pop_song\n"
         "s = pop_song(100, seed=1)\nsf.write(sys.argv[1], s.y, s.sr)", str(wav)], env=env)
    mp3 = tmp / "Café ñandú.mp3"  # también se prueba la decodificación por FFmpeg empaquetado
    run([str(OUT / "ffmpeg" / "ffmpeg.exe"), "-hide_banner", "-loglevel", "error", "-i", str(wav), str(mp3)], env=env)
    # Igual que la app: -I -X utf8, progreso JSONL; la salida debe ser UTF-8 válido
    r = subprocess.run([str(py), "-I", "-X", "utf8", "-m", "kbls_engine.cli", "analyze", str(mp3), "-o", str(tmp),
                        "--no-lyrics", "--jsonl"], env=env, capture_output=True)
    if r.returncode != 0:
        raise SystemExit("Prueba de humo: análisis falló:\n" + r.stderr.decode("utf-8", "replace")[-2000:])
    events = [json.loads(ln) for ln in r.stdout.decode("utf-8").splitlines() if ln.startswith("{")]
    if not any(e["event"] == "done" for e in events):
        raise SystemExit(f"Prueba de humo: sin evento 'done': {events[-3:]}")
    proj = tmp / "Café ñandú.kbls"
    check = run([str(py), "-I", "-c",
                 "import sys\nfrom kbls_engine.project import kbls\np = kbls.load(sys.argv[1])\n"
                 "print(p['analysis']['tempo']['bpm'], p['source']['codec'])", str(proj)], env=env, capture=True).stdout
    bpm, codec = check.split()
    if abs(float(bpm) - 100) > 1.5 or codec != "mp3":
        raise SystemExit(f"Prueba de humo: resultado inesperado bpm={bpm} codec={codec}")
    run([str(py), "-I", "-m", "kbls_engine.cli", "export", str(proj), "--format", "pdf", "-o", str(tmp / "p.pdf")],
        env=env)
    if not (tmp / "p.pdf").read_bytes().startswith(b"%PDF"):
        raise SystemExit("Prueba de humo: PDF inválido")
    log(f"Prueba de humo OK (bpm={bpm}, decodificación {codec} con FFmpeg empaquetado, PDF generado)")
    shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    if os.name != "nt":
        raise SystemExit("Este empaquetado es para Windows (Python embebible win-amd64)")
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    token = os.environ.get("GITHUB_TOKEN")
    manifest: dict = {}
    py = python_embed(manifest)
    install_engine(manifest)
    ffmpeg(manifest, token)
    licenses(py, manifest)
    smoke_test(py)
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    manifest["sizeMB"] = round(size / 2**20, 1)
    (OUT / "engine-manifest.json").write_text(json.dumps(manifest, indent=2), "utf-8")
    log(f"Listo: {OUT} ({manifest['sizeMB']} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
