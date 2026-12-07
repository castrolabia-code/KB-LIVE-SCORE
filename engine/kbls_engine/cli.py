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
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main(argv=None) -> int:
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
    args = ap.parse_args(argv)

    if args.cmd == "analyze":
        return _analyze(args)
    return _export(args)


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
            out = Path(args.out_dir) / (Path(audio).stem + ".kbls")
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


def _export(args) -> int:
    from kbls_engine.export import text
    from kbls_engine.project import kbls
    proj = kbls.load(args.project)
    if args.transpose or args.prefer != "auto":
        v = text.get_version(proj)
        nv = text.transposed_version(v, args.transpose, args.prefer)
        nv["id"] = v["id"] + "_t"
        nv["name"] = f"{v['name']} ({nv['key']['tonic']})"
        nv["readOnly"] = False
        nv["basedOn"] = v["id"]
        proj["versions"].append(nv)
        proj["activeVersionId"] = nv["id"]
    out = Path(args.output)
    if args.format == "txt":
        out.write_text(text.to_text(proj, lang=args.lang), "utf-8")
    elif args.format == "chordpro":
        out.write_text(text.to_chordpro(proj, lang=args.lang), "utf-8")
    elif args.format == "json":
        out.write_text(kbls.dumps_json(proj), "utf-8")
    else:
        from kbls_engine.export.pdf import song_pdf
        song_pdf([proj], out, lang=args.lang)
    print(f"OK -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
