import numpy as np
import pytest

from kbls_engine.lyrics.transcribe import LyricsResult, LyricWord, RawSegment, segments_to_lines
from kbls_engine.testing.synth import pop_song


@pytest.fixture(scope="session")
def pop():
    return pop_song(100, seed=0)


class FakeTranscriber:
    """Simula un ASR: coloca palabras conocidas en tiempos dados (verdad de referencia)."""

    def __init__(self, phrases, language="es"):
        self.phrases = phrases  # [(t_inicio, dur_por_palabra, "texto", prob)]
        self.language = language

    def transcribe(self, audio_16k, language=None, progress=None):
        segs = []
        for t0, dw, text, prob in self.phrases:
            words = [LyricWord(w, t0 + i * dw, t0 + (i + 0.8) * dw, prob) for i, w in enumerate(text.split())]
            segs.append(RawSegment(words, -0.3, 0.05, 1.2))
        if progress:
            progress(1.0)
        return LyricsResult(self.language, 0.98, segments_to_lines(segs), "asr")


@pytest.fixture(scope="session")
def project_with_lyrics(pop, fake_lyrics):
    from kbls_engine.pipeline import AnalyzeOptions, CancelToken, analyze_signal
    from kbls_engine.project.kbls import new_project
    return analyze_signal(pop.y, pop.sr, new_project("Prueba"), AnalyzeOptions(transcriber=fake_lyrics),
                          lambda *a: None, CancelToken())


@pytest.fixture(scope="session")
def fake_lyrics(pop):
    bar = 2.4  # 100 BPM, 4/4
    # Estrofas desde compás 4 (t=9.6) y 20 (t=48.0); estribillos desde 12 (28.8) y 28 (67.2)
    ph = []
    for base in (9.6, 48.0):
        ph += [(base + 0.0, 0.45, "Cuando la noche vuelve a despertar", 0.9),
               (base + 2 * bar, 0.45, "y las estrellas nos invitan a soñar", 0.9),
               (base + 4 * bar, 0.45, "camino solo por la ciudad", 0.9),
               (base + 6 * bar, 0.45, "buscando algo que no está", 0.3)]
    for base in (28.8, 67.2):
        ph += [(base, 0.45, "Canta conmigo esta canción", 0.95),
               (base + 4 * bar, 0.45, "que la noche es para los dos", 0.95)]
    return FakeTranscriber(ph)


def np_close(a, b, tol):
    return np.all(np.abs(np.asarray(a) - np.asarray(b)) <= tol)
