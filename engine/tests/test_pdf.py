import copy
import re

from kbls_engine.export.pdf import PdfOptions, song_pdf


def _pages(b: bytes) -> int:
    return len(re.findall(rb"/Type /Page\b", b))


def test_song_pdf(tmp_path, project_with_lyrics):
    out = tmp_path / "s.pdf"
    song_pdf([project_with_lyrics], out)
    b = out.read_bytes()
    assert b.startswith(b"%PDF") and _pages(b) >= 1
    assert b"/Outlines" in b


def test_setlist_pdf_order_toc_and_options(tmp_path, project_with_lyrics):
    a = project_with_lyrics
    b2 = copy.deepcopy(a)
    b2["id"] = "otra"
    b2["metadata"]["title"] = "Zeta"
    out = tmp_path / "set.pdf"
    song_pdf([b2, a], out, PdfOptions(theme="dark", columns=2, page_size="LETTER", transpose={"otra": 3}),
             setlist_name="Show", blocks=[("Tanda 1", 0), ("Tanda 2", 1)])
    data = out.read_bytes()
    assert _pages(data) >= 3  # portada + 2 canciones en páginas nuevas
    assert data.find(b"1. Zeta") < data.find(b"2. Prueba")  # orden idéntico al repertorio


def test_cli_export_setlist_versions_blocks(tmp_path, project_with_lyrics):
    import json

    from kbls_engine.cli import main
    from kbls_engine.export import text
    from kbls_engine.project import kbls

    a = copy.deepcopy(project_with_lyrics)
    a["metadata"]["title"] = "Primera"
    # versión adicional transportada +2 que el repertorio pide explícitamente
    v = text.get_version(a)
    nv = text.transposed_version(v, 2, "auto")
    nv.update(id="v_d", name="En D", readOnly=False, basedOn=v["id"])
    a["versions"].append(nv)
    b2 = copy.deepcopy(project_with_lyrics)
    b2["id"] = "otra"
    b2["metadata"]["title"] = "Segunda"
    pa, pb = tmp_path / "a.kbls", tmp_path / "b.kbls"
    kbls.save(a, pa)
    kbls.save(b2, pb)
    spec = tmp_path / "set.json"
    spec.write_text(json.dumps({"name": "Show sábado", "items": [
        {"path": str(pb), "block": "Tanda 1"},
        {"path": str(pa), "versionId": "v_d", "block": "Tanda 2"}]}), "utf-8")
    out = tmp_path / "set.pdf"
    assert main(["export-setlist", str(spec), "-o", str(out), "--theme", "dark", "--page-size", "letter"]) == 0
    data = out.read_bytes()
    assert _pages(data) >= 3
    assert data.find(b"1. Segunda") < data.find(b"2. Primera")
    # la canción "Primera" usa la versión en D: su metadato visible dice la tonalidad transportada
    from pypdf import PdfReader
    pages = [pg.extract_text() for pg in PdfReader(str(out)).pages]
    tail = next(t for t in pages if "Primera" in t and "Segunda" not in t)
    mode = {"major": "mayor", "minor": "menor"}
    want = f"{nv['key']['tonic']} {mode[nv['key']['mode']]}"
    orig = f"{v['key']['tonic']} {mode[v['key']['mode']]}"
    assert want != orig and want in tail and orig not in tail
    # el repertorio vacío es un error explícito, no un PDF vacío
    spec.write_text(json.dumps({"name": "x", "items": []}), "utf-8")
    assert main(["export-setlist", str(spec), "-o", str(tmp_path / "e.pdf")]) == 2
