from kbls_engine.lyrics.transcribe import (
    LyricsResult, LyricWord, RawSegment, align_user_lyrics, segments_to_lines,
)


def _asr(words):
    segs = [RawSegment([LyricWord(w, t, t + 0.3, p) for w, t, p in words], -0.2, 0.01, 1.1)]
    return LyricsResult("es", 0.99, segments_to_lines(segs))


def test_low_probability_words_marked_not_removed():
    r = _asr([("hola", 1.0, 0.9), ("mmm", 1.4, 0.1), ("mundo", 1.8, 0.9)])
    words = r.lines[0].words
    assert [w.text for w in words] == ["hola", "mmm", "mundo"]
    assert [w.uncertain for w in words] == [False, True, False]


def test_hallucination_indicators_flag_line():
    segs = [RawSegment([LyricWord("gracias", 1, 1.3, 0.9)], -1.5, 0.7, 3.0)]
    assert segments_to_lines(segs)[0].uncertain


def test_lines_split_on_gaps():
    r = _asr([("uno", 0.0, 0.9), ("dos", 0.35, 0.9), ("tres", 2.0, 0.9)])
    assert [ln.text for ln in r.lines] == ["uno dos", "tres"]


def test_align_user_lyrics_with_accents_and_errors():
    asr = _asr([("cuando", 1.0, 0.9), ("la", 1.4, 0.9), ("noche", 1.8, 0.9), ("buelbe", 2.2, 0.4),
                ("a", 2.6, 0.9), ("despertar", 3.0, 0.9)])
    res = align_user_lyrics("Cuando la noche vuelve\na despertar", asr)
    l1, l2 = res.lines
    assert l1.words[0].start == 1.0 and l2.words[-1].start == 3.0
    assert l1.words[3].uncertain and 1.8 < l1.words[3].start < 2.6  # interpolada
    assert res.source == "user-aligned"


def test_user_lyrics_without_asr_stay_untimed():
    res = align_user_lyrics("[Verse]\nla la la", None)
    assert res.lines[0].start is None and res.lines[0].uncertain
