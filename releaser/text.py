"""Textwerkzeuge: Codepage-I/O, Schreibweisen, Zeit- und Groessenformate.

Der Renderer arbeitet intern durchgaengig mit ``str`` (Unicode). CP437 kommt
nur an den Raendern ins Spiel: beim Lesen des Templates und beim Schreiben der
fertigen .nfo. Genau so vermeidet man die Klasse von Bugs, an der das Original
laut Changelog wiederholt gelitten hat.
"""

from __future__ import annotations

import re
import unicodedata
from enum import Enum
from pathlib import Path
from typing import Iterable

NFO_CODEPAGE = "cp437"

#: Ersetzungen, die *vor* der generischen Unicode-Zerlegung greifen muessen,
#: weil NFKD aus "Ä" sonst "A" statt "Ae" macht.
_ASCII_MAP = {
    "Ä": "Ae", "Ö": "Oe", "Ü": "Ue",
    "ä": "ae", "ö": "oe", "ü": "ue",
    "ß": "ss", "æ": "ae", "Æ": "Ae", "ø": "oe", "Ø": "Oe",
    "å": "aa", "Å": "Aa", "đ": "d", "Đ": "D", "þ": "th", "Þ": "Th",
    "—": "-", "–": "-", "’": "'", "‘": "'", "“": '"', "”": '"', "…": "...",
}


#: Schreibweisen, wie die Oberflächen sie anbieten - Web und Desktop gleich
CHARCASE_LABELS: dict[str, str] = {
    "unchanged": "wie eingegeben",
    "lower": "klein",
    "upper": "GROSS",
    "capitalize": "Wörter Groß",
}


class CharCase(Enum):
    """Schreibweisen-Regel. Im Original getrennt fuer Dir / Tags / NFO."""

    UNCHANGED = "unchanged"
    LOWER = "lower"
    UPPER = "upper"
    CAPITALIZE = "capitalize"

    def apply(self, value: str) -> str:
        if not value or self is CharCase.UNCHANGED:
            return value
        if self is CharCase.LOWER:
            return value.lower()
        if self is CharCase.UPPER:
            return value.upper()
        return capitalize_words(value)


#: Trenner sind alle Nicht-Wortzeichen *und* der Unterstrich. Ohne ihn waere
#: "der_artist" ein einziges Wort - in Python zaehlt "_" als Wortzeichen, und
#: genau diese Form entsteht, nachdem die Regelkette Leerzeichen ersetzt hat.
_WORD_SPLIT = re.compile(r"([\W_]+)", re.UNICODE)

#: Woerter, die in der Mitte eines Titels klein bleiben.
_MINOR_WORDS = {
    "a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "into",
    "nor", "of", "on", "or", "the", "to", "vs", "with",
}


#: Bis zu dieser Laenge bleiben durchgehend grossgeschriebene Woerter, wie
#: sie sind: Akronyme ("DJ", "UK"), Quellenangaben ("CDDA", "WEB") und
#: Gruppenkuerzel ("GRP"). Laengere werden normalisiert, damit aus "REMIX"
#: nicht dauerhaft Grossbuchstaben werden.
ACRONYM_LENGTH = 4


def capitalize_words(value: str, keep_minor: bool = True) -> str:
    """Title-Case mit Ruecksicht auf Fuellwoerter und bereits gesetzte Caps."""
    parts = _WORD_SPLIT.split(value)
    out: list[str] = []
    word_index = 0
    last_word_index = max(
        (i for i, p in enumerate(parts) if p and not _WORD_SPLIT.fullmatch(p)),
        default=-1,
    )
    for i, part in enumerate(parts):
        if not part or _WORD_SPLIT.fullmatch(part):
            out.append(part)
            continue
        lowered = part.lower()
        is_edge = word_index == 0 or i == last_word_index
        if keep_minor and not is_edge and lowered in _MINOR_WORDS:
            out.append(lowered)
        elif part.isupper() and len(part) <= ACRONYM_LENGTH:
            out.append(part)
        else:
            out.append(lowered[:1].upper() + lowered[1:])
        word_index += 1
    return "".join(out)


def to_ascii(value: str) -> str:
    """Konvertiert nach 7-Bit-ASCII (Option 'ascii conversion for .nfo')."""
    # NFC vorab: Namen aus macOS kommen zerlegt ("u" + Trema). Die Tabelle
    # traf dann nicht, und aus "Für" wurde "Fur" statt "Fuer".
    value = unicodedata.normalize("NFC", value)
    for src, dst in _ASCII_MAP.items():
        value = value.replace(src, dst)
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(c for c in decomposed if ord(c) < 128)


#: Umlaute, die in der .nfo ausgeschrieben werden - siehe expand_umlauts
_UMLAUTS = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss",
            "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ẞ": "SS"}


def expand_umlauts(value: str) -> str:
    """Schreibt Umlaute aus: ä -> ae, ö -> oe, ü -> ue, ß -> ss.

    In einem durchgehend gross geschriebenen Wort auch gross: "ÜBER" wird
    "UEBER", nicht "UeBER"; "Übermut" bleibt "Uebermut". Andere Akzente
    (é, ñ) bleiben - fuer sie gibt es keine deutsche Umschrift.
    """
    value = unicodedata.normalize("NFC", value)
    if not any(char in _UMLAUTS for char in value):
        return value
    out: list[str] = []
    for index, char in enumerate(value):
        written = _UMLAUTS.get(char)
        if written is None:
            out.append(char)
            continue
        before = value[index - 1:index]
        after = value[index + 1:index + 2]
        shouting = (after.isupper() if after.isalpha() else before.isupper())
        if shouting and (char.isupper() or before.isupper()):
            written = written.upper()
        out.append(written)
    return "".join(out)


def nfo_text(value: str, codepage: str = NFO_CODEPAGE) -> str:
    """Ein Wert, wie er in der .nfo steht: Umlaute ausgeschrieben, der Rest
    auf die Codepage gebracht.

    Nur fuer eingesetzte Werte. Die Vorlage selbst laeuft hier nicht durch -
    ihre Zeichen sind Grafik und stehen in festen Spalten.
    """
    return fit_codepage(expand_umlauts(value), codepage)


#: Ein Byte eines Dateinamens, das kein UTF-8 ist (PEP 383)
_RAW_BYTE = re.compile("[\udc80-\udcff]")


def printable(name: str) -> str:
    """Ein Dateiname als anzeigbarer Text.

    Linux-Dateinamen sind Bytes. Stammen sie aus einer alten Kodierung
    (Latin-1/CP1252 statt UTF-8), traegt Python sie als Ersatzzeichen, die
    sich nicht als UTF-8 ausgeben lassen: Ein einziger solcher Name liess
    die Weboberflaeche mit "Internal Server Error" scheitern und das
    Tag-Schreiben abbrechen. Fuer Pfade gilt weiter der Originalname.
    """
    return _RAW_BYTE.sub(
        lambda m: bytes([ord(m.group()) - 0xDC00]).decode("cp1252", "replace"),
        name)


def encode_listing(text: str, names: Iterable[str],
                   codepage: str = NFO_CODEPAGE) -> bytes:
    """Kodiert eine SFV oder M3U, ohne ihre Dateinamen zu veraendern.

    Ein Name, den die Codepage nicht kennt ("東京.mp3", zerlegte Umlaute aus
    macOS), stand frueher als "??.mp3" darin - die Pruefung meldete die Datei
    als fehlend, und kein Abspieler fand sie. Dann wird die ganze Liste
    UTF-8, sonst bleibt es bei der Codepage.
    """
    try:
        for name in names:
            name.encode(codepage)
    except UnicodeEncodeError:
        return text.encode("utf-8", errors="surrogateescape")
    return to_codepage(text, codepage)


def fit_codepage(value: str, codepage: str = NFO_CODEPAGE) -> str:
    """Ersetzt, was die Codepage nicht kennt - als Text, Zeichen für Zeichen.

    Gedacht für den Renderer, *bevor* Werte in ihre Spalten gesetzt werden:
    Aus "™" wird "TM", zwei Zeichen statt einem. Geschah das erst beim
    Schreiben der Datei, war die Zeile danach eine Spalte zu breit und der
    rechte Rahmen sprang aus der Reihe - und die Vorschau zeigte etwas
    anderes als die Datei.
    """
    # NFC vorab: Namen aus macOS kommen zerlegt ("a" + Trema). Zeichenweise
    # behandelt bliebe sonst nur "a" uebrig, obwohl CP437 ein "ä" hat.
    value = unicodedata.normalize("NFC", value)
    try:
        value.encode(codepage)
        return value
    except (UnicodeEncodeError, LookupError):
        pass
    out: list[str] = []
    for char in value:
        try:
            char.encode(codepage)
            out.append(char)
        except UnicodeEncodeError:
            out.append(to_ascii(char) or "?")
    return "".join(out)


def to_codepage(value: str, codepage: str = NFO_CODEPAGE) -> bytes:
    """Kodiert nach CP437 und faellt fuer nicht abbildbare Zeichen auf ASCII zurueck.

    Die Rueckfallebene greift *je Zeichen*, nicht fuer den ganzen Text: ein
    einziges "’" oder "™" aus einem Tag darf nicht die Blockgrafik der
    Vorlage (``█▓▒░╔═╗``) mitreissen - frueher lief bei einem Fehler die
    komplette NFO durch :func:`to_ascii` und verlor jedes Zeichen ueber 127.
    """
    return fit_codepage(value, codepage).encode(codepage, errors="replace")


def read_template(path: str | Path, codepage: str = NFO_CODEPAGE) -> str:
    raw = Path(path).read_bytes()
    text = raw.decode(codepage, errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def write_nfo(
    path: str | Path,
    text: str,
    codepage: str = NFO_CODEPAGE,
    crlf: bool = True,
) -> None:
    body = text.replace("\r\n", "\n")
    if crlf:
        body = body.replace("\n", "\r\n")
    Path(path).write_bytes(to_codepage(body, codepage))


# --------------------------------------------------------------------- Formate


def format_time(seconds: float, strip_leading_zero: bool = False) -> str:
    """mm:ss - bei mehr als 59 Minuten waechst das Minutenfeld mit."""
    total = int(round(seconds))
    minutes, secs = divmod(total, 60)
    out = f"{minutes:02d}:{secs:02d}"
    if strip_leading_zero:
        out = out.lstrip("0") or "0"
        if out.startswith(":"):
            out = "0" + out
    return out


def format_size_mb(size_bytes: int, decimal_comma: bool = False) -> str:
    """Groesse in MB mit einer Nachkommastelle."""
    out = f"{size_bytes / (1024 * 1024):.1f}"
    return out.replace(".", ",") if decimal_comma else out


def wrap_value(value: str, width: int, max_lines: int | None = None,
               first_width: int | None = None) -> list[str]:
    """Weicher Umbruch an Wortgrenzen, harter Schnitt bei Ueberlaenge.

    ``first_width`` gibt der ersten Zeile eine eigene Breite. Gebraucht wird
    das, wenn die erste Zeile in einem anderen Feld landet als die folgenden
    (Haupt- und Fortsetzungszeile einer Vorlage): Wird alles mit der Breite
    der ersten Zeile umbrochen, schneidet ein schmaleres Fortsetzungsfeld
    den Rest stillschweigend ab.
    """
    if width <= 0:
        return [""]
    lines: list[str] = []

    def room() -> int:
        if first_width is not None and not lines:
            return max(first_width, 1)
        return width

    for paragraph in value.split("\n"):
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = ""
        for word in words:
            while word:
                limit = room()
                candidate = f"{current} {word}" if current else word
                if len(candidate) <= limit:
                    current = candidate
                    break
                if current:
                    # Zeile abschliessen; die naechste kann breiter oder
                    # schmaler sein, deshalb neu pruefen.
                    lines.append(current)
                    current = ""
                    continue
                lines.append(word[:limit])
                word = word[limit:]
        if current:
            lines.append(current)
    if max_lines is not None:
        lines = lines[:max_lines]
    return lines or [""]
