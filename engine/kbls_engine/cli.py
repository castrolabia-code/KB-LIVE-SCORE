"""CLI del motor. Usado por la aplicación Windows como proceso auxiliar.

Eventos de progreso en stdout como JSON por línea (``--jsonl``):
    {"event":"progress","stage":"harmony","progress":0.41}
    {"event":"done","output":"..."} | {"event":"error","message":"..."}
"""
from __future__ import annotations

import argparse
import json
import signal
import sys
from pathlib import Path


def _emit(obj):
    # JSON en ASCII puro (\uXXXX): llega intacto sea cual sea la codificación de la consola/tubería
    sys.stdout.write(json.dumps(obj, ensure_ascii=True) + "\n")
    sys.stdout.flush()


def _utf8_stdio() -> None:
    """Salida en UTF-8 aunque Python ignore PYTHONIOENCODING (p. ej. con -I en el motor empaquetado);
    en Windows la codificación por defecto de una tubería es la del sistema (cp1252)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv=None) -> int:
    _utf8_stdio()
    ap = argparse.ArgumentParser(prog="kbls-engine", description="KB LIVE SCORE — motor de análisis")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyze", help="Analizar audio y crear proyecto .kbls")
    a.add_argument("audio", nargs="+")
    a.add_argument("-o", "--out-dir", default=".")
    a.add_argument("--no-lyrics", action="store_true")
    a.add_argument("--whisper-model", help="Carpeta local de un modelo faster-whisper (CTranslate2)")
    a.add_argument("--language", choices=["es", "en"], default=None)
    a.add_argument("--lyrics-file", help="Letra provista por el usuario (texto)")
    a.add_argument("--meter", help="Forzar métrica, p. ej. 6/8")
    a.add_argument("--embed-audio", action="store_true")
    a.add_argument("--jsonl", action="store_true")
    e = sub.add_parser("export", help="Exportar un proyecto")
    e.add_argument("project")
    e.add_argument("--format", choices=["txt", "chordpro", "json", "pdf"], required=True)
    e.add_argument("-o", "--output", required=True)
    e.add_argument("--transpose", type=int, default=0)
    e.add_argument("--prefer", choices=["auto", "sharp", "flat"], default="auto")
    e.add_argument("--lang", choices=["es", "en"], default="es")
    _pdf_args(e)
    s = sub.add_parser("export-setlist", help="PDF de un repertorio completo (índice, marcadores, tandas)")
    s.add_argument("spec", help="JSON: {name, items:[{path, versionId?, transpose?, block?}]}")
    s.add_argument("-o", "--output", required=True)
    s.add_argument("--lang", choices=["es", "en"], default="es")
    _pdf_args(s)
    args = ap.parse_args(argv)

    if args.cmd == "analyze":
        return _analyze(args)
    if args.cmd == "export-setlist":
        return _export_setlist(args)
    return _export(args)


def _pdf_args(p) -> None:
    p.add_argument("--theme", choices=["light", "dark"], default="light")
    p.add_argument("--page-size", choices=["A4", "letter"], default="A4")
    p.add_argument("--columns", type=int, choices=[1, 2], default=1)
    p.add_argument("--font-size", type=float, default=13)


def _pdf_options(args):
    from kbls_engine.export.pdf import PdfOptions
    from reportlab.lib.pagesizes import A4, letter
    return PdfOptions(page_size=A4 if args.page_size == "A4" else letter, theme=args.theme, columns=args.columns,
                      lyric_size=args.font_size, chord_size=args.font_size, lang=args.lang)


def _with_version(proj: dict, version_id: str | None, semis: int, prefer: str = "auto") -> dict:
    """Activa la versión pedida (si existe) y, si se pide, agrega una versión transportada."""
    from kbls_engine.export import text
    if version_id and any(v["id"] == version_id for v in proj["versions"]):
        proj["activeVersionId"] = version_id
    if semis or prefer != "auto":
        v = text.get_version(proj)
        nv = text.transposed_version(v, semis, prefer)
        nv["id"] = v["id"] + "_t"
        nv["name"] = f"{v['name']} ({nv['key']['tonic']})"
        nv["readOnly"] = False
        nv["basedOn"] = v["id"]
        proj["versions"].append(nv)
        proj["activeVersionId"] = nv["id"]
    return proj


def _export_setlist(args) -> int:
    from kbls_engine.export.pdf import song_pdf
    from kbls_engine.project import kbls
    spec = json.loads(Path(args.spec).read_text("utf-8"))
    items = spec.get("items") or []
    if not items:
        print("El repertorio está vacío", file=sys.stderr)
        return 2
    projects, blocks = [], []
    for i, it in enumerate(items):
        proj = _with_version(kbls.load(it["path"]), it.get("versionId"), int(it.get("transpose") or 0))
        if it.get("block"):
            blocks.append((str(it["block"]), i))
        projects.append(proj)
    out = Path(args.output)
    song_pdf(projects, out, _pdf_options(args), setlist_name=str(spec.get("name") or "Repertorio"), blocks=blocks)
    print(f"OK -> {out}")
    return 0


def _analyze(args) -> int:
    from kbls_engine.pipeline import AnalyzeOptions, CancelToken, Cancelled, analyze_file
    from kbls_engine.project import kbls

    token = CancelToken()
    signal.signal(signal.SIGINT, lambda *_: token.cancel())
    transcriber = None
    if not args.no_lyrics and args.whisper_model:
        from kbls_engine.lyrics.transcribe import FasterWhisperTranscriber
        transcriber = FasterWhisperTranscriber(args.whisper_model)
    meter = tuple(int(x) for x in args.meter.split("/")) if args.meter else None
    user_lyrics = Path(args.lyrics_file).read_text("utf-8") if args.lyrics_file else None
    failures = 0
    for i, audio in enumerate(args.audio):
        def prog(stage, p, i=i):
            if args.jsonl:
                _emit({"event": "progress", "file": audio, "index": i, "stage": stage, "progress": round(p, 3)})
        try:
            opts = AnalyzeOptions(lyrics=not args.no_lyrics, language=args.language, user_lyrics=user_lyrics,
                                  meter_hint=meter, transcriber=transcriber)
            proj = analyze_file(audio, opts, prog, token)
            out = _unique_path(Path(args.out_dir), Path(audio).stem)
            kbls.save(proj, out, audio if args.embed_audio else None)
            if args.jsonl:
                _emit({"event": "done", "file": audio, "output": str(out)})
            else:
                print(f"OK  {audio} -> {out}")
        except Cancelled:
            _emit({"event": "cancelled", "file": audio}) if args.jsonl else print("Cancelado")
            return 130
        except Exception as ex:  # noqa: BLE001 - se informa y se continúa con el lote
            failures += 1
            if args.jsonl:
                _emit({"event": "error", "file": audio, "message": str(ex)})
            else:
                print(f"ERROR {audio}: {ex}", file=sys.stderr)
    return 1 if failures else 0


def _unique_path(folder: Path, stem: str) -> Path:
    """No sobrescribe proyectos existentes (p. ej. ya editados): agrega " (2)", " (3)"…"""
    out = folder / f"{stem}.kbls"
    n = 2
    while out.exists():
        out = folder / f"{stem} ({n}).kbls"
        n += 1
    return out


def _export(args) -> int:
    from kbls_engine.export import text
    from kbls_engine.project import kbls
    proj = _with_version(kbls.load(args.project), None, args.transpose, args.prefer)
    out = Path(args.output)
    if args.format == "txt":
        out.write_text(text.to_text(proj, lang=args.lang), "utf-8")
    elif args.format == "chordpro":
        out.write_text(text.to_chordpro(proj, lang=args.lang), "utf-8")
    elif args.format == "json":
        out.write_text(kbls.dumps_json(proj), "utf-8")
    else:
        from kbls_engine.export.pdf import song_pdf
        song_pdf([proj], out, _pdf_options(args))
    print(f"OK -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
