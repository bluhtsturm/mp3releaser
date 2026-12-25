"""Prüfsummen.

Zwei verschiedene CRC32-Werte, die im Original beide vorkamen:

* **Datei-CRC** — über die komplette Datei. Das ist, was im ``.sfv`` landet.
* **Audio-CRC** — nur über die Audiodaten, ohne ID3v2/APE/ID3v1/Lyrics3 und
  ohne eine eventuelle WAV-Hülle. Das Original nannte das „mp3-crc" und bot
  eine Option „check for stuff in front of the mp3 (WAV envelope, ID3v2 ...)".

Der Unterschied ist praktisch relevant: Umtaggen ändert den Datei-CRC und
damit das SFV, lässt den Audio-CRC aber unberührt. Damit lässt sich
unterscheiden, ob eine Datei wirklich beschädigt ist oder nur neu getaggt
wurde.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

CHUNK = 1 << 20

#: Ein reiner MPEG-Audioframe beginnt mit 11 gesetzten Sync-Bits.
MPEG_SYNC_MASK = 0xFFE0


@dataclass
class PayloadBounds:
    """Der Bereich einer Datei, der tatsächlich Audiodaten enthält."""

    start: int
    end: int
    notes: list[str] = field(default_factory=list)
    #: Verteilt sich der Ton auf mehrere Stücke (fragmentiertes MP4): alle,
    #: in Dateireihenfolge. ``start`` und ``end`` umfassen sie dann nur.
    pieces: list[tuple[int, int]] = field(default_factory=list)

    @property
    def spans(self) -> list[tuple[int, int]]:
        return self.pieces or [(self.start, self.end)]

    @property
    def length(self) -> int:
        return sum(max(0, end - start) for start, end in self.spans)


def crc32_file(path: str | Path, start: int = 0, end: int | None = None,
               crc: int = 0) -> int:
    """CRC32 über einen Byte-Bereich der Datei (Standard: alles).

    ``crc`` setzt eine schon begonnene Summe fort."""
    p = Path(path)
    end = p.stat().st_size if end is None else end
    with p.open("rb") as fh:
        fh.seek(start)
        remaining = max(0, end - start)
        while remaining:
            block = fh.read(min(CHUNK, remaining))
            if not block:
                break
            remaining -= len(block)
            crc = zlib.crc32(block, crc)
    return crc & 0xFFFFFFFF


def _synchsafe(data: bytes) -> int:
    value = 0
    for byte in data:
        value = (value << 7) | (byte & 0x7F)
    return value


def _id3v2_size(fh: BinaryIO) -> int:
    """Länge eines ID3v2-Blocks am Dateianfang, sonst 0."""
    fh.seek(0)
    head = fh.read(10)
    if len(head) < 10 or head[:3] != b"ID3":
        return 0
    size = 10 + _synchsafe(head[6:10])
    if head[5] & 0x10:          # Footer vorhanden
        size += 10
    return size


def _riff_data_chunk(fh: BinaryIO, size: int) -> tuple[int, int] | None:
    """Sucht den ``data``-Chunk einer WAV-Hülle."""
    fh.seek(0)
    if fh.read(4) != b"RIFF":
        return None
    fh.seek(8)
    if fh.read(4) != b"WAVE":
        return None
    pos = 12
    while pos + 8 <= size:
        fh.seek(pos)
        header = fh.read(8)
        if len(header) < 8:
            break
        chunk_id = header[:4]
        chunk_size = int.from_bytes(header[4:8], "little")
        if chunk_id == b"data":
            return pos + 8, min(size, pos + 8 + chunk_size)
        pos += 8 + chunk_size + (chunk_size & 1)
    return None


def _mp4_mdat(fh: BinaryIO, size: int) -> list[tuple[int, int]]:
    """Sucht die ``mdat``-Boxen eines MP4/M4A - dort liegen die Audiodaten.

    Ohne das waere der "Audio-CRC" einer M4A-Datei mit dem Datei-CRC identisch,
    und die Unterscheidung zwischen beschaedigt und nur umgetaggt wuerde fuer
    AAC gar nicht funktionieren.

    *Alle* Boxen: Ein fragmentiertes MP4 (Streaming-Dienste, ``-movflags
    frag``) hat je Abschnitt eine. Frueher zaehlte nur die erste, und eine
    dahinter beschaedigte Datei galt als "nur umgetaggt". Laesst sich die
    Datei nicht bis zum Ende durchgehen, ist das Ergebnis leer - dann gilt der
    CRC der ganzen Datei, und nichts wird behauptet.
    """
    fh.seek(0)
    if fh.read(8)[4:8] not in (b"ftyp", b"styp"):
        return []
    found: list[tuple[int, int]] = []
    pos = 0
    while pos + 8 <= size:
        fh.seek(pos)
        header = fh.read(8)
        if len(header) < 8:
            return []
        box_size = int.from_bytes(header[:4], "big")
        name = header[4:8]
        payload = pos + 8
        if box_size == 1:
            box_size = int.from_bytes(fh.read(8), "big")
            payload = pos + 16
        elif box_size == 0:
            box_size = size - pos
        if box_size < 8:
            return []
        if name == b"mdat":
            found.append((payload, min(size, pos + box_size)))
        pos += box_size
    return found


def _flac_audio_start(fh: BinaryIO, start: int, size: int) -> int | None:
    """Überspringt die FLAC-Metadatenblöcke bis zum ersten Audioframe."""
    fh.seek(start)
    if fh.read(4) != b"fLaC":
        return None
    pos = start + 4
    while pos + 4 <= size:
        fh.seek(pos)
        header = fh.read(4)
        if len(header) < 4:
            return None
        last = bool(header[0] & 0x80)
        length = int.from_bytes(header[1:4], "big")
        pos += 4 + length
        if last:
            return min(pos, size)
    return None


def is_id3v1(tail: bytes) -> bool:
    """Sind die letzten 128 Bytes von ``tail`` ein ID3v1-Tag?

    ``tail`` braucht die drei Bytes davor: Ein APEv2-Block von genau 131 Bytes
    beginnt mit ``APETAGEX``, und dessen "TAG" steht dann an derselben Stelle.
    """
    return (len(tail) >= 128 and tail[-128:-125] == b"TAG"
            and not (tail[-131:-128] == b"APE" and tail[-125:-123] == b"EX"))


def _strip_trailing_tags(fh: BinaryIO, end: int, notes: list[str]) -> int:
    """Entfernt ID3v1, APEv2 und Lyrics3v2 vom Dateiende, in beliebiger Reihenfolge."""
    changed = True
    while changed and end > 0:
        changed = False

        fh.seek(max(0, end - 131))
        if is_id3v1(fh.read(min(end, 131))):
            end -= 128
            notes.append("ID3v1 entfernt")
            changed = True
            continue

        if end >= 32:
            fh.seek(end - 32)
            footer = fh.read(32)
            if footer[:8] == b"APETAGEX":
                # Layout: Magic(8) Version(4) Size(4) Items(4) Flags(4) Reserved(8).
                # Size zählt den Footer mit, den Header aber nicht.
                tag_size = int.from_bytes(footer[12:16], "little")
                flags = int.from_bytes(footer[20:24], "little")
                total = tag_size
                if flags & 0x80000000:      # Header zusätzlich vorhanden
                    total += 32
                if 0 < total <= end:
                    end -= total
                    notes.append("APE-Tag entfernt")
                    changed = True
                    continue

        if end >= 15:
            fh.seek(end - 15)
            trailer = fh.read(15)
            if trailer[6:] == b"LYRICS200" and trailer[:6].isdigit():
                total = int(trailer[:6]) + 15
                if 0 < total <= end:
                    end -= total
                    notes.append("Lyrics3v2 entfernt")
                    changed = True
    return end


def audio_bounds(path: str | Path) -> PayloadBounds:
    """Bestimmt den reinen Audiobereich einer Datei."""
    p = Path(path)
    size = p.stat().st_size
    notes: list[str] = []

    with p.open("rb") as fh:
        riff = _riff_data_chunk(fh, size)
        if riff:
            notes.append("WAV-Hülle erkannt")
            return PayloadBounds(riff[0], riff[1], notes)

        mdat = _mp4_mdat(fh, size)
        if mdat:
            notes.append("MP4-Container: mdat-Box verwendet" if len(mdat) == 1
                         else f"MP4-Container: {len(mdat)} mdat-Boxen verwendet")
            return PayloadBounds(mdat[0][0], mdat[-1][1], notes, mdat)

        start = _id3v2_size(fh)
        if start:
            notes.append(f"ID3v2 übersprungen ({start} Bytes)")
        end = _strip_trailing_tags(fh, size, notes)

        fh.seek(start)
        head = fh.read(4)
        if head[:4] == b"fLaC":
            flac_start = _flac_audio_start(fh, start, end)
            if flac_start is not None:
                notes.append(
                    f"FLAC-Metadatenblöcke übersprungen ({flac_start - start} Bytes)"
                )
                start = flac_start
            else:
                notes.append("FLAC-Metadatenblöcke nicht auswertbar")
        elif head[:2] == b"\x0b\x77":
            pass
        elif len(head) >= 2:
            word = int.from_bytes(head[:2], "big")
            if word & MPEG_SYNC_MASK != MPEG_SYNC_MASK:
                notes.append(
                    "kein MPEG-Sync am Anfang der Audiodaten - "
                    "möglicherweise Müll vor dem ersten Frame"
                )

    return PayloadBounds(start, end, notes)


def audio_crc32(path: str | Path) -> tuple[int, PayloadBounds]:
    """CRC32 nur über die Audiodaten, ohne Tags und ohne WAV-Hülle."""
    bounds = audio_bounds(path)
    crc = 0
    for start, end in bounds.spans:
        crc = crc32_file(path, start, end, crc)
    return crc, bounds


#: So viel liest :func:`audio_fingerprint` an jeder der drei Stellen
SAMPLE = 1 << 20


def audio_fingerprint(path: str | Path) -> str:
    """Woran sich eine Aufnahme wiedererkennen laesst, egal wie sie getaggt ist
    und wo sie liegt: Laenge der Audiodaten und CRC32 ueber Anfang, Mitte und
    Ende.

    Nicht ueber alles: Es geht um "ist das noch dieselbe Aufnahme?", nicht um
    Beschaedigungen, und ein FLAC-Album vom NAS ganz zu lesen dauert.
    """
    path = Path(path)
    ogg = _ogg_audio(path)
    if ogg is not None:
        return ogg
    bounds = audio_bounds(path)
    crc = 0
    for start, end in bounds.spans:
        if end - start <= 3 * SAMPLE:
            crc = crc32_file(path, start, end, crc)
            continue
        middle = (start + end - SAMPLE) // 2
        for part in (start, middle, end - SAMPLE):
            crc = crc32_file(path, part, part + SAMPLE, crc)
    return f"{bounds.length}-{crc:08x}"


def _ogg_audio(path: Path) -> str | None:
    """Dasselbe fuer Ogg Vorbis und Opus.

    Dort stehen die Tags in den ersten Paketen mitten im Datenstrom, und
    laengere Tags verschieben die Seitennummern bis zum Ende der Datei. Es
    zaehlt deshalb der Inhalt der Seiten nach den Kopfpaketen, nicht die
    Seitenkoepfe.
    """
    crc = length = 0
    headers: int | None = None          # noch ausstehende Kopfpakete
    with path.open("rb") as fh:
        while len(head := fh.read(27)) == 27 and head[:4] == b"OggS":
            lacing = fh.read(head[26])
            body = fh.read(sum(lacing))
            if headers is None:
                headers = (3 if body[1:7] == b"vorbis"
                           else 2 if body[:8] == b"OpusHead" else None)
                if headers is None:
                    return None
            if headers > 0:
                # Ein Paket endet mit einem Abschnitt unter 255 Bytes; die
                # Kopfpakete enden laut Spezifikation auch ihre Seite
                headers -= sum(1 for piece in lacing if piece < 255)
                continue
            crc = zlib.crc32(body, crc)
            length += len(body)
    return None if headers is None else f"{length}-{crc:08x}"


def format_crc(crc: int, uppercase: bool = True) -> str:
    text = f"{crc & 0xFFFFFFFF:08x}"
    return text.upper() if uppercase else text
