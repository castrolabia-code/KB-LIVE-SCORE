"""Transcripción local de letras (voz cantada) y alineación de letras del usuario.

Motor: faster-whisper (MIT) + CTranslate2 (MIT), modelos Whisper (MIT).
Los modelos se cargan desde una carpeta local (descarga única en la
instalación); nunca se consultan servicios externos durante el análisis.

Política anti-invención: las palabras de baja probabilidad y los segmentos
con indicadores de alucinación se marcan ``uncertain``; nunca se completan
huecos con texto que el modelo no reconoció.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Iterable, Protocol

import numpy as np

WORD_PROB_MIN = 0.45
LINE_GAP_SEC = 0.6
MAX_WORDS_PER_LINE = 10


@dataclass
class LyricWord:
    text: str
    start: float | None
    end: float | None
    probability: float = 1.0
    uncertain: bool = False


@dataclass
class LyricLine:
    words: list[LyricWord]
    uncertain: bool = False

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words).strip()

    @property
    def start(self) -> float | None:
        return next((w.start for w in self.words if w.start is not None), None)

    @property
    def end(self) -> float | None:
        return next((w.end for w in reversed(self.words) if w.end is not None), None)


@dataclass
class LyricsResult:
    language: str | None
    language_probability: float
    lines: list[LyricLine] = field(default_factory=list)
    source: str = "asr"  # "asr" | "user" | "user-aligned"


class Transcriber(Protocol):
    def transcribe(self, audio_16k: np.ndarray, language: str | None,
                   progress: Callable[[float], None] | None = None) -> LyricsResult: ...


@dataclass
class RawSegment:
    words: list[LyricWord]
    avg_logprob: float
    no_speech_prob: float
    compression_ratio: float


def segments_to_lines(segments: Iterable[RawSegment]) -> list[LyricLine]:
    lines: list[LyricLine] = []
    for seg in segments:
        bad = seg.avg_logprob < -1.0 or seg.no_speech_prob > 0.6 or seg.compression_ratio > 2.4
        cur: list[LyricWord] = []
        for w in seg.words:
            w.uncertain = w.uncertain or w.probability < WORD_PROB_MIN or bad
            gap = (w.start - cur[-1].end) if cur and w.start is not None and cur[-1].end is not None else 0.0
            if cur and (gap > LINE_GAP_SEC or len(cur) >= MAX_WORDS_PER_LINE):
                lines.append(LyricLine(cur, bad))
                cur = []
            cur.append(w)
            if re.search(r"[.!?;]$", w.text) and len(cur) >= 3:
                lines.append(LyricLine(cur, bad))
                cur = []
        if cur:
            lines.append(LyricLine(cur, bad))
    for ln in lines:
        if ln.words and sum(w.uncertain for w in ln.words) / len(ln.words) > 0.5:
            ln.uncertain = True
    return lines


class FasterWhisperTranscriber:
    """Adaptador para faster-whisper. ``model_path``: carpeta local del modelo CTranslate2."""

    def __init__(self, model_path: str, cpu_threads: int = 0, compute_type: str = "int8"):
        from faster_whisper import WhisperModel  # import diferido: solo si se usa
        self.model = WhisperModel(model_path, device="cpu", compute_type=compute_type,
                                  cpu_threads=cpu_threads, local_files_only=True)

    def transcribe(self, audio_16k: np.ndarray, language: str | None = None,
                   progress: Callable[[float], None] | None = None) -> LyricsResult:
        segments, info = self.model.transcribe(
            audio_16k.astype(np.float32), language=language, word_timestamps=True, vad_filter=True,
            beam_size=5, condition_on_previous_text=False, hallucination_silence_threshold=2.0,
        )
        raw: list[RawSegment] = []
        total = max(info.duration, 1e-6)
        for s in segments:
            words = [LyricWord(w.word.strip(), float(w.start), float(w.end), float(w.probability))
                     for w in (s.words or []) if w.word.strip()]
            raw.append(RawSegment(words, s.avg_logprob, s.no_speech_prob, s.compression_ratio))
            if progress:
                progress(min(1.0, s.end / total))
        return LyricsResult(info.language, float(info.language_probability), segments_to_lines(raw), "asr")


# --- Alineación de letras provistas por el usuario -------------------------

def _norm(tok: str) -> str:
    t = unicodedata.normalize("NFKD", tok.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^\w']", "", t)


def align_user_lyrics(text: str, asr: LyricsResult | None) -> LyricsResult:
    """Asigna tiempos a una letra conocida usando las palabras reconocidas.

    Palabras coincidentes toman el tiempo del ASR; las no coincidentes se
    interpolan entre vecinas y se marcan ``uncertain``. Sin ASR, la letra
    queda sin tiempos (el usuario la ubica en el editor).
    """
    user_lines = [ln.strip() for ln in text.splitlines()]
    user_lines = [ln for ln in user_lines if ln and not re.fullmatch(r"\[.*\]", ln)]
    lines = [LyricLine([LyricWord(t, None, None) for t in ln.split()]) for ln in user_lines]
    if asr is None or not asr.lines:
        for ln in lines:
            ln.uncertain = True
        return LyricsResult(asr.language if asr else None, 0.0, lines, "user")
    flat_user = [w for ln in lines for w in ln.words]
    flat_asr = [w for ln in asr.lines for w in ln.words if w.start is not None]
    sm = difflib.SequenceMatcher(a=[_norm(w.text) for w in flat_user], b=[_norm(w.text) for w in flat_asr],
                                 autojunk=False)
    matched = [False] * len(flat_user)
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            u, a = flat_user[blk.a + k], flat_asr[blk.b + k]
            u.start, u.end, u.probability = a.start, a.end, a.probability
            matched[blk.a + k] = True
    # Interpolación de no coincidentes
    idx = [i for i, m in enumerate(matched) if m]
    for i, w in enumerate(flat_user):
        if matched[i]:
            continue
        w.uncertain = True
        prev = max((j for j in idx if j < i), default=None)
        nxt = min((j for j in idx if j > i), default=None)
        if prev is not None and nxt is not None:
            t0, t1 = flat_user[prev].end, flat_user[nxt].start
            frac = (i - prev) / (nxt - prev)
            w.start = t0 + frac * (t1 - t0)
            w.end = w.start + max(0.05, (t1 - t0) / (nxt - prev) * 0.9)
    for ln in lines:
        ok = sum(1 for w in ln.words if not w.uncertain)
        ln.uncertain = ok < 0.4 * max(1, len(ln.words))
    return LyricsResult(asr.language, asr.language_probability, lines, "user-aligned")
