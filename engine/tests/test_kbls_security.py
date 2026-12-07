import json
import zipfile

import pytest

from kbls_engine.project import kbls
from kbls_engine.project.kbls import ProjectError, new_project


def _minimal():
    p = new_project("T")
    p["versions"] = [{"id": "v1", "name": "Original", "key": {"tonic": "C", "mode": "major"}, "bpm": 100,
                      "meter": [4, 4], "bars": [{"index": 0, "start": 0, "end": 2.4, "beats": 4}],
                      "chords": [{"id": "c1", "bar": 0, "beat": 1, "symbol": "C", "start": 0, "end": 2.4}],
                      "sections": [{"id": "s", "type": "verse", "startBar": 0, "endBar": 1, "lines": []}],
                      "lyrics": {"lines": []}, "annotations": []}]
    p["activeVersionId"] = "v1"
    return p


def _write_zip(path, entries):
    with zipfile.ZipFile(path, "w") as z:
        for n, d in entries.items():
            z.writestr(n, d)


def test_roundtrip(tmp_path):
    kbls.save(_minimal(), tmp_path / "a.kbls")
    assert kbls.load(tmp_path / "a.kbls")["metadata"]["title"] == "T"


def test_zip_slip_rejected(tmp_path):
    body = json.dumps(_minimal()).encode()
    _write_zip(tmp_path / "e.kbls", {"project.json": body, "manifest.json": "{}", "../evil.txt": "x"})
    with pytest.raises(ProjectError, match="insegura"):
        kbls.load(tmp_path / "e.kbls")


def test_tampered_hash_rejected(tmp_path):
    kbls.save(_minimal(), tmp_path / "a.kbls")
    with zipfile.ZipFile(tmp_path / "a.kbls") as z:
        man = z.read("manifest.json")
    p = _minimal()
    p["metadata"]["title"] = "hack"
    _write_zip(tmp_path / "b.kbls", {"project.json": json.dumps(p), "manifest.json": man})
    with pytest.raises(ProjectError, match="hash"):
        kbls.load(tmp_path / "b.kbls")


def test_not_a_zip(tmp_path):
    (tmp_path / "c.kbls").write_bytes(b"garbage")
    with pytest.raises(ProjectError):
        kbls.load(tmp_path / "c.kbls")


@pytest.mark.parametrize("mutate", [
    lambda p: p["versions"][0]["chords"][0].update(symbol="Hxyz"),
    lambda p: p["versions"][0].update(bpm=-5),
    lambda p: p["versions"][0]["sections"][0].update(endBar=99),
    lambda p: p["versions"][0]["sections"][0].update(type="<script>"),
    lambda p: p.update(schemaVersion=999),
    lambda p: p.update(activeVersionId="nope"),
])
def test_malformed_rejected(mutate):
    p = _minimal()
    mutate(p)
    with pytest.raises(ProjectError):
        kbls.validate_project(p)


def test_embedded_audio_and_atomic_save(tmp_path):
    audio = tmp_path / "song.wav"
    audio.write_bytes(b"RIFF....fake")
    kbls.save(_minimal(), tmp_path / "a.kbls", audio)
    out = tmp_path / "ext"
    out.mkdir()
    p = kbls.load(tmp_path / "a.kbls", extract_audio_to=out)
    assert (out / "song.wav").read_bytes() == b"RIFF....fake"
    assert p["source"]["localPath"].endswith("song.wav")
    assert not [f for f in tmp_path.iterdir() if f.name.startswith(".kbls_")]
