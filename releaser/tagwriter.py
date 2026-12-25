"""Tags schreiben.

Wie beim Umbenennen gilt: erst ein Plan, dann die Ausführung. ``plan_tags()``
liest die vorhandenen Tags, berechnet die Sollwerte und liefert eine Liste von
Feldänderungen — ohne eine Datei anzufassen. Erst ``apply_tags()`` schreibt.

Die Sollwerte entstehen aus dem ``Release``-Modell, nicht aus den Dateien.
Damit ist das Schreiben der Gegenlauf zum Scannen: was der Scanner
zusammengeführt und korrigiert hat, landet zurück in den Dateien.

Formate: MP3 (ID3v2 plus optional ID3v1), FLAC (Vorbis-Comments), MP4/M4A
(iTunes-Atoms). Rohe EC-3-Streams können keine Tags tragen — sie werden
übersprungen und gemeldet, nicht stillschweigend ignoriert.
"""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import tagstate
from .audio import AudioError, AudioInfo, read_file
from .audio.base import apply_ape_tags
from .model import Disc, Release, Track, is_various
from .tagstate import APE_KEYS, ID3_KEYS, MP4_KEYS, VORBIS_KEYS
from .text import CharCase

#: Normalisierte Feldnamen. Jeder Writer bildet sie auf sein Format ab.
FIELDS: tuple[str, ...] = (
    "title", "artist", "albumartist", "album", "date", "genre",
    "comment", "tracknumber", "discnumber",
)

#: Felder, die ein CUE-Image nicht bekommt: es enthaelt viele Tracks, und
#: deren Titel und Nummern stehen im CUE.
IMAGE_EXEMPT: frozenset[str] = frozenset({"title", "tracknumber"})

#: Aenderungen im Plan, die kein Feld betreffen, sondern einen ganzen
#: Tag-Block einer MP3 - und das, was "vorher restlos entfernen" mitnimmt.
ID3V1, APEV2, LYRICS3, OTHER = "ID3v1", "APEv2", "Lyrics3", "übrige"

#: normalisierter Feldname -> Feld im Lyrics3v2-Block
LYRICS_FIELDS: tuple[str, ...] = ("title", "artist", "album", "comment")

#: Felder, deren Schreibweise die Charcase-Regel nicht anfasst. Das Original
#: hatte dafür eine eigene Option ("dont touch Comment tag's charcase field").
CHARCASE_EXEMPT: frozenset[str] = frozenset({"comment", "date",
                                             "tracknumber", "discnumber"})


@dataclass
class TagProfile:
    charcase: CharCase = CharCase.UNCHANGED
    fields: frozenset[str] = frozenset(FIELDS)

    #: fester Kommentartext für alle Dateien
    comment: str = ""
    #: Label/Company statt des freien Texts in den Kommentar schreiben
    label_in_comment: bool = False
    #: Katalognummer ans Album anhängen
    catalog_in_album: bool = False
    #: freier Zusatz hinter dem Albumnamen, z. B. "CDDA"
    album_addition: str = ""

    #: "3/12" statt "3"
    write_totals: bool = True
    #: auch bei Einzel-CD eine Disc-Nummer schreiben
    write_disc_for_single: bool = False
    #: ID3v1.1 zusätzlich schreiben
    write_id3v1: bool = True
    #: 3 oder 4 - ID3v2.3 wird von älterer Software besser verstanden
    id3v2_version: int = 4
    #: vorhandene Tags vorher restlos entfernen
    strip_existing: bool = False
    #: Genrenamen auf die kanonische ID3v1-Schreibweise bringen
    normalise_genre: bool = True
    #: zusätzlich APEv2 schreiben (MP3)
    write_apev2: bool = False
    #: zusätzlich Lyrics3v2 schreiben (MP3)
    write_lyrics3: bool = False


@dataclass
class TagChange:
    path: Path
    field: str
    old: str
    new: str


@dataclass
class TagPlan:
    changes: list[TagChange] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    #: Pfad -> vollständige Sollwerte, von apply_tags verwendet
    targets: dict[Path, dict[str, str]] = field(default_factory=dict)
    #: wofuer der Plan berechnet wurde
    profile: Optional[TagProfile] = None
    #: der Rueckgaengig-Eintrag, nachdem der Plan ausgefuehrt wurde
    journal: Optional[object] = None

    @property
    def files(self) -> list[Path]:
        """Die Dateien, die geschrieben werden - nur die mit Aenderungen."""
        changing = {change.path for change in self.changes}
        return [path for path in self.targets if path in changing]


# ---------------------------------------------------------------- Sollwerte


def _pair(number: Optional[int], total: Optional[int], write_totals: bool) -> str:
    if not number:
        return ""
    if write_totals and total:
        return f"{number}/{total}"
    return str(number)


def _strip_suffix(value: str, addition: str) -> str:
    """Entfernt ein bereits vorhandenes ``(addition)`` am Ende, unabhängig von
    der Schreibweise."""
    if not addition:
        return value
    suffix = f"({addition})".lower()
    stripped = value.rstrip()
    if stripped.lower().endswith(suffix):
        return stripped[:-len(suffix)].rstrip()
    return value


def _append_once(value: str, addition: str) -> str:
    if not addition:
        return value
    return f"{_strip_suffix(value, addition)} ({addition})".strip()


def desired_tags(release: Release, disc: Disc, track: Track,
                 profile: TagProfile) -> dict[str, str]:
    """Sollwerte eines Tracks, bereits in normalisierter Form."""
    comment = release.company if profile.label_in_comment else profile.comment
    write_disc = release.multi_disc or profile.write_disc_for_single

    # Zusätze vom gelesenen Albumnamen abtrennen, bevor die Schreibweisenregel
    # greift. Sonst würde ein zweiter Lauf aus "(CDDA)" ein "(Cdda)" machen und
    # den Zusatz anschließend erneut anhängen.
    album = release.album
    if profile.catalog_in_album and release.catalog_no:
        album = _strip_suffix(album, release.catalog_no)
    album = _strip_suffix(album, profile.album_addition)

    values = {
        "title": track.title,
        "artist": track.artist or release.artist,
        # Ein Sampler heisst im Artist-Feld "VA" (so steht es im
        # Verzeichnisnamen), im Tag aber so, wie Abspieler ihn erwarten
        "albumartist": ("Various Artists" if is_various(release.artist)
                        else release.artist),
        "album": album,
        "date": str(release.year or disc.year or ""),
        "genre": release.genre,
        "comment": comment,
        "tracknumber": _pair(track.no, len(disc.tracks), profile.write_totals),
        "discnumber": _pair(disc.number, len(release.discs),
                            profile.write_totals and release.multi_disc)
        if write_disc else "",
    }

    exempt = set(CHARCASE_EXEMPT)
    if profile.normalise_genre and values.get("genre"):
        from .genres import normalise

        canonical, number, _warning = normalise(values["genre"])
        values["genre"] = canonical
        if number is not None:
            # ID3v1 kennt Genres nur als Zahl, und mutagen findet die Zahl nur
            # bei exakter Schreibweise. Wuerde die Schreibweisenregel hier
            # zugreifen, waere das Genre in ID3v1 wieder verloren (255).
            exempt.add("genre")

    out: dict[str, str] = {}
    for name in FIELDS:
        if name not in profile.fields:
            continue
        value = values.get(name, "")
        if value and name not in exempt:
            value = profile.charcase.apply(value)
        out[name] = value

    # Zusätze erst nach der Schreibweisenregel anhängen - "CDDA" soll "CDDA"
    # bleiben und nicht zu "Cdda" werden.
    if "album" in out:
        if profile.catalog_in_album and release.catalog_no:
            out["album"] = _append_once(out["album"], release.catalog_no)
        out["album"] = _append_once(out["album"], profile.album_addition)
    return out


def current_tags(info: AudioInfo,
                 profile: Optional[TagProfile] = None) -> dict[str, str]:
    """Vorhandene Tags einer Datei in derselben normalisierten Form.

    Der Ist-Zustand, unabhaengig vom Profil: Frueher fiel die Gesamtzahl hier
    schon weg, wenn sie nicht geschrieben werden sollte - "1" war dann gleich
    "1", und das "1/12" in der Datei blieb trotz ``--no-totals`` stehen.

    Was nur ersatzweise gelesen wurde, zaehlt als leer (siehe
    ``AudioInfo.borrowed``).
    """
    values = {
        "title": info.title,
        "artist": info.artist,
        "albumartist": info.album_artist,
        "album": info.album,
        "date": str(info.year or ""),
        "genre": info.genre,
        "comment": info.comment,
        "tracknumber": _pair(info.track_no, info.total_tracks, True),
        "discnumber": _pair(info.disc_no, info.total_discs, True),
    }
    return {name: "" if name in info.borrowed else value
            for name, value in values.items()}


# ------------------------------------------------------------------ Planung


def plan_tags(release: Release, profile: Optional[TagProfile] = None) -> TagPlan:
    """Berechnet alle Tag-Änderungen, ohne eine Datei anzufassen."""
    profile = profile or TagProfile()
    plan = TagPlan(profile=profile)

    # Bei einem CUE-Image zeigen mehrere Tracks auf dieselbe Datei. Sie
    # bekommt nur, was fuer das ganze Album gilt - frueher landeten Titel und
    # Nummer des *letzten* Tracks darin, und jede Aenderung stand mehrfach im
    # Plan.
    images = release.images
    seen: set[str] = set()

    for disc in release.discs:
        for track in disc.tracks:
            if not track.path:
                plan.warnings.append(
                    f"Track {disc.number}-{track.no} hat keinen Dateipfad")
                continue
            if track.path in seen:
                continue
            seen.add(track.path)
            path = Path(track.path)
            if path.suffix.lower() not in WRITERS:
                plan.skipped.append(path)
                plan.warnings.append(
                    f"{path.name}: {path.suffix} kann keine Tags tragen")
                continue
            try:
                info = read_file(path)
            except AudioError as exc:
                plan.warnings.append(str(exc))
                continue

            if profile.normalise_genre and release.genre:
                from .genres import normalise

                warning = normalise(release.genre)[2]
                if warning and warning not in plan.warnings:
                    plan.warnings.append(warning)

            target = desired_tags(release, disc, track, profile)
            if track.path in images:
                for name in IMAGE_EXEMPT:
                    target.pop(name, None)
                if "artist" in target:
                    target["artist"] = target.get("albumartist", "") \
                        or release.artist
                plan.warnings.append(
                    f"{path.name}: CUE-Image - nur Albumfelder geschrieben, "
                    "Titel und Tracknummern stehen im CUE")
            plan.targets[path] = target
            existing = current_tags(info, profile)
            for name, new in target.items():
                old = existing.get(name, "")
                if old != new:
                    plan.changes.append(TagChange(path, name, old, new))
            _plan_blocks(plan, path, target, profile)
    return plan


def _plan_blocks(plan: TagPlan, path: Path, target: dict[str, str],
                 profile: TagProfile) -> None:
    """Was ausser den Feldern noch geschrieben wuerde.

    Die Zusatztags einer MP3 fehlten frueher im Plan. Stimmten die Felder
    schon, hiess es "nichts zu tun" - "Release erstellen" liess einen
    gewuenschten APEv2-Block dann weg, und die Kommandozeile legte ihn an,
    ohne dass die Vorschau es zeigte oder ``undo`` davon wusste.
    """
    def add(name: str, old: str, new: str) -> None:
        plan.changes.append(TagChange(path, name, old, new))

    mp3 = path.suffix.lower() == ".mp3"
    if profile.strip_existing:
        gone, big = _others(path, target, profile)
        if gone:
            add(OTHER, ", ".join(gone), "")
        if big:
            plan.warnings.append(
                f"{path.name}: {', '.join(big)} wird entfernt und kommt mit "
                "der Rücknahme nicht zurück - zu groß für das Protokoll")
    if not mp3:
        return

    changed = any(change.path == path for change in plan.changes)
    tags = tagstate.load_id3(path)
    block = tagstate.id3v1_block(path)
    if not profile.write_id3v1:
        if block and not profile.strip_existing:
            add(ID3V1, "vorhanden", "")
    elif not block:
        if changed or tags:
            add(ID3V1, "", "neu")
    elif not changed and _id3v1_values(block) != _id3v1_values(_id3v1(tags)):
        add(ID3V1, "abweichend", "wie ID3v2")

    if profile.write_apev2:
        ape = _load_ape(path)
        stale = {APE_KEYS[name][0] for name in _ape_stale(ape, target)}
        if ape is None:
            if stale:
                add(APEV2, "", "neu")
        elif stale:
            add(APEV2, "abweichend", ", ".join(sorted(stale)))
    if profile.write_lyrics3:
        from . import lyrics3

        present = lyrics3.block(path)
        try:
            new = lyrics3.build(_lyrics_values(target), existing=(
                lyrics3.parse(present) if present else ()))
        except lyrics3.Lyrics3Error as exc:
            plan.warnings.append(f"{path.name}: Lyrics3-Block bleibt, wie er "
                                 f"ist - {exc}")
        else:
            if present and present != new:
                add(LYRICS3, "abweichend", "wie ID3v2")
            elif not present and any(_lyrics_values(target).values()):
                add(LYRICS3, "", "neu")


def _id3v1(tags) -> bytes:
    from mutagen.id3 import MakeID3v1

    return MakeID3v1(tags)


def _id3v1_values(block: bytes) -> dict[str, str]:
    """Der Inhalt - ob mit Nullen oder Leerzeichen aufgefuellt, ist egal."""
    from mutagen.id3 import ParseID3v1

    return {key: str(frame) for key, frame in (ParseID3v1(block) or {}).items()}


def _load_ape(path: Path):
    from mutagen.apev2 import APENoHeaderError, APEv2

    try:
        return APEv2(path)
    except APENoHeaderError:
        return None


def _ape_stale(ape, target: dict[str, str]) -> set[str]:
    """Welche Felder im APEv2-Block noch nicht dem Sollwert entsprechen."""
    info = AudioInfo(Path())
    apply_ape_tags(ape, info)
    existing = current_tags(info)
    return {name for name, value in target.items() if existing[name] != value}


def _lyrics_values(target: dict[str, str]) -> dict[str, str]:
    return {name: target[name] for name in LYRICS_FIELDS if name in target}


def _others(path: Path, target: dict[str, str],
            profile: TagProfile) -> tuple[list[str], list[str]]:
    """Was "vorher restlos entfernen" ausser den Zielfeldern mitnimmt - und
    was davon zu gross ist, um es fuer eine Ruecknahme aufzuheben."""
    def rest(native, table) -> list:
        """(Schluessel, Wert) ohne die, die danach wieder dastehen"""
        written = {key.lower() for name, value in target.items() if value
                   for key in table[name]}
        return [(key, value) for key, value in native
                if key.split(":")[0].lower() not in written]

    def size(value) -> int:
        if isinstance(value, list):
            return max(map(size, value), default=0)
        value = getattr(value, "data", getattr(value, "value", value))
        return len(value) if isinstance(value, (str, bytes)) else 0

    suffix = path.suffix.lower()
    if suffix == ".mp3":
        from . import lyrics3

        found = rest(tagstate.load_id3(path).items(), ID3_KEYS)
        ape, block = _load_ape(path), lyrics3.block(path)
        if ape is not None:
            found += (rest(ape.items(), APE_KEYS) if profile.write_apev2
                      else [(APEV2, max(ape.values(), key=size, default=""))])
        if block and not profile.write_lyrics3:
            found.append((LYRICS3, ""))
        elif block:
            with suppress(lyrics3.Lyrics3Error):
                if any(code == b"LYR" for code, _d in lyrics3.parse(block)):
                    found.append(("Liedtext", ""))
        if tagstate.id3v1_block(path) and not profile.write_id3v1:
            found.append((ID3V1, ""))
    elif suffix in (".mpc", ".mp+"):
        from mutagen.musepack import Musepack

        found = rest((Musepack(path).tags or {}).items(), APE_KEYS)
    elif suffix in (".m4a", ".mp4", ".m4b"):
        from mutagen.mp4 import MP4

        found = rest((MP4(path).tags or {}).items(), MP4_KEYS)
    else:
        found = rest(tagstate.open_vorbis(path).tags or [], VORBIS_KEYS)
    names = list(dict.fromkeys(key.rstrip(":") for key, _value in found))
    return names, [key.rstrip(":") for key, value in found
                   if size(value) > tagstate.LARGEST]


def format_plan(plan: TagPlan, root: Optional[Path] = None) -> str:
    lines: list[str] = []
    by_file: dict[Path, list[TagChange]] = {}
    for change in plan.changes:
        by_file.setdefault(change.path, []).append(change)

    for path, changes in by_file.items():
        name = path.relative_to(root) if root and path.is_relative_to(root) else path.name
        lines.append(f"  {name}")
        for change in changes:
            old = change.old or "-"
            new = change.new or "-"
            lines.append(f"      {change.field:<12} {old}  ->  {new}")
    if not lines:
        lines.append("  (nichts zu tun)")
    for warning in plan.warnings:
        lines.append(f"  ! {warning}")
    return "\n".join(lines)


# ---------------------------------------------------------------- Ausführung


def apply_tags(plan: TagPlan, profile: Optional[TagProfile] = None,
               journal: bool = True) -> list[Path]:
    """Schreibt die Sollwerte in die Dateien, an denen sich etwas aendert.

    Hier - und nicht in der Dienstschicht - werden die alten Werte
    protokolliert: das ist die einzige Stelle, durch die jedes Schreiben
    muss. In der Schicht darueber haette es jeder Aufrufer umgehen koennen,
    der ``apply_tags`` direkt nimmt.

    Felder, die laut Plan schon stimmen, bleiben unangetastet. Frueher wurden
    sie mit dem normalisierten Wert ueberschrieben: Aus dem Datum
    "2026-03-14" wurde "2026", von zwei Artists blieb der erste - ohne dass
    die Vorschau es zeigte oder die Ruecknahme es wiederherstellen konnte.
    """
    profile = profile or plan.profile or TagProfile()
    if plan.profile is not None and profile != plan.profile:
        # Mit anderen Einstellungen als geplant: Die Zusatztags haengen davon
        # ab, und auch sie gehoeren ins Protokoll
        plan.changes = [c for c in plan.changes if c.field in FIELDS]
        for path, target in plan.targets.items():
            _plan_blocks(plan, path, target, profile)
    changing: dict[Path, set[str]] = {}
    for change in plan.changes:
        changing.setdefault(change.path, set()).add(change.field)
    if journal:
        plan.journal = _record_previous(plan, profile)
    written: list[Path] = []
    for path in plan.files:
        values, writer = plan.targets[path], WRITERS[path.suffix.lower()]
        # Wird vorher alles entfernt, muss auch alles wieder hinein
        keep = (frozenset() if profile.strip_existing
                else frozenset(values) - changing.get(path, set()))
        writer(path, values, profile, keep)
        written.append(path)
    return written


#: Pseudofeld im Rueckgaengig-Protokoll: welche Tag-Bloecke am Dateiende
#: vorher existierten. Beginnt mit "#", damit es mit keinem echten Feld
#: verwechselt wird.
CONTAINERS_FIELD = "#containers"
#: Pseudofeld: woran sich die Aufnahme wiedererkennen laesst. Unter dem Pfad
#: kann inzwischen eine andere liegen - siehe undo.replaced_files.
AUDIO_FIELD = "#audio"


def trailing_containers(path: Path) -> set[str]:
    """Welche Tag-Bloecke am Ende einer MP3 stehen: id3v1, apev2, lyrics3."""
    from .checksums import audio_bounds

    notes = audio_bounds(path).notes
    return {name for name, marker in (("id3v1", "ID3v1"), ("apev2", "APE"),
                                      ("lyrics3", "Lyrics3"))
            if any(marker in note for note in notes)}


def write_values(path: Path, values: dict[str, str],
                 profile: Optional[TagProfile] = None,
                 state: Optional[dict] = None) -> bool:
    """Schreibt genau die uebergebenen Felder. Rueckgabe: ob es ein Format war,
    das Tags tragen kann.

    Mit ``state`` kommt stattdessen der gesicherte Zustand zurueck, wie er in
    der Datei stand (:mod:`releaser.tagstate`). Protokolle vor 0.28.8 haben
    keinen; fuer sie bleibt es bei den Werten aus der Vorschau.

    Enthaelt ``values`` das Pseudofeld fuer die Tag-Bloecke, wird der
    damalige Zustand auch dort wiederhergestellt: Bloecke, die vorher nicht
    da waren, verschwinden wieder.
    """
    target = Path(path)
    writer = WRITERS.get(target.suffix.lower())
    if writer is None:
        return False

    if state:
        tagstate.restore(target, state)
        return True

    values = dict(values)
    containers = values.pop(CONTAINERS_FIELD, None)
    if containers is None:
        writer(target, values, profile or TagProfile())
        return True

    before = {c for c in containers.split(",") if c}
    writer(target, values, TagProfile(write_id3v1="id3v1" in before))
    if "apev2" not in before:
        from mutagen.apev2 import delete as delete_ape

        delete_ape(target)
    if "lyrics3" not in before:
        from . import lyrics3

        lyrics3.remove(target)
    return True


def _record_previous(plan: TagPlan, profile: TagProfile):
    """Haelt fest, was der Lauf aendert, bevor er es tut.

    Zweifach: die Werte aus der Vorschau, fuer die Anzeige und fuer aeltere
    Fassungen, und der Zustand in der Datei, aus dem die Ruecknahme schoepft.
    Dazu, welche Aufnahme es ist.
    """
    from .checksums import audio_fingerprint

    previous: dict[str, dict[str, str]] = {}
    for change in plan.changes:
        previous.setdefault(str(change.path), {})[change.field] = change.old
    if not previous:
        return None
    states: dict[str, dict] = {}
    for name, values in previous.items():
        path, target = Path(name), plan.targets[Path(name)]
        states[name] = tagstate.capture(
            path, [f for f in values if f in FIELDS],
            everything=profile.strip_existing,
            ape=target if profile.write_apev2 else (),
            lyrics=profile.write_lyrics3, version=profile.id3v2_version)
        if name.lower().endswith(".mp3"):
            values[CONTAINERS_FIELD] = ",".join(
                sorted(trailing_containers(path)))
        values[AUDIO_FIELD] = audio_fingerprint(path)

    from . import undo

    # Der Releasename dient nur der Anzeige im Protokoll
    folders = {Path(name).parent.name for name in previous}
    release = folders.pop() if len(folders) == 1 else "mehrere Ordner"
    return undo.record_tags(previous, release, states=states)


def _split_pair(value: str) -> tuple[Optional[int], Optional[int]]:
    if not value:
        return None, None
    head, _, tail = value.partition("/")
    return (int(head) if head.strip().isdecimal() else None,
            int(tail) if tail.strip().isdecimal() else None)


#: Kein Feld ist auszulassen
NOTHING: frozenset[str] = frozenset()


def write_mp3(path: Path, values: dict[str, str], profile: TagProfile,
              keep: frozenset[str] = NOTHING) -> None:
    """``keep`` nennt die Felder, die schon stimmen und so bleiben, wie sie in
    der Datei stehen. Die Zusatztags (APEv2, Lyrics3v2) bekommen trotzdem
    alles - sie entstehen womoeglich gerade erst."""
    from mutagen.id3 import (
        COMM, TALB, TCON, TDRC, TIT2, TPE1, TPE2, TPOS, TRCK,
    )

    if profile.strip_existing:
        # Ueber die Datei, nicht ueber ein ID3-Objekt: ein leeres ``ID3()``
        # (Datei ganz ohne Tag) kennt keinen Dateinamen, und ``delete`` brach
        # dann mit einem TypeError ab. "Restlos" heisst ausserdem: auch
        # APEv2 und Lyrics3v2 gehen, nicht nur ID3.
        from mutagen.apev2 import delete as delete_ape
        from mutagen.id3 import delete as delete_id3

        from . import lyrics3

        lyrics3.remove(path)
        delete_ape(path)
        delete_id3(path, delete_v1=True, delete_v2=True)

    tags = tagstate.load_id3(path)
    frames = {
        "title": TIT2, "artist": TPE1, "albumartist": TPE2, "album": TALB,
        "genre": TCON, "date": TDRC, "tracknumber": TRCK, "discnumber": TPOS,
    }
    for name, frame_class in frames.items():
        if name not in values or name in keep:
            continue
        value = values[name]
        tags.delall(frame_class.__name__)
        if value:
            tags.add(frame_class(encoding=3, text=value))

    if "comment" in values and "comment" not in keep:
        tags.delall("COMM")
        if values["comment"]:
            tags.add(COMM(encoding=3, lang="eng", desc="",
                          text=values["comment"]))

    # Die übliche Reihenfolge am Dateiende ist [Lyrics3v2][APEv2][ID3v1].
    # Deshalb erst die Altformate schreiben und ID3v1 zuletzt anhängen -
    # mutagen setzt es immer an das Dateiende.
    tagstate.save_id3(tags, path, profile.id3v2_version, v1=0)

    if profile.write_lyrics3:
        from . import lyrics3

        # Nur die gewaehlten Felder - ein Feld, das nicht zur Auswahl gehoert,
        # wurde sonst geleert
        wanted = _lyrics_values(values)
        with suppress(lyrics3.Lyrics3Error):    # steht als Warnung im Plan
            if any(wanted.values()) or lyrics3.block(path):
                lyrics3.write(path, wanted)
    if profile.write_apev2:
        _write_apev2(path, values)
    if profile.write_id3v1:
        tagstate.save_id3(tags, path, profile.id3v2_version, v1=2)


def _fill_ape(tags, values: dict[str, str],
              keep: frozenset[str] = NOTHING) -> None:
    for name, (key, *others) in APE_KEYS.items():
        if name not in values or name in keep:
            continue
        for known in (key, *others):
            if known in tags:
                del tags[known]
        if values[name]:
            tags[key] = values[name]


def _write_apev2(path: Path, values: dict[str, str]) -> None:
    from mutagen.apev2 import APEv2

    ape = _load_ape(path)
    stale = _ape_stale(ape, values)
    if not stale:
        return
    ape = APEv2() if ape is None else ape
    _fill_ape(ape, {name: values[name] for name in stale})
    ape.save(path)


def _write_vorbis_like(audio, values: dict[str, str], profile: TagProfile,
                       keep: frozenset[str] = NOTHING) -> None:
    """Vorbis-Comments schreiben - gleich fuer FLAC, Ogg Vorbis und Opus."""
    if profile.strip_existing:
        audio.delete()

    for name, keys in VORBIS_KEYS.items():
        if name not in values or name in keep:
            continue
        # Auch die Ersatzschluessel: Neben "tracktotal" schreiben manche
        # Programme "totaltracks". Blieb es stehen, las der Scanner dort die
        # alte Gesamtzahl.
        for key in keys:
            if key in audio:
                del audio[key]
        parts = [values[name]]
        if name in ("tracknumber", "discnumber"):
            # Vorbis trennt Nummer und Gesamtzahl in eigene Felder
            parts = [str(n or "") for n in _split_pair(values[name])]
        for key, value in zip(keys, parts):
            if value:
                audio[key] = value

    audio.save()


def write_flac(path: Path, values: dict[str, str], profile: TagProfile,
               keep: frozenset[str] = NOTHING) -> None:
    from mutagen.flac import FLAC

    _write_vorbis_like(FLAC(path), values, profile, keep)


def write_ogg(path: Path, values: dict[str, str], profile: TagProfile,
              keep: frozenset[str] = NOTHING) -> None:
    from mutagen.oggvorbis import OggVorbis

    _write_vorbis_like(OggVorbis(path), values, profile, keep)


def write_opus(path: Path, values: dict[str, str], profile: TagProfile,
               keep: frozenset[str] = NOTHING) -> None:
    from mutagen.oggopus import OggOpus

    _write_vorbis_like(OggOpus(path), values, profile, keep)


def write_musepack(path: Path, values: dict[str, str], profile: TagProfile,
                   keep: frozenset[str] = NOTHING) -> None:
    """Musepack traegt APEv2 - dieselbe Abbildung wie beim MP3-Zusatztag."""
    from mutagen.musepack import Musepack

    audio = Musepack(path)
    if audio.tags is None:
        audio.add_tags()
    if profile.strip_existing:
        audio.delete()
        audio.add_tags()
    _fill_ape(audio.tags, values, keep)
    audio.save()


def write_mp4(path: Path, values: dict[str, str], profile: TagProfile,
              keep: frozenset[str] = NOTHING) -> None:
    from mutagen.mp4 import MP4

    audio = MP4(path)
    if audio.tags is None:
        audio.add_tags()
    if profile.strip_existing:
        audio.tags.clear()

    for name, (atom,) in MP4_KEYS.items():
        if name not in values or name in keep:
            continue
        value: object = values[name]
        if name in ("tracknumber", "discnumber"):
            number, total = _split_pair(values[name])
            value = (number, total or 0) if number else ""
        if value:
            audio.tags[atom] = [value]
        elif atom in audio.tags:
            del audio.tags[atom]

    audio.save()


#: Endung -> Writer. Was hier fehlt, kann keine Tags tragen.
WRITERS: dict[str, Callable[..., None]] = {
    ".mp3": write_mp3,
    ".flac": write_flac,
    ".ogg": write_ogg,
    ".oga": write_ogg,
    ".opus": write_opus,
    ".mpc": write_musepack,
    ".mp+": write_musepack,
    ".m4a": write_mp4,
    ".mp4": write_mp4,
    ".m4b": write_mp4,
}

#: Endungen, die gelesen, aber nicht beschrieben werden koennen - rohe
#: Bitstroeme ohne Tag-Container.
TAGLESS_EXTENSIONS: frozenset[str] = frozenset({".ec3", ".eac3"})
