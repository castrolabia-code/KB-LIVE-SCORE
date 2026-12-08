import json

import pytest

from kbls_engine.export.text import to_chordpro, to_text, transposed_version
from kbls_engine.pipeline import AnalyzeOptions, CancelToken, Cancelled, analyze_file
from kbls_engine.project import kbls


def test_project_valid_and_complete(project_with_lyrics):
    p = project_with_lyrics
    kbls.validate_project(p)
    v = p["versions"][0]
    assert v["key"] == {"tonic": "C", "mode": "major"}
    assert v["meter"] == [4, 4] and abs(v["bpm"] - 100) < 1
    types = [s["type"] for s in v["sections"]]
    assert types == ["intro", "verse", "chorus", "verse", "chorus", "outro"]
    # sección instrumental representada por compases (no se omite)
    assert all(ln["kind"] == "bars" for ln in v["sections"][0]["lines"])
    for c in v["chords"]:
        assert {"start", "end", "bar", "beat", "durBeats", "confidence"} <= set(c)


def test_text_chart_places_chords_over_words(project_with_lyrics):
    txt = to_text(project_with_lyrics)
    lines = txt.splitlines()
    i = lines.index("Cuando la noche vuelve a despertar")
    assert lines[i - 1].startswith("Am") and lines[i - 1].rstrip().endswith("F")
    assert lines[i - 1].index("F") == lines[i].index("despertar")
    assert "INTRODUCCIÓN — 4 COMPASES" in txt and "| Am7 | % | Dm7 | % |" in txt
    assert "(?)" in txt  # línea dudosa marcada, no inventada


def test_no_chord_lost_in_layout(project_with_lyrics):
    v = project_with_lyrics["versions"][0]
    shown = set()
    for s in v["sections"]:
        for ln in s["lines"]:
            if ln["kind"] == "lyric":
                shown |= {a["chordId"] for a in ln["chords"]}
    bar_rows = {c["bar"] for s in v["sections"] for ln in s["lines"] if ln["kind"] == "bars" for c in ln["bars"]}
    for c in v["chords"]:
        if c["symbol"] == "N.C.":
            continue
        assert c["id"] in shown or c["bar"] in bar_rows, c


def test_chordpro_and_transpose(project_with_lyrics):
    cp = to_chordpro(project_with_lyrics)
    assert "{key: C}" in cp and "[Am]Cuando" in cp
    v = project_with_lyrics["versions"][0]
    t = transposed_version(v, 2)
    assert t["key"]["tonic"] == "D"
    assert {c["symbol"] for c in t["chords"]} >= {"Bm", "G", "D", "A", "F#7"}
    assert v["key"]["tonic"] == "C"  # la original no cambia


def test_roundtrip_kbls(tmp_path, project_with_lyrics):
    out = tmp_path / "x.kbls"
    kbls.save(project_with_lyrics, out)
    back = kbls.load(out)
    assert back["versions"][0]["chords"] == project_with_lyrics["versions"][0]["chords"]
    assert json.loads(kbls.dumps_json(back))["id"] == project_with_lyrics["id"]


def test_analyze_file_wav_and_cancel(tmp_path, pop):
    import soundfile as sf
    wav = tmp_path / "song.wav"
    sf.write(wav, pop.y, pop.sr)
    stages = []
    p = analyze_file(wav, AnalyzeOptions(lyrics=False), lambda st, f: stages.append((st, f)))
    assert p["source"]["fileName"] == "song.wav" and len(p["source"]["sha256"]) == 64
    prog = [f for _, f in stages]
    assert prog == sorted(prog) and prog[-1] == 1.0
    tok = CancelToken()
    tok.cancel()
    with pytest.raises(Cancelled):
        analyze_file(wav, AnalyzeOptions(lyrics=False), cancel=tok)


def test_cli_reports_missing_lyrics_model_and_never_overwrites(tmp_path, pop, capsys):
    import soundfile as sf

    from kbls_engine.cli import main
    wav = tmp_path / "song.wav"
    sf.write(wav, pop.y, pop.sr)
    out = tmp_path / "lib"
    out.mkdir()
    # Se pide letra (por defecto) sin modelo instalado: el proyecto lo declara, no inventa texto.
    assert main(["analyze", str(wav), "-o", str(out), "--jsonl"]) == 0
    assert main(["analyze", str(wav), "-o", str(out), "--jsonl", "--no-lyrics"]) == 0
    events = [json.loads(ln) for ln in capsys.readouterr().out.splitlines() if ln.startswith("{")]
    done = [e["output"] for e in events if e["event"] == "done"]
    assert len(done) == 2 and done[0] != done[1]  # segundo análisis no pisa el primero
    p1, p2 = kbls.load(done[0]), kbls.load(done[1])
    assert p1["analysis"]["warnings"] == ["lyrics_model_missing"]
    assert p1["analysis"]["lyrics"]["source"] == "none"
    assert p2["analysis"]["warnings"] == []


def test_cli_jsonl_non_ascii_filename_with_legacy_stdout_encoding(tmp_path, pop):
    """Regresión Windows: con -I se ignora PYTHONIOENCODING y la tubería usa cp1252. El progreso
    debe salir en ASCII/UTF-8 válido para un archivo con acentos ("Café")."""
    import os
    import subprocess
    import sys

    import soundfile as sf
    wav = tmp_path / "Café ñandú.wav"
    sf.write(wav, pop.y[: pop.sr * 20], pop.sr)
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}  # codificación heredada de Windows
    r = subprocess.run([sys.executable, "-m", "kbls_engine.cli", "analyze", str(wav), "-o", str(tmp_path),
                        "--jsonl", "--no-lyrics"], capture_output=True, env=env, timeout=300)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    text = r.stdout.decode("utf-8")  # falla si hay bytes que no son UTF-8
    events = [json.loads(ln) for ln in text.splitlines() if ln.startswith("{")]
    assert all(ln.isascii() for ln in text.splitlines())
    done = [e for e in events if e["event"] == "done"]
    assert done and done[0]["file"].endswith("Café ñandú.wav")
