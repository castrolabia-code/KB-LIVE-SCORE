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
