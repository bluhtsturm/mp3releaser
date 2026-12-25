"""Lyrics3v2.

Ein Tag-Format von 1998, das das Original noch schrieb und das mutagen nicht
unterstützt. Es sitzt am Dateiende, **vor** einem eventuellen ID3v1-Block:

    [Audiodaten][Lyrics3v2][APEv2][ID3v1]

Aufbau::

    LYRICSBEGIN
    IND00002<daten>          3 Zeichen Feldkennung, 5 Ziffern Länge, Daten
    ETT00012Ein Titel
    000037LYRICS200          6 Ziffern Gesamtlänge, dann die Endmarke

Die Gesamtlänge zählt von ``LYRICSBEGIN`` bis zum letzten Feld - die sechs
Ziffern und ``LYRICS200`` selbst gehören nicht dazu. Genau diese Stelle wird
in Fremdimplementierungen gern falsch gemacht.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Sequence

from .checksums import is_id3v1

BEGIN = b"LYRICSBEGIN"
END = b"LYRICS200"
#: Feldkennungen, die hier geschrieben werden.
FIELDS: dict[str, str] = {
    "indications": "IND",
    "lyrics": "LYR",
    "comment": "INF",
    "title": "ETT",
    "artist": "EAR",
    "album": "EAL",
}
#: Reihenfolge laut Spezifikation: IND zuerst.
ORDER: tuple[str, ...] = ("indications", "lyrics", "comment",
                          "title", "artist", "album")

MAX_FIELD = 99999


class Lyrics3Error(Exception):
    pass


def build(values: dict[str, str], encoding: str = "cp437",
          existing: Sequence[tuple[bytes, bytes]] = ()) -> bytes:
    """Baut einen Lyrics3v2-Block aus den übergebenen Feldern.

    ``existing`` sind die Felder eines vorhandenen Blocks (:func:`parse`).
    Ersetzt werden nur die in ``values`` genannten, ein leerer Wert entfernt
    das Feld. Alles andere - der Liedtext, Felder, die wir nicht kennen -
    kommt Byte für Byte mit.
    """
    flags = next((data for code, data in existing if code == b"IND"), b"00")
    # Als Liste, nicht als Zuordnung: Unbekannte Felder kommen auch doppelt vor
    fields = [(code, data) for code, data in existing if code != b"IND"]
    for name in ORDER[1:]:
        if name not in values:
            continue
        code = FIELDS[name].encode("ascii")
        data = values[name].encode(encoding, errors="replace")
        if len(data) > MAX_FIELD:
            raise Lyrics3Error(f"Feld {name} ist zu lang ({len(data)} Bytes)")
        place = next((i for i, field in enumerate(fields) if field[0] == code),
                     len(fields))
        fields[place:place + 1] = [(code, data)] if data else []
        if name == "lyrics":
            # Kennung 1: Lyrics vorhanden, Kennung 2: Zeitmarken (setzen wir
            # nie, lassen sie aber stehen)
            flags = (b"1" if data else b"0") + flags[1:]

    body = bytearray(BEGIN)
    for code, data in [(b"IND", flags), *fields]:
        body += code + f"{len(data):05d}".encode("ascii") + data
    return bytes(body) + f"{len(body):06d}".encode("ascii") + END


def parse(block: bytes) -> list[tuple[bytes, bytes]]:
    """Zerlegt einen Block in (Kennung, Daten), in der Reihenfolge der Datei.

    ``Lyrics3Error``, wenn er nicht aufgeht: Wer dann trotzdem schriebe,
    verlöre, was hinter der kaputten Stelle steht.
    """
    body = block[len(BEGIN):-15]
    fields: list[tuple[bytes, bytes]] = []
    pos = 0
    while pos < len(body):
        code, digits = body[pos:pos + 3], body[pos + 3:pos + 8]
        if len(digits) < 5 or not digits.isdigit():
            raise Lyrics3Error(f"beschädigtes Feld an Position {pos}")
        size = int(digits)
        payload = body[pos + 8:pos + 8 + size]
        if len(payload) < size:
            raise Lyrics3Error(f"Feld {code!r} ist abgeschnitten")
        fields.append((code, payload))
        pos += 8 + size
    return fields


def find(data: bytes, end: Optional[int] = None) -> Optional[tuple[int, int]]:
    """Position eines Lyrics3v2-Blocks, der bei ``end`` endet."""
    end = len(data) if end is None else end
    if end < 15 or data[end - 9:end] != END:
        return None
    digits = data[end - 15:end - 9]
    if not digits.isdigit():
        return None
    size = int(digits)
    start = end - 15 - size
    if start < 0 or data[start:start + len(BEGIN)] != BEGIN:
        return None
    return start, end


def _ape_start(data: bytes, end: int) -> Optional[int]:
    """Anfang eines APEv2-Blocks, der bei ``end`` endet."""
    if end < 32 or data[end - 32:end - 24] != b"APETAGEX":
        return None
    size = int.from_bytes(data[end - 20:end - 16], "little")
    flags = int.from_bytes(data[end - 12:end - 8], "little")
    total = size + (32 if flags & 0x80000000 else 0)
    start = end - total
    return start if 0 <= start < end else None


def remove(path: str | Path) -> bool:
    """Entfernt einen vorhandenen Block. Gibt zurück, ob etwas entfernt wurde."""
    p = Path(path)
    data = p.read_bytes()
    cut = _block_end(data)
    found = find(data, cut)
    if not found:
        return False
    start, stop = found
    p.write_bytes(data[:start] + data[stop:])
    return True


def _block_end(data: bytes) -> int:
    """Position, an der der Lyrics3-Block enden müsste.

    Hinter ihm dürfen nur noch APEv2 und ID3v1 stehen - in beliebiger
    Reihenfolge, denn nicht jedes Programm hält sich an die übliche. Deshalb
    wird geschlungen, bis nichts Bekanntes mehr am Ende steht.
    """
    end = len(data)
    while True:
        if is_id3v1(data[max(0, end - 131):end]):
            end -= 128
            continue
        ape = _ape_start(data, end)
        if ape is not None:
            end = ape
            continue
        return end


def block(path: str | Path) -> bytes:
    """Der vorhandene Block, wie er in der Datei steht - leer, wenn keiner da
    ist."""
    data = Path(path).read_bytes()
    found = find(data, _block_end(data))
    return data[found[0]:found[1]] if found else b""


def replace(path: str | Path, new: bytes) -> None:
    """Setzt ``new`` an die Stelle des Blocks - leer entfernt ihn.

    APEv2 und ID3v1 bleiben unangetastet und behalten ihre Position am
    Dateiende.
    """
    p = Path(path)
    data = p.read_bytes()
    cut = _block_end(data)
    start, stop = find(data, cut) or (cut, cut)
    if data[start:stop] != new:
        p.write_bytes(data[:start] + new + data[stop:])


def write(path: str | Path, values: dict[str, str],
          encoding: str = "cp437") -> None:
    """Schreibt Felder in den Lyrics3v2-Block, oder legt ihn an.

    Ein vorhandener Block behält alles, was ``values`` nicht nennt. Früher
    wurde er durch einen neuen ersetzt - ein Liedtext darin war danach weg.
    Geht er nicht auf (``Lyrics3Error``), bleibt die Datei, wie sie ist.
    """
    present = block(path)
    replace(path, build(values, encoding, parse(present) if present else ()))


def read(path: str | Path, encoding: str = "cp437") -> dict[str, str]:
    """Liest einen vorhandenen Block. Leeres Dict, wenn keiner da ist."""
    data = Path(path).read_bytes()
    found = find(data, _block_end(data))
    if not found:
        return {}
    start, stop = found
    body = data[start + len(BEGIN):stop - 15]

    reverse = {code: name for name, code in FIELDS.items()}
    out: dict[str, str] = {}
    pos = 0
    while pos + 8 <= len(body):
        code = body[pos:pos + 3].decode("ascii", errors="replace")
        digits = body[pos + 3:pos + 8]
        if not digits.isdigit():
            break
        size = int(digits)
        payload = body[pos + 8:pos + 8 + size]
        name = reverse.get(code)
        if name:
            out[name] = payload.decode(encoding, errors="replace")
        pos += 8 + size
    return out
