"""Rückgängig machen.

Vier Operationen lassen sich nicht aus den Dateien zurückrechnen: Nach dem
Umbenennen weiß niemand mehr, wie es vorher hieß, nach dem Tag-Schreiben
steht der alte Wert nirgends mehr, nach dem Verschieben in den
Ausgabeordner niemand, wo das Release herkam - und welche ``.nfo``,
``.sfv`` und ``.m3u`` das Programm angelegt hat und welche schon da waren,
sieht man ihnen auch nicht an. Alles wird deshalb protokolliert.

**Wo.** Nicht im Releaseverzeichnis - das wird ja selbst umbenannt und beim
nächsten ``--clean`` womöglich aufgeräumt. Stattdessen im Zustandsverzeichnis
des Benutzers (``$XDG_STATE_HOME`` oder ``~/.local/state``).

**Wie.** Die Rücknahme läuft in umgekehrter Reihenfolge und erst, nachdem
geprüft wurde, dass jedes Ziel noch da ist und jeder Ursprung frei. Ein
halbes Undo wäre schlimmer als keines.

**Alte Protokolle** bleiben lesbar. Was erst neuere Fassungen festhalten,
fehlt ihnen aber: Bis 0.28.7 standen Pfade so darin, wie sie auf der
Kommandozeile angegeben waren - relativ, ohne den Ordner, in dem das war.
Solche Einträge nimmt nur noch ``--force`` zurück. Und ohne Kennzeichen der
Aufnahme (siehe :func:`replaced_files`) lässt sich nicht erkennen, ob unter
dem Pfad inzwischen eine andere Datei liegt.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Iterable, Iterator, Optional, Sequence

try:
    import fcntl
except ImportError:                             # pragma: no cover - Windows
    fcntl = None

#: Mehr als das wird nicht aufgehoben - alte Eintraege verfallen. Ein
#: fertiges Release sind vier Eintraege.
MAX_ENTRIES = 200
JOURNAL_NAME = "undo.json"

#: Lesen, aendern, schreiben - immer am Stueck. Der Webdienst bedient
#: mehrere Sitzungen in Threads; zwei, die gleichzeitig ein Release
#: erstellten, lasen dasselbe Protokoll und schrieben es nacheinander
#: zurueck - die Eintraege der ersten waren dann weg.
_LOCK = threading.Lock()
#: Dasselbe zwischen Prozessen (Dienst und Kommandozeile teilen sich im
#: Container ein Protokoll) - siehe _locked. So lange wird gewartet; danach
#: geht es ohne Sperre weiter, denn das Protokoll darf nichts aufhalten.
LOCK_TIMEOUT = 10.0


class UndoError(Exception):
    pass


def journal_path() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state")
    return Path(base) / "mp3releaser" / JOURNAL_NAME


class Kind(Enum):
    RENAME = "rename"
    TAGS = "tags"
    #: in den Ausgabeordner geschoben - laeuft wie ein Umbenennen, nur ueber
    #: Ordnergrenzen und notfalls Dateisystemgrenzen hinweg
    MOVE = "move"
    #: .nfo, .sfv und .m3u angelegt - zurueckgenommen heisst: wieder entfernt
    CREATED = "created"

    @property
    def label(self) -> str:
        return {Kind.RENAME: "Umbenennungen",
                Kind.TAGS: "getaggte Dateien",
                Kind.MOVE: "Verschiebung(en) in den Ausgabeordner",
                Kind.CREATED: "erzeugte Datei(en)"}[self]


@dataclass
class Entry:
    """Ein ausgefuehrter Lauf - umbenannt oder getaggt."""

    timestamp: float
    release: str
    kind: Kind = Kind.RENAME
    #: (vorher, nachher), in Ausfuehrungsreihenfolge - beim Umbenennen
    moves: list[tuple[str, str]] = field(default_factory=list)
    #: Datei -> Feld -> vorheriger Wert - beim Taggen
    tags: dict[str, dict[str, str]] = field(default_factory=dict)
    #: Datei -> die geaenderten Tags, wie sie in der Datei standen (siehe
    #: tagstate). ``tags`` hat nur, was die Vorschau zeigt.
    states: dict[str, dict] = field(default_factory=dict)
    #: Datei -> SHA-256 des Inhalts beim Anlegen - bei erzeugten Dateien.
    #: Entfernt wird nur, was noch genau so aussieht.
    created: dict[str, str] = field(default_factory=dict)
    #: wie viele ``moves`` jeweils eine Stufe bilden: erst die Dateien, dann
    #: die CD-Ordner, dann der Releaseordner. Innerhalb einer Stufe geschah
    #: alles gleichzeitig - nur so ist ein Namenstausch zu verstehen.
    stages: list[int] = field(default_factory=list)
    #: im Dienst: wessen Lauf es war - siehe owner_of
    owner: str = ""

    @property
    def when(self) -> str:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(self.timestamp))

    @property
    def count(self) -> int:
        if self.kind is Kind.TAGS:
            return len(self.tags)
        if self.kind is Kind.CREATED:
            return len(self.created)
        return len(self.moves)

    def as_dict(self) -> dict:
        data = {"timestamp": self.timestamp, "release": self.release,
                "kind": self.kind.value,
                "moves": [list(move) for move in self.moves],
                "tags": self.tags}
        if self.created:
            data["created"] = self.created
        if self.states:
            data["states"] = self.states
        if self.stages:
            data["stages"] = self.stages
        if self.owner:
            data["owner"] = self.owner
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Entry":
        # "kind" fehlt in Protokollen aelterer Fassungen - die kannten nur
        # das Umbenennen.
        try:
            kind = Kind(data.get("kind", Kind.RENAME.value))
        except ValueError:
            kind = Kind.RENAME
        tags = data.get("tags") or {}
        created = data.get("created") or {}
        return cls(timestamp=float(data.get("timestamp", 0.0)),
                   release=str(data.get("release", "")),
                   kind=kind,
                   moves=[(str(a), str(b)) for a, b in data.get("moves", [])],
                   tags={str(path): {str(k): str(v) for k, v in values.items()}
                         for path, values in tags.items()
                         if isinstance(values, dict)},
                   created={str(path): str(digest)
                            for path, digest in created.items()},
                   states={str(path): dict(state) for path, state
                           in (data.get("states") or {}).items()},
                   stages=[int(n) for n in data.get("stages") or []],
                   owner=str(data.get("owner") or ""))

    def describe(self) -> str:
        return f"{self.when}  {self.release}  ({self.count} {self.kind.label})"


    def steps(self) -> list[dict[Path, Path]]:
        """Die Bewegungen Stufe fuer Stufe, vorher -> nachher.

        Protokolle vor 0.28.8 nennen die Stufen nicht. Sie ergeben sich dort
        aus der Tiefe der Pfade: Dateien liegen tiefer als ihr CD-Ordner,
        der tiefer als der Releaseordner. Von hinten gelesen beginnt also
        eine neue Stufe, wo es tiefer geht als bisher.
        """
        pairs = [(Path(src), Path(dst)) for src, dst in self.moves]
        if self.stages and sum(self.stages) == len(pairs):
            rest = iter(pairs)
            return [dict(next(rest) for _ in range(n)) for n in self.stages]
        stages: list[dict[Path, Path]] = []
        deepest = 0
        for src, dst in reversed(pairs):
            if len(src.parts) > deepest:
                deepest = len(src.parts)
                stages.append({})
            stages[-1][src] = dst
        return stages[::-1]


@contextmanager
def _locked(path: Optional[Path]) -> Iterator[None]:
    """Haelt das Protokoll fest, solange es gelesen, geaendert und geschrieben
    wird - gegen andere Threads und gegen andere Prozesse.

    Gesperrt wird eine eigene Datei daneben. Das Protokoll selbst taugt dazu
    nicht: ``save`` ersetzt es, und eine Sperre haengt an der alten Datei.
    """
    with _LOCK:
        handle = _acquire(path or journal_path())
        try:
            yield
        finally:
            if handle is not None:
                os.close(handle)        # gibt die Sperre frei


def _acquire(journal: Path) -> Optional[int]:
    if fcntl is None:                           # pragma: no cover - Windows
        return None
    try:
        journal.parent.mkdir(parents=True, exist_ok=True)
        handle = os.open(journal.with_name(f"{journal.name}.lock"),
                         os.O_RDWR | os.O_CREAT, 0o666)
    except OSError:
        return None
    deadline = time.monotonic() + LOCK_TIMEOUT
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except BlockingIOError:
            if time.monotonic() > deadline:
                return handle
            time.sleep(0.02)
        except OSError:                 # Dateisystem ohne Sperren
            return handle


def writable(path: Optional[Path] = None) -> bool:
    """Laesst sich das Protokoll schreiben - auch, wenn es noch keins gibt?"""
    target = path or journal_path()
    if target.exists() and not target.is_file():
        return False
    folder = target.parent
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    return folder.is_dir() and os.access(folder, os.W_OK)


def owner_of(token: str) -> str:
    """Womit das Protokoll einen Browser wiedererkennt.

    Nur der Fingerabdruck der Kennung: Wer das Protokoll liest, kann sich
    damit nicht fuer den Browser ausgeben.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def claim(entry: Entry, owner: str = "", path: Optional[Path] = None) -> bool:
    """Schreibt dazu, wem der Eintrag gehoert.

    ``False`` heisst: Er steht nicht im Protokoll, weil es sich nicht
    schreiben liess - dann laesst sich dieser Schritt nicht zuruecknehmen.
    """
    with _locked(path):
        entries = load(path)
        found = [e for e in entries if e.timestamp == entry.timestamp]
        if not found:
            return False
        if owner:
            for item in found:
                item.owner = owner
            try:
                save(entries, path)
            except OSError:
                return False
    return True


def load(path: Optional[Path] = None) -> list[Entry]:
    target = path or journal_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    entries: list[Entry] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        # Ein einzelner beschaedigter Eintrag (etwa eine Bewegung ohne Ziel)
        # darf das Protokoll nicht unlesbar machen - sonst liesse sich auch
        # alles andere darin nicht mehr zuruecknehmen.
        try:
            entries.append(Entry.from_dict(item))
        except (TypeError, ValueError, AttributeError):
            continue
    return entries


def save(entries: Iterable[Entry], path: Optional[Path] = None) -> Path:
    """Schreibt das Protokoll - erst daneben, dann an seinen Platz.

    Bricht das Schreiben ab (Absturz, voller Datentraeger), bleibt das alte
    Protokoll stehen. Vorher lag dann eine halbe Datei da, ``load`` las sie
    als leer, und nichts liess sich mehr zuruecknehmen.
    """
    target = path or journal_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    kept = list(entries)[-MAX_ENTRIES:]
    temporary = target.with_name(f".{target.name}.{os.getpid()}."
                                 f"{threading.get_ident()}.tmp")
    try:
        temporary.write_text(json.dumps([e.as_dict() for e in kept], indent=1),
                             encoding="utf-8")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def _absolute(path: Path | str) -> str:
    """Der Pfad, wie er ins Protokoll kommt - unabhaengig vom Arbeitsordner.

    "releaser rename album" stand als "album/..." darin. Zurueckgenommen aus
    einem anderen Ordner, traf das dessen "album".
    """
    return str(Path(path).absolute())


def _append(entry: Entry, path: Optional[Path]) -> Entry:
    with _locked(path):
        try:
            save(load(path) + [entry], path)
        except OSError:
            # Ein nicht schreibbares Protokoll darf die Arbeit nicht stoppen
            pass
    return entry


def amend(entry: Entry, path: Optional[Path] = None) -> None:
    """Uebernimmt einen geaenderten Eintrag ins Protokoll.

    Ist nichts mehr darin, was sich zuruecknehmen liesse, verschwindet er.
    """
    with _locked(path):
        entries = load(path)
        for index, known in enumerate(entries):
            if known.timestamp == entry.timestamp:
                # Der Besitzer kann inzwischen eingetragen sein (claim)
                entry.owner = entry.owner or known.owner
                entries[index:index + 1] = [entry] if entry.count else []
                break
        else:
            return
        try:
            save(entries, path)
        except OSError:
            pass


def record(moves: Iterable[tuple[Path, Path]], release: str,
           path: Optional[Path] = None,
           stages: Sequence[int] = ()) -> Optional[Entry]:
    """Haelt einen Umbenennungslauf fest. Ohne Bewegungen passiert nichts.

    ``stages`` nennt, wie viele der Bewegungen jeweils zusammen geschahen.
    """
    pairs = [(_absolute(src), _absolute(dst)) for src, dst in moves
             if src != dst]
    if not pairs:
        return None
    return _append(Entry(timestamp=time.time(), release=release,
                         kind=Kind.RENAME, moves=pairs,
                         stages=list(stages)), path)


def record_move(src: Path, dst: Path, release: str,
                path: Optional[Path] = None) -> Optional[Entry]:
    """Haelt das Verschieben in den Ausgabeordner fest."""
    if Path(src) == Path(dst):
        return None
    return _append(Entry(timestamp=time.time(), release=release,
                         kind=Kind.MOVE,
                         moves=[(_absolute(src), _absolute(dst))]), path)


def record_tags(previous: dict, release: str,
                path: Optional[Path] = None,
                states: Optional[dict[str, dict]] = None) -> Optional[Entry]:
    """Haelt die *vorherigen* Tagwerte fest, bevor geschrieben wird.

    ``previous`` bildet Dateipfad auf Feld und alten Wert ab. Nur geaenderte
    Felder gehoeren hinein - alles andere zurueckzuschreiben waere unnoetig
    und wuerde Dateien anfassen, die niemand veraendert hat. ``states`` nennt
    dazu je Datei, was wirklich darin stand (:func:`tagstate.capture`).
    """
    cleaned = {_absolute(file): dict(values) for file, values in previous.items()
               if values}
    if not cleaned:
        return None
    return _append(Entry(timestamp=time.time(), release=release,
                         kind=Kind.TAGS, tags=cleaned,
                         states={_absolute(file): state for file, state
                                 in (states or {}).items()}), path)


def fingerprint(path: Path) -> str:
    """SHA-256 des Dateiinhalts - woran eine erzeugte Datei erkannt wird."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def record_created(files: Iterable[Path], release: str,
                   path: Optional[Path] = None) -> Optional[Entry]:
    """Haelt die frisch angelegten Begleitdateien fest.

    Nur Dateien, die es vorher *nicht* gab, gehoeren hinein - der Aufrufer
    sortiert die anderen aus. Eine vorhandene ``.nfo``, die neu geschrieben
    wurde, darf die Ruecknahme nicht loeschen: Sie war vorher schon da.
    """
    created: dict[str, str] = {}
    for file in files:
        try:
            created[_absolute(file)] = fingerprint(Path(file))
        except OSError:
            continue
    if not created:
        return None
    return _append(Entry(timestamp=time.time(), release=release,
                         kind=Kind.CREATED, created=created), path)


def changed_files(entry: Entry) -> list[Path]:
    """Erzeugte Dateien, die seitdem jemand veraendert hat - sie bleiben."""
    changed: list[Path] = []
    for file, digest in entry.created.items():
        target = Path(file)
        try:
            if target.is_file() and fingerprint(target) != digest:
                changed.append(target)
        except OSError:
            changed.append(target)
    return changed


def detail(entry: Entry) -> str:
    """Was die Ruecknahme genau tut - fuer den Bestaetigungsdialog."""
    if entry.kind is Kind.CREATED:
        # Der Ordner einmal, darunter die Namen: Volle Pfade liefen im
        # Dialog aus dem Bild, samt dem Hinweis dahinter.
        changed = set(changed_files(entry))
        place = release_place(entry)
        root = place[0] if place else None
        lines = [f"  in {root}:"] if root else []
        for file in entry.created:
            path = Path(file)
            name = path.relative_to(root).as_posix() if root else file
            note = ("   (verändert – bleibt)" if path in changed
                    else "   (gibt es nicht mehr)" if not path.exists() else "")
            lines.append(f"    {name}{note}")
        return "\n".join(lines)
    if entry.moves:
        return "\n".join(f"  {dst}\n     ->  {src}" for src, dst in entry.moves)
    # Pseudofelder wie "#containers" sind Buchhaltung, kein Tag
    return "\n".join(
        f"  {Path(file).name}: "
        + ", ".join(k for k in values if not k.startswith("#"))
        for file, values in entry.tags.items())


def produce_hint(moved: bool) -> str:
    """In welcher Reihenfolge ↶ ein fertiges Release zuruecknimmt.

    Steht nach "Release erstellen" in allen Oberflaechen - deshalb hier,
    an einer Stelle.
    """
    steps = ["die erzeugten Dateien", "die Umbenennung", "die Tags"]
    if moved:
        steps.insert(0, "das Verschieben")
    return "erst " + ", dann ".join(steps)


def last(path: Optional[Path] = None) -> Optional[Entry]:
    entries = load(path)
    return entries[-1] if entries else None


def _forward(path: Path, stages: Iterable[dict[Path, Path]]) -> Path:
    """Wo eine Datei heute liegt, wenn spaetere Umbenennungen sie mitgenommen haben.

    Eine Datei wird zuerst umbenannt, dann ihr CD-Ordner, dann das
    Wurzelverzeichnis. Der protokollierte Zielpfad der Datei zeigt deshalb auf
    einen Ordner, den es so nicht mehr gibt.

    Je Stufe greift nur eine Bewegung: Haben a und b die Namen getauscht,
    liegt a danach unter b - und nicht, nach beiden Bewegungen, wieder unter a.
    """
    for stage in stages:
        for place in (path, *path.parents):
            if place in stage:
                path = stage[place] / path.relative_to(place)
                break
    return path


def release_place(entry: Entry) -> Optional[tuple[Path, Path]]:
    """Wo der Releaseordner nach der Ruecknahme liegt - und wo jetzt.

    Rueckgabe ``(danach, jetzt)``, ``None`` bei Tag-Laeufen oder wenn sich
    der Ordner nicht ausmachen laesst. Gebraucht von den Oberflaechen: Sie
    zeigen nach der Ruecknahme den Ordner, in dem das Release wieder liegt,
    statt zur Wurzel zu springen.

    Beim Umbenennen traegt der Eintrag den *neuen* Ordnernamen; die
    Bewegung mit diesem Ziel ist die des Wurzelordners. Wurde er nicht
    umbenannt (nur Dateien), ist es der Ordner dieses Namens ueber den
    Dateien.
    """
    if entry.kind is Kind.CREATED:
        # Die Dateien liegen im Releaseordner oder einem CD-Ordner darin
        for file in entry.created:
            for parent in Path(file).parents:
                if parent.name == entry.release:
                    return parent, parent
        return None
    if entry.kind is Kind.TAGS or not entry.moves:
        return None
    if entry.kind is Kind.MOVE:
        src, dst = entry.moves[-1]
        return Path(src), Path(dst)
    for src, dst in entry.moves:
        if Path(dst).name == entry.release:
            return Path(src), _forward(Path(src), entry.steps())
    for parent in Path(entry.moves[0][0]).parents:
        if parent.name == entry.release:
            return parent, parent
    return None


def still_there(entries: list[Entry]) -> list[Entry]:
    """Die Eintraege, von deren Dateien noch etwas da ist.

    Fertige Releases bleiben selten im Ausgabeordner: Jemand schiebt sie
    weiter oder loescht sie. Ein solcher Eintrag laesst sich nie mehr
    zuruecknehmen - und stand als neuester allen aelteren im Weg.

    Ein Eintrag nennt die Pfade von damals; spaetere Laeufe haben die Dateien
    weiterbewegt. Gesucht wird deshalb, wo sie heute laegen, nicht unter dem
    alten Pfad - dort kann laengst ein anderes Release liegen.
    """
    later: list[dict[Path, Path]] = []
    alive: list[Entry] = []
    for entry in reversed(entries):
        steps = entry.steps()
        if steps:
            targets = [_forward(dst, steps[index + 1:])
                       for index, stage in enumerate(steps)
                       for dst in stage.values()]
        else:
            targets = [Path(file) for file in (*entry.tags, *entry.created)]
        # Ein relativer Pfad (vor 0.28.8) sagt nicht, wo die Datei liegt -
        # was zufaellig unter ihm zu finden ist, ist nicht gemeint
        if any(target.is_absolute() and os.path.lexists(_forward(target, later))
               for target in targets):
            alive.append(entry)
        later = steps + later
    alive.reverse()
    return alive


def check(entry: Entry) -> list[str]:
    """Was einer Ruecknahme im Weg steht - leere Liste heisst: sie kann laufen."""
    blocking, missing = _problems(entry)
    return blocking + missing


def _problems(entry: Entry, replaced: Optional[list[Path]] = None
              ) -> tuple[list[str], list[str]]:
    """Was im Weg steht: was sie verhindert, und was ``force`` uebergeht.

    ``replaced`` erspart es, dafuer jede Datei ein zweites Mal zu lesen.
    """
    if entry.kind is Kind.CREATED:
        # Nichts haelt die Ruecknahme auf: Was fehlt, ist schon weg, und was
        # veraendert wurde, bleibt liegen (siehe changed_files). Sonst
        # blockierte eine von Hand ergaenzte .nfo die Ruecknahme von
        # Umbenennung und Tags dahinter.
        return [], _relative(entry)
    if entry.kind is Kind.TAGS:
        if replaced is None:
            replaced = replaced_files(entry)
        return [], (_relative(entry)
                    + [f"nicht mehr vorhanden: {file}"
                       for file in entry.tags if not Path(file).is_file()]
                    + [f"dort liegen inzwischen andere Audiodaten: {file}"
                       for file in replaced])

    from .naming import _same_entry

    blocking: list[str] = []
    missing = _relative(entry)
    steps = entry.steps()
    for index, stage in enumerate(steps):
        # Bis diese Stufe dran ist, sind die spaeteren zurueckgenommen. Wo
        # etwas *heute* liegt, sagt der Weg durch sie hindurch.
        later = steps[index + 1:]
        freed = set(stage.values())
        for src, dst in stage.items():
            location = _forward(dst, later)
            # lexists: Auch eine Verknuepfung ins Leere ist noch da. Bis
            # 0.28.9 machte das Umbenennen selbst welche daraus, und eine
            # einzige hielt die Ruecknahme auf.
            if not os.path.lexists(location):
                missing.append(f"nicht mehr vorhanden: {location}")
            # Der alte Name muss frei sein - oder von einer Datei belegt, die
            # selbst gerade weicht (zwei haben ihre Namen getauscht)
            origin = _forward(src, later)
            if (src not in freed and os.path.lexists(origin)
                    and not _same_entry(location, origin)):
                blocking.append(f"Ursprung ist belegt: {origin}")
    return blocking, missing


def _relative(entry: Entry) -> list[str]:
    """Eintraege vor 0.28.8 nennen Pfade so, wie sie angegeben waren."""
    paths = [p for move in entry.moves for p in move]
    if all(Path(p).is_absolute() for p in (*paths, *entry.tags, *entry.created)):
        return []
    return ["ohne vollständigen Pfad protokolliert (Fassung vor 0.28.8) - nur "
            "mit --force und nur aus dem Ordner, in dem das Kommando lief"]


def replaced_files(entry: Entry) -> list[Path]:
    """Getaggte Dateien, unter deren Pfad inzwischen eine andere Aufnahme liegt.

    Verglichen werden die Audiodaten, nicht die Datei: Wer seitdem mit einem
    anderen Programm nachgetaggt hat, darf trotzdem zurueck. In eine andere
    Aufnahme gehoeren die alten Tags aber nicht.
    """
    from .checksums import audio_fingerprint
    from .tagwriter import AUDIO_FIELD

    replaced: list[Path] = []
    for file, values in entry.tags.items():
        target, known = Path(file), values.get(AUDIO_FIELD)
        if not known or not target.is_file():
            continue
        try:
            same = audio_fingerprint(target) == known
        except OSError:
            same = False
        if not same:
            replaced.append(target)
    return replaced


def undo(entry: Entry, path: Optional[Path] = None,
         force: bool = False) -> list[tuple[Path, Path]]:
    """Nimmt einen Lauf zurueck und entfernt ihn aus dem Protokoll.

    Umgekehrte Reihenfolge: zuerst das Wurzelverzeichnis, dann die
    CD-Ordner, zuletzt die Dateien - genau andersherum als beim Umbenennen.
    Scheitert ein Schritt, steht alles wieder da wie vor dem Versuch.

    ``force`` nimmt zurueck, was noch da ist. Ueberschrieben wird auch damit
    nichts.
    """
    replaced = replaced_files(entry)
    blocking, missing = _problems(entry, replaced)
    if blocking or (missing and not force):
        raise UndoError("; ".join(blocking + missing))

    if entry.kind is Kind.TAGS:
        done = _undo_tags(entry, skip=replaced)
        _forget(entry, path)
        return done
    if entry.kind is Kind.CREATED:
        done, failed = _remove_created(entry)
        if failed:
            # Der Eintrag bleibt, aber nur mit dem, was noch zu tun ist
            entry.created = {file: digest for file, digest
                             in entry.created.items() if file in failed}
            amend(entry, path)
            raise UndoError(
                "nicht entfernt: "
                + "; ".join(f"{Path(file).name} ({reason})"
                            for file, reason in failed.items())
                + " - lässt sich erneut versuchen")
        _forget(entry, path)
        return done

    from .naming import rename_stages
    from .output import move_path

    steps = entry.steps()
    back = [[(dst, src) for src, dst in stage.items()
             if os.path.lexists(_forward(dst, steps[index + 1:]))]
            for index, stage in enumerate(steps)]
    back.reverse()
    if entry.kind is Kind.MOVE:
        for stage in back:
            for target, origin in stage:
                origin.parent.mkdir(parents=True, exist_ok=True)
                # Kann ueber Dateisystemgrenzen gegangen sein (zwei Volumes im
                # Container) - dann geht der Rueckweg nur per Kopie.
                move_path(target, origin)
    else:
        place = release_place(entry)
        rename_stages(back, place[1] if place else None)

    _forget(entry, path)
    return [pair for stage in back for pair in stage]


def _forget(entry: Entry, path: Optional[Path]) -> None:
    with _locked(path):
        remaining = [e for e in load(path) if e.timestamp != entry.timestamp]
        try:
            save(remaining, path)
        except OSError:
            pass


def _remove_created(entry: Entry) -> tuple[list[tuple[Path, Path]],
                                           dict[str, str]]:
    """Entfernt die erzeugten Dateien, die noch so aussehen wie angelegt.

    Zurueckgegeben wird (Datei, Datei) je entfernter Datei, und was sich
    nicht entfernen liess, mit dem Grund. Fehlende und veraenderte stehen in
    keiner der beiden Listen - der Aufrufer erfaehrt sie ueber
    :func:`changed_files`, bevor er zuruecknimmt.
    """
    done: list[tuple[Path, Path]] = []
    failed: dict[str, str] = {}
    for file, digest in entry.created.items():
        target = Path(file)
        try:
            if not target.is_file() or fingerprint(target) != digest:
                continue
            target.unlink()
        except FileNotFoundError:
            continue
        except OSError as exc:
            failed[file] = exc.strerror or str(exc)
            continue
        done.append((target, target))
    return done, failed


def _undo_tags(entry: Entry,
               skip: Sequence[Path] = ()) -> list[tuple[Path, Path]]:
    """Schreibt die alten Werte zurueck - in die Dateien, die noch da sind,
    ohne die in ``skip``.

    Zurueckgegeben wird (Datei, Datei) je wiederhergestellter Datei - so hat
    der Aufrufer dieselbe Form wie beim Umbenennen.
    """
    from .tagwriter import write_values

    done: list[tuple[Path, Path]] = []
    for file, values in entry.tags.items():
        target = Path(file)
        if not target.is_file() or target in skip:
            continue
        if write_values(target, values, state=entry.states.get(file)):
            done.append((target, target))
    return done
