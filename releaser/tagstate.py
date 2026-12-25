"""Tags sichern und zuruecklegen, wie sie in der Datei stehen.

Das Undo-Protokoll hielt frueher nur fest, was die Vorschau zeigt: vom Datum
"2026-03-14" das Jahr, von zwei Artists den ersten. Zurueck kam deshalb nicht
der alte Zustand, sondern ein aehnlicher. Hier werden die betroffenen Felder im
Original gesichert - mit allen Werten, Schluesseln und Zusatzangaben, je
Tag-Format und bei MP3 je Tag-Block.

Gesichert wird nur, was der Tag-Lauf anfasst (:func:`capture`), und nur das
kommt zurueck (:func:`restore`). Was ein anderes Programm seitdem in andere
Felder geschrieben hat, bleibt.

Das Ergebnis ist reines JSON: Es steht im Undo-Protokoll.
"""

from __future__ import annotations

from base64 import b64decode, b64encode
from io import BytesIO
from pathlib import Path
from typing import Iterable, Optional

from .checksums import is_id3v1

#: normalisierter Feldname -> Schluessel in der Datei. Der erste wird
#: geschrieben, die weiteren liest der Scanner als Ersatz - sie gehoeren zum
#: selben Feld und verschwinden, wenn es geschrieben wird.
VORBIS_KEYS: dict[str, tuple[str, ...]] = {
    "title": ("title",), "artist": ("artist",),
    "albumartist": ("albumartist",), "album": ("album",),
    "genre": ("genre",), "comment": ("comment",), "date": ("date", "year"),
    "tracknumber": ("tracknumber", "tracktotal", "totaltracks"),
    "discnumber": ("discnumber", "disctotal", "totaldiscs"),
}
APE_KEYS: dict[str, tuple[str, ...]] = {
    "title": ("Title",), "artist": ("Artist",),
    "albumartist": ("Album Artist",), "album": ("Album",),
    "genre": ("Genre",), "comment": ("Comment",), "date": ("Year", "Date"),
    "tracknumber": ("Track", "Tracktotal"), "discnumber": ("Disc", "Disctotal"),
}
ID3_KEYS: dict[str, tuple[str, ...]] = {
    "title": ("TIT2",), "artist": ("TPE1",), "albumartist": ("TPE2",),
    "album": ("TALB",), "genre": ("TCON",), "comment": ("COMM",),
    "date": ("TDRC",), "tracknumber": ("TRCK",), "discnumber": ("TPOS",),
}
MP4_KEYS: dict[str, tuple[str, ...]] = {
    "title": ("\xa9nam",), "artist": ("\xa9ART",), "albumartist": ("aART",),
    "album": ("\xa9alb",), "genre": ("\xa9gen",), "comment": ("\xa9cmt",),
    "date": ("\xa9day",), "tracknumber": ("trkn",), "discnumber": ("disk",),
}

#: Groessere Einzelangaben - eingebettete Cover - kommen nicht ins Protokoll.
#: Es wird bei jedem Blick auf ↶ ganz gelesen; ein paar Alben mit Covern je
#: Track machten daraus Hunderte Megabyte. Der Plan sagt es vorher.
LARGEST = 64 * 1024


def _keys(table: dict[str, tuple[str, ...]], fields: Iterable[str]) -> list[str]:
    return [key for name in fields for key in table.get(name, ())]


def _pack(data: bytes) -> str:
    return b64encode(data).decode("ascii")


# ------------------------------------------------------------------- Vorbis


def open_vorbis(path: Path):
    suffix = path.suffix.lower()
    if suffix == ".flac":
        from mutagen.flac import FLAC

        return FLAC(path)
    if suffix == ".opus":
        from mutagen.oggopus import OggOpus

        return OggOpus(path)
    from mutagen.oggvorbis import OggVorbis

    return OggVorbis(path)


def _capture_vorbis(path: Path, fields: Iterable[str], everything: bool) -> dict:
    audio = open_vorbis(path)
    pairs = list(audio.tags or [])
    drop = set(_keys(VORBIS_KEYS, fields))
    if everything:
        drop |= {key.lower() for key, _value in pairs}
    return {"vorbis": [[key, value] for key, value in pairs
                       if key.lower() in drop and len(value) <= LARGEST],
            "drop": sorted(drop), "block": audio.tags is not None}


def _restore_vorbis(path: Path, state: dict) -> None:
    audio = open_vorbis(path)
    if audio.tags is None:
        audio.add_tags()
    for key in state["drop"]:
        if key in audio.tags:
            del audio.tags[key]
    # Als Paare angehaengt, nicht ueber den Schluessel gesetzt: So behaelt
    # auch "ARTIST" seine Schreibweise
    for key, value in state["vorbis"]:
        audio.tags.append((key, value))
    if not audio.tags and not state["block"]:
        audio.delete()
    else:
        audio.save()


# -------------------------------------------------------------------- APEv2


def _pack_ape(tags, keys: Iterable[str]) -> str:
    """Die genannten Felder als eigener kleiner APEv2-Block."""
    from mutagen.apev2 import APEv2

    part = APEv2()
    for key in keys:
        if key in tags and len(tags[key].value) <= LARGEST:
            part[key] = tags[key]
    if not len(part):
        return ""
    buffer = BytesIO()
    part.save(buffer)
    return _pack(buffer.getvalue())


def _unpack_ape(tags, packed: str, drop: Iterable[str]) -> None:
    from mutagen.apev2 import APEv2

    for key in drop:
        if key in tags:
            del tags[key]
    if packed:
        for key, value in APEv2(BytesIO(b64decode(packed))).items():
            tags[key] = value


def _capture_musepack(path: Path, fields: Iterable[str],
                      everything: bool) -> dict:
    from mutagen.musepack import Musepack

    tags = Musepack(path).tags
    drop = _keys(APE_KEYS, fields)
    if tags is None:
        return {"ape": "", "drop": drop, "block": False}
    if everything:
        drop = list(dict.fromkeys([*drop, *tags.keys()]))
    return {"ape": _pack_ape(tags, drop), "drop": drop, "block": True}


def _restore_musepack(path: Path, state: dict) -> None:
    from mutagen.musepack import Musepack

    audio = Musepack(path)
    if audio.tags is None:
        audio.add_tags()
    _unpack_ape(audio.tags, state["ape"], state["drop"])
    if not len(audio.tags) and not state["block"]:
        audio.delete()
    else:
        audio.save()


# ---------------------------------------------------------------------- MP4


def _mp4_value(value) -> Optional[object]:
    """Ein einzelner Wert als JSON - ``None``, wenn er zu gross ist."""
    if isinstance(value, bytes):            # Cover und freie Felder
        if len(value) > LARGEST:
            return None
        return {"bytes": _pack(bytes(value)),
                "cover": getattr(value, "imageformat", None),
                "form": getattr(value, "dataformat", None),
                "version": getattr(value, "version", 0)}
    if isinstance(value, tuple):
        return {"tuple": list(value)}
    return value


def _mp4_native(value):
    from mutagen.mp4 import MP4Cover, MP4FreeForm

    if not isinstance(value, dict):
        return value
    if "tuple" in value:
        return tuple(value["tuple"])
    data = b64decode(value["bytes"])
    if value["cover"] is not None:
        return MP4Cover(data, value["cover"])
    if value["form"] is not None:
        return MP4FreeForm(data, value["form"], value["version"])
    return data


def _capture_mp4(path: Path, fields: Iterable[str], everything: bool) -> dict:
    from mutagen.mp4 import MP4

    tags = MP4(path).tags
    drop = _keys(MP4_KEYS, fields)
    if everything and tags is not None:
        drop = list(dict.fromkeys([*drop, *tags.keys()]))
    atoms: dict[str, object] = {}
    for key in drop:
        if tags is None or key not in tags:
            continue
        value = tags[key]
        if isinstance(value, list):
            items = [_mp4_value(item) for item in value]
            if None not in items:
                atoms[key] = items
        else:                               # "cpil" & Co. sind keine Listen
            atoms[key] = {"plain": value}
    return {"mp4": atoms, "drop": drop, "block": tags is not None}


def _restore_mp4(path: Path, state: dict) -> None:
    from mutagen.mp4 import MP4

    audio = MP4(path)
    if audio.tags is None:
        audio.add_tags()
    for key in state["drop"]:
        if key in audio.tags:
            del audio.tags[key]
    for key, value in state["mp4"].items():
        audio.tags[key] = (value["plain"] if isinstance(value, dict)
                           else [_mp4_native(item) for item in value])
    if not audio.tags and not state["block"]:
        audio.delete()
    else:
        audio.save()


# ---------------------------------------------------------------------- MP3


def load_id3(path: Path, with_v1: bool = True):
    """Der ID3-Tag einer Datei - ein leerer, wenn sie keinen hat.

    Was nur im ID3v1-Block steht, nimmt mutagen mit hinein - so sieht es auch
    der Scanner. ``with_v1=False`` liest nur, was wirklich in ID3v2 steht.
    """
    from mutagen.id3 import ID3, ID3NoHeaderError

    try:
        return ID3(path, load_v1=with_v1)
    except ID3NoHeaderError:
        return ID3()


def save_id3(tags, path: Path, version: int, v1: int) -> None:
    """Speichert als ID3v2.3 oder ID3v2.4.

    mutagen haelt alles in den Feldern von v2.4. ID3v2.3 kennt aber kein
    ``TDRC``: Das Jahr steht dort in ``TYER``, und Abspieler, die sich an die
    aeltere Fassung halten, fanden es sonst nicht. Mehrere Werte bleiben
    getrennt - mutagen machte aus zwei Artists sonst einen, "Alt/Gast".
    """
    swapped = []
    if version == 3:
        from mutagen.id3 import ID3

        older = ID3()
        for name in ("TDRC", "TDOR", "TIPL", "TMCL"):
            for frame in tags.getall(name):
                older.add(frame)
                swapped.append(frame)
            tags.delall(name)
        older.update_to_v23()
        older = list(older.values())
        for frame in older:
            tags.add(frame)
    tags.save(path, v2_version=version, v1=v1, v23_sep=None)
    if swapped:
        for frame in older:
            tags.delall(frame.HashKey)
        for frame in swapped:
            tags.add(frame)


def id3v1_block(path: Path) -> bytes:
    """Die letzten 128 Bytes, wenn sie ein ID3v1-Tag sind."""
    with path.open("rb") as handle:
        size = handle.seek(0, 2)
        handle.seek(max(0, size - 131))
        tail = handle.read(131)
    return tail[-128:] if is_id3v1(tail) else b""


def _capture_mp3(path: Path, fields: Iterable[str], everything: bool,
                 ape: Iterable[str], lyrics: bool, version: int) -> dict:
    from mutagen.apev2 import APENoHeaderError, APEv2
    from mutagen.id3 import ID3

    from . import lyrics3

    tags = load_id3(path, with_v1=False)
    drop = _keys(ID3_KEYS, fields)
    if everything or (tags.size and tags.version[1] != version):
        # Beim Wechsel zwischen v2.3 und v2.4 wird jedes Feld umgeschrieben,
        # auch eines, das der Plan nicht nennt
        drop += tags.keys()
    # Was bisher nur im ID3v1-Block stand, wandert beim Schreiben nach ID3v2
    drop += [key for key in load_id3(path) if key not in tags]
    large = {frame.HashKey for frame in tags.values()
             if len(getattr(frame, "data", b"")) > LARGEST}
    drop = [key for key in dict.fromkeys(drop) if key not in large]
    part = ID3()
    for key in drop:
        for frame in tags.getall(key):
            part.add(frame)
    packed = ""
    if part:
        buffer = BytesIO()
        part.save(buffer, v1=0, padding=lambda info: 0)
        packed = _pack(buffer.getvalue())
    state: dict = {"id3": packed, "drop": drop,
                   # 0: die Datei hatte gar keinen ID3v2-Tag
                   "version": tags.version[1] if tags.size else 0,
                   "id3v1": _pack(id3v1_block(path))}

    if everything or ape:
        try:
            block = APEv2(path)
        except APENoHeaderError:
            block = None
        keys = _keys(APE_KEYS, ape)
        if everything and block is not None:
            keys = list(dict.fromkeys([*keys, *block.keys()]))
        state["ape"] = {"block": block is not None, "drop": keys,
                        "ape": _pack_ape(block, keys) if block else ""}
    if everything or lyrics:
        state["lyrics3"] = _pack(lyrics3.block(path))
    return state


def _restore_mp3(path: Path, state: dict) -> None:
    from mutagen.apev2 import APENoHeaderError, APEv2, delete as delete_ape
    from mutagen.id3 import ID3, delete as delete_id3

    from . import lyrics3

    tags = load_id3(path, with_v1=False)
    for key in state["drop"]:
        tags.delall(key)
    if state["id3"]:
        for frame in ID3(BytesIO(b64decode(state["id3"]))).values():
            tags.add(frame)

    # Reihenfolge wie beim Schreiben: ID3v1 weg, davor die Zusatztags, ID3v1
    # wieder ans Ende
    if not tags and not state["version"]:
        delete_id3(path, delete_v1=True, delete_v2=True)
    else:
        save_id3(tags, path, 3 if state["version"] == 3 else 4, v1=0)

    if "lyrics3" in state:
        lyrics3.replace(path, b64decode(state["lyrics3"]))
    if "ape" in state:
        saved = state["ape"]
        if not saved["block"]:
            delete_ape(path)
        else:
            try:
                block = APEv2(path)
            except APENoHeaderError:
                block = APEv2()
            _unpack_ape(block, saved["ape"], saved["drop"])
            block.save(path)
    if state["id3v1"]:
        with path.open("ab") as handle:
            handle.write(b64decode(state["id3v1"]))


# -------------------------------------------------------------- Schnittstelle


def capture(path: Path, fields: Iterable[str], everything: bool = False,
            ape: Iterable[str] = (), lyrics: bool = False,
            version: int = 4) -> dict:
    """Der Zustand der Felder ``fields``, bevor sie geschrieben werden.

    ``everything`` fuer den Fall, dass vorher alle Tags entfernt werden.
    ``ape`` und ``lyrics`` gelten den Zusatztags einer MP3: welche Felder im
    APEv2-Block geschrieben werden, ob der Lyrics3-Block es wird und in
    welcher Fassung von ID3v2.
    """
    path, fields = Path(path), list(fields)
    suffix = path.suffix.lower()
    if suffix == ".mp3":
        return _capture_mp3(path, fields, everything, list(ape), lyrics,
                            version)
    if suffix in (".flac", ".ogg", ".oga", ".opus"):
        return _capture_vorbis(path, fields, everything)
    if suffix in (".mpc", ".mp+"):
        return _capture_musepack(path, fields, everything)
    return _capture_mp4(path, fields, everything)


def restore(path: Path, state: dict) -> None:
    """Legt zurueck, was :func:`capture` gesichert hat."""
    path = Path(path)
    if "vorbis" in state:
        _restore_vorbis(path, state)
    elif "mp4" in state:
        _restore_mp4(path, state)
    elif "id3" in state:
        _restore_mp3(path, state)
    else:
        _restore_musepack(path, state)
