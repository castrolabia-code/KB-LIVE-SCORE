"""Cifrado americano: parseo, notación canónica, transporte y enarmonía.

Este módulo es la referencia de comportamiento del transporte. Las
implementaciones de TypeScript (Windows) y Kotlin (Android) deben pasar los
mismos casos definidos en ``spec/fixtures/transpose_cases.json``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
_LETTER_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

# Tonalidades cuya armadura usa bemoles (tónica escrita como pitch class).
_FLAT_MAJOR = {5, 10, 3, 8, 1}  # F Bb Eb Ab Db
_FLAT_MINOR = {2, 7, 0, 5, 10, 3}  # Dm Gm Cm Fm Bbm Ebm
# Gb mayor / F# mayor: se escribe F# por defecto (6 sostenidos) salvo preferencia.

# Sufijos canónicos -> intervalos en semitonos desde la fundamental.
QUALITIES: dict[str, tuple[int, ...]] = {
    "": (0, 4, 7),
    "m": (0, 3, 7),
    "dim": (0, 3, 6),
    "aug": (0, 4, 8),
    "sus2": (0, 2, 7),
    "sus4": (0, 5, 7),
    "5": (0, 7),
    "6": (0, 4, 7, 9),
    "m6": (0, 3, 7, 9),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10),
    "mMaj7": (0, 3, 7, 11),
    "m7b5": (0, 3, 6, 10),
    "dim7": (0, 3, 6, 9),
    "7sus4": (0, 5, 7, 10),
    "aug7": (0, 4, 8, 10),
    "add9": (0, 2, 4, 7),
    "madd9": (0, 2, 3, 7),
    "6/9": (0, 2, 4, 7, 9),
    "9": (0, 2, 4, 7, 10),
    "maj9": (0, 2, 4, 7, 11),
    "m9": (0, 2, 3, 7, 10),
    "11": (0, 2, 4, 5, 7, 10),
    "m11": (0, 2, 3, 5, 7, 10),
    "13": (0, 2, 4, 7, 9, 10),
    "maj13": (0, 2, 4, 7, 9, 11),
    "m13": (0, 2, 3, 7, 9, 10),
    "7b9": (0, 1, 4, 7, 10),
    "7#9": (0, 3, 4, 7, 10),
    "7#11": (0, 4, 6, 7, 10),
    "7b13": (0, 4, 7, 8, 10),
}

# Alias de escritura frecuentes -> sufijo canónico.
_ALIASES = {
    "M": "", "maj": "", "major": "",
    "min": "m", "-": "m", "mi": "m",
    "°": "dim", "o": "dim",
    "+": "aug", "#5": "aug",
    "sus": "sus4",
    "M7": "maj7", "Maj7": "maj7", "Δ": "maj7", "Δ7": "maj7", "j7": "maj7", "7M": "maj7",
    "min7": "m7", "-7": "m7", "mi7": "m7",
    "ø": "m7b5", "ø7": "m7b5", "m7-5": "m7b5", "-7b5": "m7b5",
    "°7": "dim7", "o7": "dim7",
    "mmaj7": "mMaj7", "m(maj7)": "mMaj7", "-maj7": "mMaj7", "mM7": "mMaj7",
    "+7": "aug7", "7#5": "aug7", "7+5": "aug7",
    "M9": "maj9", "Maj9": "maj9", "-9": "m9", "min9": "m9",
    "69": "6/9", "6add9": "6/9",
    "add2": "add9", "2": "add9",
    "M13": "maj13", "-11": "m11", "-13": "m13",
    "m(add9)": "madd9", "(add9)": "add9",
}

_ROOT_RE = re.compile(r"^([A-Ga-g])([#b♯♭]{0,2})")


class ChordParseError(ValueError):
    pass


def pc_of(name: str) -> int:
    m = _ROOT_RE.match(name)
    if not m or m.end() != len(name):
        raise ChordParseError(f"Nota inválida: {name!r}")
    pc = _LETTER_PC[m.group(1).upper()]
    for acc in m.group(2):
        pc += 1 if acc in "#♯" else -1
    return pc % 12


def _norm_acc(name: str) -> str:
    return name.replace("♯", "#").replace("♭", "b")


@dataclass(frozen=True)
class Chord:
    root: int  # pitch class 0..11
    suffix: str  # sufijo canónico (clave de QUALITIES) o texto libre conservado
    bass: int | None = None
    root_name: str = ""
    bass_name: str | None = None
    raw_suffix: str = field(default="", compare=False)

    @property
    def intervals(self) -> tuple[int, ...] | None:
        return QUALITIES.get(self.suffix)

    @property
    def pitch_classes(self) -> tuple[int, ...] | None:
        iv = self.intervals
        if iv is None:
            return None
        return tuple(sorted({(self.root + i) % 12 for i in iv}))

    @property
    def is_minor(self) -> bool:
        return self.suffix.startswith("m") and not self.suffix.startswith("maj")

    def symbol(self) -> str:
        s = (self.root_name or SHARP_NAMES[self.root]) + self.suffix
        if self.bass is not None:
            s += "/" + (self.bass_name or SHARP_NAMES[self.bass])
        return s

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.symbol()


def normalize_suffix(suffix: str) -> str:
    s = suffix.strip()
    if s in QUALITIES:
        return s
    if s in _ALIASES:
        return _ALIASES[s]
    # Paréntesis decorativos: "7(b9)" -> "7b9", "m7(b5)" -> "m7b5"
    compact = s.replace("(", "").replace(")", "")
    if compact in QUALITIES:
        return compact
    if compact in _ALIASES:
        return _ALIASES[compact]
    return s  # sufijo desconocido: se conserva literalmente


def parse_chord(symbol: str) -> Chord:
    text = symbol.strip()
    if not text:
        raise ChordParseError("Acorde vacío")
    if text in {"N", "N.C.", "NC", "X"}:
        raise ChordParseError("Sin acorde (N.C.) no es un acorde transportable")
    m = _ROOT_RE.match(text)
    if not m:
        raise ChordParseError(f"Acorde inválido: {symbol!r}")
    root_name = m.group(1).upper() + _norm_acc(m.group(2))
    rest = text[m.end():]
    bass = bass_name = None
    # El bajo alternativo es la última "/X" cuyo X es una nota (6/9 no es bajo).
    slash = re.search(r"/([A-Ga-g][#b♯♭]{0,2})$", rest)
    if slash:
        bass_name = slash.group(1)[0].upper() + _norm_acc(slash.group(1)[1:])
        bass = pc_of(bass_name)
        rest = rest[: slash.start()]
    suffix = normalize_suffix(rest)
    return Chord(pc_of(root_name), suffix, bass, root_name, bass_name, rest)


def key_prefers_flats(tonic_pc: int, mode: str) -> bool:
    return tonic_pc in (_FLAT_MINOR if mode == "minor" else _FLAT_MAJOR)


def spell(pc: int, prefer: str) -> str:
    return (FLAT_NAMES if prefer == "flat" else SHARP_NAMES)[pc % 12]


def _resolve_pref(prefer: str, key: tuple[int, str] | None, original: str) -> str:
    if prefer in ("sharp", "flat"):
        return prefer
    if key is not None:
        return "flat" if key_prefers_flats(*key) else "sharp"
    return "flat" if "b" in original[1:2] else "sharp"


def transpose_chord(symbol: str, semitones: int, prefer: str = "auto",
                    key: tuple[int, str] | None = None) -> str:
    """Transporta un acorde conservando tipo, extensiones e inversión.

    prefer: "auto" (según tonalidad destino ``key`` o, sin ella, el estilo del
    original), "sharp" o "flat".
    ``key``: (pitch class de la tónica DESTINO, "major"|"minor").
    """
    c = parse_chord(symbol)
    pref = _resolve_pref(prefer, key, c.root_name)
    root = spell(c.root + semitones, pref)
    out = root + c.raw_suffix  # se conserva la escritura del usuario
    if c.bass is not None:
        out += "/" + spell(c.bass + semitones, pref)
    return out


def transpose_key(tonic: str, mode: str, semitones: int, prefer: str = "auto") -> str:
    pc = (pc_of(tonic) + semitones) % 12
    if prefer == "auto":
        if pc == 6 and mode == "major":
            return "F#"
        pref = "flat" if key_prefers_flats(pc, mode) else "sharp"
    else:
        pref = prefer
    return spell(pc, pref)


def semitones_between(from_tonic: str, to_tonic: str) -> int:
    """Distancia mínima con signo (-5..+6) entre dos tónicas."""
    d = (pc_of(to_tonic) - pc_of(from_tonic)) % 12
    return d - 12 if d > 6 else d


def make_symbol(root: int, suffix: str, bass: int | None = None,
                prefer: str = "sharp") -> str:
    s = spell(root, prefer) + suffix
    if bass is not None and bass != root:
        s += "/" + spell(bass, prefer)
    return s


# --- Interoperabilidad con mir_eval (evaluación de precisión) --------------
_MIREVAL = {
    "": "maj", "m": "min", "dim": "dim", "aug": "aug", "sus2": "sus2", "sus4": "sus4",
    "5": "(1,5)", "6": "maj6", "m6": "min6", "7": "7", "maj7": "maj7", "m7": "min7",
    "mMaj7": "minmaj7", "m7b5": "hdim7", "dim7": "dim7", "9": "9", "maj9": "maj9",
    "m9": "min9", "11": "11", "13": "13", "add9": "maj(9)", "madd9": "min(9)",
    "7sus4": "sus4(b7)", "aug7": "aug(b7)", "6/9": "maj6(9)", "m11": "min11",
    "maj13": "maj13", "m13": "min13", "7b9": "7(b9)", "7#9": "7(#9)", "7#11": "7(#11)",
    "7b13": "7(b13)",
}
_IV_DEGREE = {0: "1", 1: "b2", 2: "2", 3: "b3", 4: "3", 5: "4", 6: "b5", 7: "5", 8: "b6",
              9: "6", 10: "b7", 11: "7"}


def to_mir_eval(symbol: str) -> str:
    """Convierte un cifrado a la sintaxis de Harte usada por mir_eval."""
    if symbol in {"N", "N.C."}:
        return "N"
    c = parse_chord(symbol)
    lab = f"{SHARP_NAMES[c.root]}:{_MIREVAL.get(c.suffix, 'maj')}"
    if c.bass is not None:
        lab += "/" + _IV_DEGREE[(c.bass - c.root) % 12]
    return lab
