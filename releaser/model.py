"""Datenmodell einer Release.

Bewusst frei von Audio-/Tag-Bibliotheken: der Metadaten-Layer erzeugt diese
Objekte, der SKL-Renderer konsumiert sie. Dadurch bleibt der Renderer ohne
mutagen testbar.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Track:
    no: int
    title: str
    seconds: float = 0.0
    disc: int = 1
    path: Optional[str] = None
    size_bytes: int = 0

    #: abweichender Artist dieses Tracks (Sampler). Leer = Artist der Release.
    #: Steht am Ende, damit bestehende positionale Aufrufe gueltig bleiben.
    artist: str = ""

    #: technische Werte, vom Audio-Layer gefuellt
    bitrate: Optional[int] = None
    samplerate: Optional[int] = None
    channel_mode: Optional[str] = None
    vbr: bool = False

    #: von Hand gesetzter Dateiname ohne Endung. Leer = aus dem Dateimuster.
    #: Steht am Ende, damit positionale Aufrufe gueltig bleiben.
    manual_stem: str = ""

    #: Der Track stammt aus einem CUE, ``path`` ist das Image dazu - auch
    #: dann, wenn es nur diesen einen Track enthaelt (Release.images)
    from_cue: bool = False


@dataclass
class Disc:
    number: int = 1
    title: Optional[str] = None
    year: Optional[int] = None
    tracks: list[Track] = field(default_factory=list)

    @property
    def seconds(self) -> float:
        return sum(t.seconds for t in self.tracks)

    @property
    def size_bytes(self) -> int:
        return sum(t.size_bytes for t in self.tracks)

    def directory(self, root):
        """Verzeichnis, in dem die Dateien dieser CD liegen.

        Verteilen sie sich auf mehrere (ein Ordner "Bonus" daneben), das
        gemeinsame darueber - frueher galt der Ordner des ersten Tracks, und
        die M3U brach am ersten Track ausserhalb davon ab. Fallback auf
        ``root``, wenn kein Track einen Pfad hat.
        """
        import os
        from pathlib import Path

        parents = {str(Path(t.path).parent) for t in self.tracks if t.path}
        if not parents:
            return Path(root)
        if len(parents) == 1:
            return Path(parents.pop())
        try:
            return Path(os.path.commonpath(parents))
        except ValueError:          # absolute und relative Pfade gemischt
            return Path(root)


#: So heißt ein Sampler im Artist-Feld - verglichen ohne Groß/Klein
VA_NAMES: frozenset[str] = frozenset({
    "va", "v.a.", "v/a", "various", "various artist", "various artists"})

#: Trenner der Artists eines Split-Releases im Artist-Feld: "A / B / C".
#: Mit Leerzeichen, damit "AC/DC" ein Artist bleibt.
SPLIT_SEPARATOR = " / "


def is_various(name: str) -> bool:
    """Meint dieser Artist einen Sampler ("VA", "Various Artists")?"""
    return (name or "").strip().lower() in VA_NAMES


def is_split(name: str) -> bool:
    """Ist das ein Split-Release im Sinne des Artist-Felds ("A / B")?"""
    return SPLIT_SEPARATOR in (name or "")


@dataclass
class Release:
    artist: str = ""
    album: str = ""
    year: Optional[int] = None

    genre: str = ""
    subgenre: str = ""
    style: str = ""
    language: str = ""
    country: str = ""
    company: str = ""
    catalog_no: str = ""
    release_type: str = ""          # Album, Single, Maxi, EP ...
    source: str = ""                # CDDA, WEB, Vinyl ...
    audio_format: str = ""          # MP3, FLAC, EAC3 ...

    ripper: str = ""
    supplier: str = ""
    grabber: str = ""
    encoder: str = ""

    release_date: str = ""
    store_date: str = ""
    liveset_date: str = ""

    url: str = ""
    url2: str = ""
    release_counter: str = ""
    released_with: str = ""
    album_addition: str = ""        # z. B. "(CDS)" -> #Albwthadd
    dirname: str = ""               # Verzeichnisname der Release -> #Fullrelease

    notes: list[str] = field(default_factory=list)
    group_news: list[str] = field(default_factory=list)

    discs: list[Disc] = field(default_factory=list)

    # technische Gesamtwerte (vom Audio-Layer gesetzt)
    bitrate: Optional[int] = None
    samplerate: Optional[int] = None
    bits_per_sample: Optional[int] = None
    channel_mode: str = ""
    vbr: bool = False
    vbr_string: str = ""
    flac_compression: Optional[float] = None

    #: Quelle fuer Verzeichnis- und Dateinamen (``#Source`` in den Mustern).
    #: Bewusst ein eigenes Feld neben ``source``, das nur in die .nfo geht:
    #: "Vinyl (180 g)" im NFO und "VINYL" im Ordnernamen sind verschiedene
    #: Angaben, und keine darf die andere stillschweigend ausfuellen.
    dir_source: str = ""

    # ---------------------------------------------------------------- helpers

    @property
    def tracks(self) -> list[Track]:
        return [t for d in self.discs for t in d.tracks]

    @property
    def images(self) -> frozenset[str]:
        """Pfade der Dateien, die ein CUE beschreibt.

        Sie behalten ihren Namen, denn das CUE verweist mit ``FILE`` darauf,
        und bekommen nur Albumfelder als Tags. Frueher galt als Image, was
        mehrere Tracks hat - ein CUE mit einem einzigen Track fiel durch und
        passte nach dem Umbenennen nicht mehr.
        """
        paths = [t.path for t in self.tracks if t.path]
        return frozenset(
            {path for path, count in Counter(paths).items() if count > 1}
            | {t.path for t in self.tracks if t.path and t.from_cue})

    @property
    def multi_disc(self) -> bool:
        return len(self.discs) > 1

    @property
    def total_tracks(self) -> int:
        return len(self.tracks)

    @property
    def seconds(self) -> float:
        return sum(d.seconds for d in self.discs)

    @property
    def size_bytes(self) -> int:
        return sum(d.size_bytes for d in self.discs)

    @property
    def size_mb(self) -> float:
        return self.size_bytes / (1024 * 1024)

    @property
    def multi_artist(self) -> bool:
        """Stehen die Artists je Track für sich - VA, Split, DJ-Mix?

        Dann zeigt die Trackliste "Artist - Titel", Dateinamen tragen den
        Artist des Tracks, und beim Taggen bleibt er erhalten. Ein Album mit
        Gastauftritten ("Band feat. X") ist keins: Dort enthält jeder
        Track-Artist den des Releases.
        """
        if is_various(self.artist) or is_split(self.artist):
            return True
        base = (self.artist or "").strip().lower()
        return any(t.artist and base not in t.artist.lower()
                   for t in self.tracks)

    @property
    def release_name(self) -> str:
        """'Artist - Album' - die Basis fuer #Release / #Releasenc."""
        if self.artist and self.album:
            return f"{self.artist} - {self.album}"
        return self.artist or self.album

    @property
    def full_name(self) -> str:
        """Kompletter Releasename im Verzeichnis-Stil, Fallback auf Artist - Album."""
        return self.dirname or self.release_name

    def disc(self, number: int) -> Optional[Disc]:
        for d in self.discs:
            if d.number == number:
                return d
        return None
