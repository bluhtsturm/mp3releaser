"""Zustand und Aktionen einer grafischen Oberfläche.

Diese Schicht enthält alles, was ein Fenster tut - nur ohne Fenster: welcher
Ordner gerade offen ist, welches Release geladen wurde, welche Felder geändert
wurden, welche Schaltflächen benutzbar sind und was beim Klicken passiert.

Der Sinn ist derselbe wie bei :mod:`releaser.service`: Die Desktop-Anwendung
und die Weboberfläche sollen sich nicht nur ähnlich verhalten, sondern gleich.
Was hier nicht steht, driftet auseinander. Zusätzlich lässt sich das gesamte
Verhalten ohne Grafikumgebung prüfen - die GTK- beziehungsweise
Browser-Schicht darüber bleibt reine Darstellung.

Alles, was Daten verändert, läuft auch hier zweistufig: erst ein Plan, den
die Oberfläche anzeigt, dann die Ausführung auf ausdrückliche Anweisung.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from hashlib import sha256
from pathlib import Path
from typing import Callable, Iterable, Optional

from . import service
from .browse import AccessError, Entry, LocalSource, Source
from .fields import FieldView, build_views, group_views, overflow_warnings
from .model import Release
from .naming import NamingProfile, RenamePlan
from .provenance import OriginMap
from .skl import Template
from .tags import Settings
from .tagwriter import TagPlan, TagProfile


#: Rueckgabe von AppState._existing_ancestor: der Pfad fehlt nicht, er ist
#: unzulaessig oder unlesbar
_NOT_MISSING = object()


def _token(parts: list[str]) -> str:
    """Kurze Kennung eines Inhalts. Dateinamen koennen Bytes enthalten, die
    kein UTF-8 sind - die Kennung ist immer reines ASCII."""
    digest = sha256("\n".join(parts).encode("utf-8", "surrogateescape"))
    return digest.hexdigest()[:16]


class Level(Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass
class Message:
    level: Level
    text: str


class Action(Enum):
    """Was die Oberfläche anbietet. Namen sind Schaltflächen."""

    OPEN = "open"
    RELOAD = "reload"
    PREVIEW_TAGS = "preview_tags"
    APPLY_TAGS = "apply_tags"
    PREVIEW_RENAME = "preview_rename"
    APPLY_RENAME = "apply_rename"
    BUILD = "build"
    #: alles in einem Schritt - siehe AppState.produce
    PRODUCE = "produce"

    @property
    def label(self) -> str:
        return {
            Action.OPEN: "Öffnen",
            Action.RELOAD: "Neu einlesen",
            Action.PREVIEW_TAGS: "Tags vorschauen",
            Action.APPLY_TAGS: "Tags schreiben",
            Action.PREVIEW_RENAME: "Umbenennen vorschauen",
            Action.APPLY_RENAME: "Umbenennen",
            Action.BUILD: "Dateien erzeugen",
            Action.PRODUCE: "Release erstellen",
        }[self]


@dataclass
class AppState:
    """Der gesamte Zustand eines Fensters."""

    source: Source = field(default_factory=LocalSource)
    naming: NamingProfile = field(default_factory=NamingProfile)
    tags: TagProfile = field(default_factory=TagProfile)
    build_options: service.BuildOptions = field(default_factory=service.BuildOptions)

    #: linke Seite
    current_path: Optional[str] = None
    entries: list[Entry] = field(default_factory=list)
    #: das Verzeichnis, dessen Inhalt die Auswahl zeigt. ``current_path``
    #: zeigt nach dem Einlesen auf das Release selbst; als Startverzeichnis
    #: gespeichert wird aber der Ordner, in dem man sich bewegt.
    listed_path: Optional[str] = None
    #: wird beim Start geöffnet, sofern gesetzt - siehe :meth:`show_start`
    start_path: Optional[str] = None
    #: wohin "Release erstellen" das fertige Release schiebt - als Pfad der
    #: Quelle (lokal der echte Pfad, im Container "ausgang/fertig"). Leer:
    #: das Release bleibt, wo es ist. Siehe :meth:`set_output`.
    output_path: Optional[str] = None
    #: das Verzeichnismuster, solange ein von Hand gesetzter Name an seiner
    #: Stelle steht - siehe set_literal_dirname
    usual_dir_pattern: Optional[str] = None
    #: aus welcher Datei die Einstellungen stammen; dorthin speichert die
    #: Desktop-Anwendung auch wieder
    config_path: Optional[Path] = None
    #: die angeklickte Zeile - getrennt vom geöffneten Verzeichnis, weil man
    #: einen Ordner auswählen kann, ohne ihn zu öffnen
    selected_path: Optional[str] = None

    #: rechte Seite
    release: Optional[Release] = None
    root: Optional[Path] = None
    origins: OriginMap = field(default_factory=OriginMap)
    template: Optional[Template] = None
    template_path: Optional[Path] = None

    #: geänderte Felder, solange nicht geschrieben
    modified: set[str] = field(default_factory=set)

    rename_plan: Optional[RenamePlan] = None
    tag_plan: Optional[TagPlan] = None

    messages: list[Message] = field(default_factory=list)

    #: "global" - jeder Eintrag im Protokoll ist zuruecknehmbar (eine Person
    #: am eigenen Rechner). "session" - nur, was diese Sitzung oder frueher
    #: derselbe Browser getan hat (ein Dienst, den mehrere benutzen).
    undo_scope: str = "global"
    #: woran das Protokoll den Browser erkennt - siehe undo.owner_of
    undo_owner: str = ""
    #: Zeitstempel der Protokolleintraege, die diese Sitzung angelegt hat
    own_entries: list[float] = field(default_factory=list)
    #: wird nach jeder Zustandsänderung gerufen - die Oberfläche zeichnet neu
    on_change: Optional[Callable[[], None]] = None

    # ------------------------------------------------------------ Schreibrecht

    @property
    def writable(self) -> bool:
        """Darf im geoeffneten Release geschrieben werden?

        Ein Einhaengepunkt kann als nur lesend erklaert sein (``:ro``). Das
        muss die Anwendung selbst beachten: Der Kernel wuerde es zwar auch
        abweisen, aber erst mitten im Vorgang und mit einem Systemfehler -
        statt vorher, mit einer Meldung, die sagt, warum.
        """
        from .browse import MountedSource

        if not isinstance(self.source, MountedSource) or not self.current_path:
            return True
        try:
            return self.source.is_writable(self.current_path)
        except AccessError:
            return False

    def _refuse_if_readonly(self, what: str) -> bool:
        if self.writable:
            return False
        self.say(f"{what} nicht möglich: dieser Ordner ist nur lesend "
                 "eingehängt.", Level.ERROR)
        self._changed()
        return True

    def _refuse_mount(self, what: str, plan: Optional[RenamePlan]) -> bool:
        """Ein eingehängter Ordner ist kein Release.

        Umbenannt oder verschoben hätte er für alle seinen Platz verloren,
        samt der übrigen Releases darin. ``plan`` ist der Umbenennungsplan;
        ``None``, wenn es ums Verschieben geht.
        """
        from .browse import MountedSource

        if not isinstance(self.source, MountedSource) or self.root is None:
            return False
        if plan is not None and all(op.kind != "root" for op in plan.changes):
            return False
        mount = self.source.mount_at(self.root)
        if mount is None:
            return False
        self.say(f"{what} nicht möglich: „{mount.name}“ ist der eingehängte "
                 "Ordner selbst, kein Release. Bitte den Ordner des Releases "
                 "darin einlesen.", Level.ERROR)
        self._changed()
        return True

    # ------------------------------------------------------------- Meldungen

    def say(self, text: str, level: Level = Level.INFO) -> None:
        self.messages.append(Message(level, text))

    def clear_messages(self) -> None:
        self.messages.clear()

    @property
    def last_message(self) -> Optional[Message]:
        return self.messages[-1] if self.messages else None

    def _changed(self) -> None:
        if self.on_change is not None:
            self.on_change()

    def _failed(self, what: str, error: Exception) -> None:
        """Meldet einen Fehler einer schreibenden Aktion.

        Ohne das landete etwa ein fehlendes Schreibrecht in der
        Weboberflaeche als nackter Serverfehler 500, und die Oberflaeche
        zeigte nur "Internal Server Error".
        """
        detail = str(error) or type(error).__name__
        self.say(f"{what} fehlgeschlagen: {detail}", Level.ERROR)
        self._changed()

    # ------------------------------------------------------------ Navigation

    def show_roots(self) -> list[Entry]:
        # current_path gehoert dem eingelesenen Release, solange es eines
        # gibt - daran haengen Schreibrecht und "Neu einlesen". Frueher
        # setzte schon das Blaettern es um: Ein Release aus einem nur lesend
        # eingehaengten Ordner galt dann als beschreibbar.
        if self.release is None:
            self.current_path = None
        self.listed_path = None
        self.selected_path = None
        self.entries = self.source.roots()
        self._changed()
        return self.entries

    def show_start(self) -> list[Entry]:
        """Zeigt beim Start das gespeicherte Verzeichnis, sonst die Wurzeln.

        Fehlt es inzwischen (umbenannt, Laufwerk nicht eingehängt), bleibt
        es bei den Wurzeln und einem Hinweis - ein Startfehler wäre für ein
        Verzeichnis, das nur bequem sein soll, zu viel.
        """
        if self.start_path:
            try:
                entries = self.source.list(self.start_path)
            except AccessError as exc:
                self.say(f"Startverzeichnis nicht verfügbar: {exc}",
                         Level.WARNING)
            else:
                self.entries = entries
                self.current_path = self.listed_path = self.start_path
                self.selected_path = None
                self._changed()
                return self.entries
        return self.show_roots()

    def select(self, path: Optional[str]) -> None:
        """Merkt sich die angeklickte Zeile."""
        self.selected_path = path
        self._changed()

    def navigate(self, path: Optional[str]) -> list[Entry]:
        """Öffnet ein Verzeichnis in der Auswahl.

        Gibt es das Verzeichnis nicht mehr - umbenannt, verschoben, von
        Hand gelöscht -, geht es zum nächsten vorhandenen darüber, notfalls
        zur Wurzel. Früher blieb dann alles, wie es war: Die Liste zeigte
        weiter Ordner, die es nicht mehr gab, und jeder Klick endete in
        einer Fehlermeldung.
        """
        if path is None:
            return self.show_roots()
        try:
            self.entries = self.source.list(path)
            self.listed_path = path
            if self.release is None:
                self.current_path = path
            self.selected_path = None
        except AccessError as exc:
            ancestor = self._existing_ancestor(path)
            if ancestor is _NOT_MISSING:
                self.say(str(exc), Level.ERROR)
            else:
                self.say(f"{path} gibt es nicht mehr - zurück zu "
                         f"{ancestor or 'der Wurzel'}", Level.WARNING)
                return self.navigate(ancestor)
        self._changed()
        return self.entries

    def _existing_ancestor(self, path: str):
        """Der nächste vorhandene Ordner über einem verschwundenen Pfad.

        ``None`` heißt: die Wurzel. ``_NOT_MISSING``, wenn der Pfad gar nicht
        fehlt, sondern unzulässig oder unlesbar ist - dann bleibt es bei der
        Fehlermeldung, statt still woandershin zu springen.
        """
        try:
            if self.source.resolve(path).exists():
                return _NOT_MISSING
        except AccessError:
            return _NOT_MISSING
        current = path.rstrip("/")
        while True:
            parent = current.rsplit("/", 1)[0]
            if not parent or parent == current:
                return None
            current = parent
            try:
                if self.source.resolve(current).is_dir():
                    return current
            except AccessError:
                return None

    def revisit(self) -> None:
        """Gleicht die Sitzung mit dem Dateisystem ab - beim Wiederöffnen.

        Die Weboberfläche behält eine Sitzung, auch wenn die Seite
        geschlossen wird. Inzwischen kann sich auf der Platte einiges getan
        haben: das Release wurde verschoben, ein Ordner gelöscht. Die
        gemerkte Liste zeigte das nicht, und wer nur verschwundene Ordner
        sah, kam nicht mehr zur Wurzel zurück.
        """
        if self.release is not None and self.root is not None \
                and not self.root.is_dir():
            self.say(f"Das eingelesene Release gibt es nicht mehr: "
                     f"{self.current_path or self.root.name}", Level.WARNING)
            self._unload()
        selected = self.selected_path
        if self.listed_path is None:
            self.entries = self.source.roots()
            if self.release is None:
                self.current_path = None
        elif self.release is None:
            self.navigate(self.listed_path)
        else:
            # Ein Release ist eingelesen - nur die Liste nachziehen, der Pfad
            # des Releases (current_path) bleibt.
            try:
                self.entries = self.source.list(self.listed_path)
            except AccessError:
                ancestor = self._existing_ancestor(self.listed_path)
                self.say(f"{self.listed_path} gibt es nicht mehr",
                         Level.WARNING)
                self.listed_path = (None if ancestor is _NOT_MISSING
                                    else ancestor)
                self.entries = (self.source.list(self.listed_path)
                                if self.listed_path else self.source.roots())
        if selected and any(e.path == selected for e in self.entries):
            self.selected_path = selected
        elif self.selected_path and all(e.path != self.selected_path
                                        for e in self.entries):
            self.selected_path = None
        self._changed()

    def _unload(self) -> None:
        """Vergisst das eingelesene Release - es gibt es nicht mehr."""
        self.release = None
        self.root = None
        self.origins = OriginMap()
        self.modified.clear()
        self.rename_plan = None
        self.tag_plan = None
        self.current_path = self.listed_path

    # --------------------------------------------------------- Ausgabeordner

    def set_output(self, value: Optional[str], announce: bool = True) -> bool:
        """Stellt den Ausgabeordner ein; leer schaltet das Verschieben ab.

        Geprueft wird gleich hier, nicht erst beim Erstellen: Der Ordner muss
        existieren, ueber die Quelle erreichbar und beschreibbar sein. Im
        Container heisst das: ein eingehaengter Ordner ohne ``:ro`` - ein
        Pfad nur im Container ginge beim naechsten Neustart verloren.

        Angenommen wird der Pfad, wie die Auswahl ihn zeigt ("ausgang/neu"),
        oder der echte Pfad, wie er in der Konfiguration steht
        ("/data/ausgang/neu") - so gilt ``[build] output_dir`` fuer
        Kommandozeile, Desktop und Weboberflaeche gleichermassen.
        """
        from .browse import MountedSource

        value = (value or "").strip()
        if not value:
            self.output_path = None
            if announce:
                self.say("Ausgabeordner: keiner - das Release bleibt, wo es ist.")
            self._changed()
            return True
        try:
            try:
                real = self.source.resolve(value)
            except AccessError:
                if not Path(value).expanduser().is_absolute():
                    raise
                real = self.source.resolve(
                    self.source.to_virtual(Path(value).expanduser()))
        except AccessError as exc:
            self.say(f"Ausgabeordner nicht verwendbar: {exc}", Level.ERROR)
            self._changed()
            return False
        if not real.is_dir():
            self.say(f"Ausgabeordner gibt es nicht: {value}", Level.ERROR)
            self._changed()
            return False
        try:
            virtual = self.source.to_virtual(real)
        except AccessError:
            virtual = value
        if isinstance(self.source, MountedSource) \
                and not self.source.is_writable(virtual):
            self.say(f"Ausgabeordner {virtual} ist nur lesend eingehängt.",
                     Level.ERROR)
            self._changed()
            return False
        from .output import writable_dir

        if not writable_dir(real):
            self.say(f"Ausgabeordner {virtual} ist nicht beschreibbar"
                     + self._rights_hint(), Level.ERROR)
            self._changed()
            return False
        self.output_path = virtual
        if announce:
            self.say(f"Ausgabeordner: {virtual}")
        self._changed()
        return True

    def _rights_hint(self) -> str:
        """Wer hier schreibt - im Container der Benutzer des Dienstes."""
        import os

        from .browse import MountedSource

        if not isinstance(self.source, MountedSource) or not hasattr(os, "getuid"):
            return " - es fehlt das Schreibrecht."
        return (f" - der Dienst läuft als Benutzer {os.getuid()}, der Ordner "
                "auf dem Wirt muss für ihn beschreibbar sein "
                f"(etwa: sudo chown {os.getuid()}:{os.getgid()} <Ordner>).")

    def _write_problems(self, rename_plan) -> list[str]:
        """Was "Release erstellen" an fehlenden Schreibrechten scheitern liesse.

        Vorher geprueft wie Kollisionen: Tags brauchen die Dateien, die
        Begleitdateien den Ordner, das Umbenennen auch den Ordner darueber.
        """
        import os

        from .output import writable_dir

        problems: list[str] = []
        if not writable_dir(self.root):
            problems.append(f"keine Schreibrechte im Release-Ordner: {self.root}")
        if any(op.kind == "root" for op in rename_plan.changes) \
                and not writable_dir(self.root.parent):
            problems.append("keine Schreibrechte zum Umbenennen des Ordners in "
                            f"{self.root.parent}")
        for path in sorted({t.path for t in self.release.tracks if t.path}):
            if not os.access(path, os.W_OK):
                problems.append(f"keine Schreibrechte für {Path(path).name}")
        return problems

    def output_dir(self) -> Optional[Path]:
        """Der Ausgabeordner als echter Pfad, oder None."""
        if not self.output_path:
            return None
        try:
            return self.source.resolve(self.output_path)
        except AccessError:
            return None

    def _output_problems(self, future_name: str) -> list[str]:
        from .output import check_move

        if not self.output_path:
            return []
        target = self.output_dir()
        if target is None:
            return [f"Ausgabeordner nicht erreichbar: {self.output_path}"]
        return check_move(self.root, target, future_name)

    def parent_path(self) -> Optional[str]:
        """Der Ordner über dem, den die Auswahl zeigt - None an der Wurzel.

        Maßgeblich ist der angezeigte Ordner, nicht das eingelesene
        Release: Sonst führte "nach oben" nach dem Einlesen erst einmal in
        den Ordner, den man ohnehin schon sah.
        """
        base = self.listed_path
        if not base:
            return None
        parent = base.rstrip("/").rsplit("/", 1)[0]
        return None if parent == base else (parent or None)

    def go_up(self) -> list[Entry]:
        return self.navigate(self.parent_path())

    # --------------------------------------------------------------- Laden

    def load(self, path: str, same_release: bool = False) -> bool:
        """Liest ein Release ein. Rückgabe sagt, ob es geklappt hat.

        ``same_release``: es ist das bereits geladene, nur neu gelesen - dann
        bleibt ein von Hand gesetzter Verzeichnisname.
        """
        try:
            real = self.source.resolve(path)
        except AccessError as exc:
            self.say(str(exc), Level.ERROR)
            self._changed()
            return False

        try:
            outcome = service.scan(
                real, release_date_format=self.build_options.release_date_format)
        except Exception as exc:               # noqa: BLE001 - Anzeige statt Absturz
            self.say(f"{Path(real).name}: {exc}", Level.ERROR)
            self._changed()
            return False

        self.release = outcome.release
        self.root = outcome.root
        self.origins = outcome.origins
        self.current_path = path
        self.modified.clear()
        self.rename_plan = None
        self.tag_plan = None
        if not same_release:
            # Der Name von Hand galt dem vorigen Release - sonst hiesse das
            # naechste genauso
            self.naming = self.default_naming
            self.usual_dir_pattern = None
        for warning in outcome.warnings:
            self.say(warning, Level.WARNING)
        self.say(f"{outcome.release.total_tracks} Track(s) eingelesen")
        self._changed()
        return True

    def reload(self) -> bool:
        """Liest das eingelesene Release neu. Ohne eines geschieht nichts:
        ``current_path`` nennt dann nur den Ordner, den die Liste zeigt."""
        return (self.load(self.current_path, same_release=True)
                if self.release is not None and self.current_path else False)

    def load_template(self, path: str | Path) -> bool:
        try:
            self.template = Template.from_file(path)
            self.template_path = Path(path)
        except OSError as exc:
            self.say(f"Vorlage nicht lesbar: {exc}", Level.ERROR)
            self._changed()
            return False
        self.build_options.template = Path(path)
        self.say(f"Vorlage geladen: {Path(path).name}")
        self._changed()
        return True

    # --------------------------------------------------------------- Felder

    def field_views(self) -> list[FieldView]:
        if self.release is None:
            return []
        return build_views(self.release, template=self.template,
                           naming=self.naming, tags=self.tags,
                           origins=self.origins)

    def field_groups(self) -> list[tuple[str, list[FieldView]]]:
        return group_views(self.field_views())

    def overflows(self) -> list[str]:
        return overflow_warnings(self.field_views())

    def set_field(self, name: str, text: str) -> bool:
        """Übernimmt eine Eingabe aus der Oberfläche ins Modell."""
        from .fields import BY_NAME

        if self.release is None:
            return False
        spec = BY_NAME.get(name)
        if spec is None:
            self.say(f"unbekanntes Feld: {name}", Level.ERROR)
            return False

        value: object
        if spec.kind == "number":
            stripped = text.strip()
            if stripped and not stripped.isdecimal():
                self.say(f"{spec.label}: {text!r} ist keine Zahl", Level.ERROR)
                self._changed()
                return False
            value = int(stripped) if stripped else None
        elif spec.kind == "lines":
            value = [line for line in text.split("\n") if line.strip()]
        else:
            value = text

        if getattr(self.release, name) == value:
            return True

        setattr(self.release, name, value)
        self.modified.add(name)
        self.origins.mark_manual(name)
        # Die Pläne beziehen sich auf den alten Stand und sind jetzt hinfällig.
        self.rename_plan = None
        self.tag_plan = None
        self._changed()
        return True

    @property
    def dirty(self) -> bool:
        return bool(self.modified)

    # ---------------------------------------------------------- Prüfungen

    def check_template(self):
        """Befund zur geladenen Vorlage, oder None ohne Vorlage."""
        from .checks import check_template

        if self.template is None:
            self.say("Erst eine Vorlage laden.", Level.WARNING)
            self._changed()
            return None
        source = self.template_path.name if self.template_path else "Vorlage"
        return check_template(self.template, source=source)

    def check_release(self):
        """Befund zum geladenen Release, oder None ohne Release."""
        from .checks import check_release

        if self.release is None or self.root is None:
            self.say("Erst ein Release einlesen.", Level.WARNING)
            self._changed()
            return None
        return check_release(self.release, self.root, naming=self.naming)

    # ------------------------------------------------------- Rückgängig

    def _remember(self, entry) -> None:
        from . import undo

        if entry is None:
            return
        self.own_entries.append(entry.timestamp)
        if not undo.claim(entry, self.undo_owner):
            self.say("Das Undo-Protokoll lässt sich nicht schreiben - dieser "
                     "Schritt kann nicht zurückgenommen werden.", Level.WARNING)

    def _undo_journal(self) -> list:
        """Alle Eintraege, die diese Sitzung sehen darf.

        Im Dienst nur die eigenen Laeufe - sonst saehe jeder Nutzer, was die
        anderen umbenannt haben, und koennte es zuruecknehmen. Eigen ist, was
        diese Sitzung oder frueher derselbe Browser getan hat: Eine Sitzung
        endet nach einer Stunde Pause und mit jedem Neustart des Dienstes.
        """
        from . import undo

        entries = undo.load()
        if self.undo_scope == "session":
            entries = [e for e in entries
                       if e.timestamp in self.own_entries
                       or (self.undo_owner and e.owner == self.undo_owner)]
        return entries

    def undo_entries(self) -> list:
        """Was sich zuruecknehmen laesst - das Neueste zuletzt.

        Ohne Releases, die nicht mehr da sind (siehe ``undo_note``).
        """
        from . import undo

        return undo.still_there(self._undo_journal())

    def undo_note(self) -> str:
        """Welche Releases ↶ übergeht: neuer als das, was dran ist, aber
        nicht mehr dort, wo sie abgelegt wurden. Sonst leer."""
        from .undo import Kind

        candidate = self.undo_candidate()
        after = candidate.timestamp if candidate is not None else float("-inf")
        # Verschieben und Umbenennen tragen den fertigen Namen. Fehlen nur
        # die erzeugten Dateien, ist das Release selbst ja noch da.
        names = list(dict.fromkeys(
            e.release for e in reversed(self._undo_journal())
            if e.timestamp > after and e.kind in (Kind.MOVE, Kind.RENAME)))
        if not names:
            return ""
        more = f" und {len(names) - 3} weitere" if len(names) > 3 else ""
        return ("Übergangen, weil nicht mehr an seinem Platz: "
                + ", ".join(names[:3]) + more)

    def nothing_to_undo(self) -> str:
        return " ".join(filter(None, ("Nichts rückgängig zu machen.",
                                      self.undo_note())))

    def undo_candidate(self):
        """Der Eintrag, den ``undo_last`` zuruecknehmen wuerde."""
        entries = self.undo_entries()
        return entries[-1] if entries else None

    def undo_last(self, force: bool = False,
                  expected: Optional[float] = None) -> bool:
        """Nimmt den letzten Schritt zurück: Verschieben, erzeugte Dateien,
        Umbenennung oder Tags - und zeigt danach, wo das Release liegt.

        ``expected`` ist der Zeitstempel des Eintrags, den der
        Bestätigungsdialog gezeigt hat. Ist inzwischen ein anderer dran - ein
        zweites Fenster war schneller -, geschieht nichts.
        """
        from . import undo

        entry = self.undo_candidate()
        if expected is not None and (
                entry is None or entry.timestamp != expected):
            self.say("Inzwischen hat sich etwas geändert - bitte noch einmal "
                     "auf ↶ klicken.", Level.WARNING)
            self._changed()
            return False
        if entry is None:
            self.say(self.nothing_to_undo(), Level.WARNING)
            self._changed()
            return False
        if self._refuse_undo(entry):
            return False

        problems = undo.check(entry)
        if problems and not force:
            for problem in problems:
                self.say(problem, Level.ERROR)
            self._changed()
            return False

        # Vorher feststellen, solange die Pfade noch stimmen: Betrifft die
        # Ruecknahme das eingelesene Release?
        place = undo.release_place(entry)
        follows = self._loaded_at(place[1]) if place else False
        # Von Hand veraenderte .nfo & Co. bleiben liegen - vorher ermitteln,
        # danach laesst es sich nicht mehr unterscheiden.
        kept = (undo.changed_files(entry)
                if entry.kind is undo.Kind.CREATED else [])
        try:
            done = undo.undo(entry, force=force)
        except undo.UndoError as exc:
            self.say(str(exc), Level.ERROR)
            self._changed()
            return False
        except Exception as exc:                # noqa: BLE001 - Anzeige statt Absturz
            self._failed("Zurücknehmen", exc)
            return False

        if entry.timestamp in self.own_entries:
            self.own_entries.remove(entry.timestamp)
        message = f"{len(done)} {entry.kind.label} zurückgenommen."

        if entry.kind is undo.Kind.TAGS:
            # Die Dateien liegen noch da, nur ihre Tags sind andere - neu
            # einlesen, damit die Felder den Stand der Dateien zeigen. Aber
            # nur, wenn es das eingelesene Release ist: Frueher stand sonst
            # der ganze Eingang als ein einziges Release da, und bei einem
            # fremden gingen die Eingaben verloren.
            if self._holds(entry.tags):
                self.reload()
            # Danach, wie bei den anderen Ruecknahmen: Als letzte Meldung
            # steht, was der Knopf getan hat, nicht "N Track(s) eingelesen".
            self.say(message)
            self._changed()
            return True

        if entry.kind is undo.Kind.CREATED:
            # Das eingelesene Release bleibt, wie es ist: .nfo, .sfv und
            # .m3u gehoeren nicht zum Modell, neu einlesen hiesse nur,
            # Eingaben zu verlieren.
            where = self._follow_undo(place, False)
            if kept:
                self.say("Seit dem Erzeugen verändert, deshalb behalten: "
                         + ", ".join(path.name for path in kept),
                         Level.WARNING)
            self.say(f"{len(done)} erzeugte Datei(en) entfernt"
                     + (f" aus {where}." if where else "."))
            self._changed()
            return True

        where = self._follow_undo(place, follows)
        # Erst jetzt: Das Neueinlesen meldet sich auch, und als letzte
        # Meldung soll stehen, was der Knopf getan hat.
        self.say(message[:-1] + f" – liegt jetzt wieder unter {where}."
                 if where else message)
        self._changed()
        return True

    def _refuse_undo(self, entry) -> bool:
        """Liegt, was die Rücknahme anfasst, nur lesend eingehängt?

        Entscheidend sind die Ordner im Protokolleintrag. Früher war es der
        Ordner, den die Liste gerade zeigte: Ein Blick ins nur lesend
        eingehängte Archiv genügte, und ↶ verweigerte die Rücknahme eines
        Releases im Eingang.
        """
        from .browse import MountedSource

        if not isinstance(self.source, MountedSource):
            return False
        paths = ([p for move in entry.moves for p in move]
                 + list(entry.tags) + list(entry.created))
        for raw in paths:
            try:
                virtual = self.source.to_virtual(Path(raw))
            except AccessError:
                continue
            if not self.source.is_writable(virtual):
                mount = virtual.split("/", 1)[0]
                self.say(f"Zurücknehmen nicht möglich: {mount} ist nur lesend "
                         "eingehängt.", Level.ERROR)
                self._changed()
                return True
        return False

    def _holds(self, files: Iterable[str]) -> bool:
        """Gehört eine dieser Dateien zum eingelesenen Release?"""
        if self.release is None or self.root is None:
            return False
        try:
            root = Path(self.root).resolve()
            return any(root in Path(file).resolve().parents for file in files)
        except (OSError, RuntimeError):
            return False

    def _loaded_at(self, path: Path) -> bool:
        """Liegt das eingelesene Release unter ``path`` (oder ist es das)?"""
        if self.release is None or self.root is None:
            return False
        try:
            root, path = Path(self.root).resolve(), Path(path).resolve()
        except OSError:
            return False
        return root == path or path in root.parents or root in path.parents

    def _follow_undo(self, place: Optional[tuple[Path, Path]],
                     follows: bool) -> Optional[str]:
        """Zeigt nach einer Ruecknahme den Ordner, in dem das Release liegt.

        Frueher ging es nach jedem Umbenennen oder Verschieben zur Wurzel:
        Wer ein fertiges Release aus dem Ausgabeordner zurueckholte, musste
        sich danach erst wieder in den Eingang klicken. Jetzt bleibt die
        Liste dort, wo das Release wieder liegt, mit ihm ausgewaehlt - und
        war es eingelesen, ist es das danach wieder, am alten Platz. So
        laesst sich ein Lauf Schritt fuer Schritt zuruecknehmen
        (Verschieben, Umbenennen, Tags), ohne dass man es aus den Augen
        verliert.

        Rueckgabe: wo das Release jetzt liegt, wie die Auswahl es nennt -
        ``None``, wenn es dort nicht zu sehen ist.
        """
        if follows or (self.root is not None and not Path(self.root).is_dir()):
            self._unload()
        if place is None:
            if self.release is None:
                self.current_path = None
                self.show_roots()
            else:
                self._refresh_listing()
            return None
        restored = place[0]
        try:
            virtual = self.source.to_virtual(restored)
            parent = self.source.to_virtual(restored.parent)
        except AccessError:
            # Liegt ausserhalb des Sichtbaren (anderer Einhaengepunkt)
            parent = virtual = None
        if follows and virtual is not None and restored.is_dir():
            self.load(virtual, same_release=True)
        if parent is None:
            if self.release is None:
                self.current_path = None
                self.show_roots()
            return None
        self.navigate(parent)
        if any(e.path == virtual for e in self.entries):
            self.selected_path = virtual
        return virtual

    # ----------------------------------------------------------- NFO-Vorschau

    def nfo_preview(self, width_marker: bool = False) -> str:
        """Die fertige .nfo, wie sie geschrieben würde.

        Rein rechnerisch - es wird nichts geschrieben. Gedacht für eine
        Anzeige, die sich beim Tippen mitändert: man sieht sofort, ob ein
        Wert in sein Feld passt.
        """
        if self.template is None:
            return ("Keine Vorlage geladen.\n\n"
                    "Ohne .skl-Vorlage gibt es keine .nfo - nur .sfv und .m3u.")
        if self.release is None:
            return "Kein Release geladen."
        # Mit der Codepage der Datei - die Vorschau zeigt, was geschrieben wird
        return self.template.render(
            self.release, Settings(codepage=self.build_options.codepage))

    def truncated_tracks(self) -> list[str]:
        """Tracktitel, die in der .nfo abgeschnitten würden.

        Nur wenn die Vorlage keine Fortsetzungszeile hat - sonst bricht der
        Titel um und geht nicht verloren. ``overflows()`` deckt das nicht ab:
        es kennt nur die Kopfdaten, nicht die Trackliste.
        """
        if self.template is None or self.release is None:
            return []
        width, wraps = self.template.track_layout()
        if wraps or not width:
            return []

        from .tags import compose_track_title

        cut: list[str] = []
        for track in self.release.tracks:
            from .text import nfo_text

            title = nfo_text(
                compose_track_title(track, Settings(), self.release),
                self.build_options.codepage)
            if len(title) > width:
                cut.append(title)
        return cut

    def nfo_dimensions(self) -> tuple[int, int]:
        """(Zeilen, längste Zeile) der Vorschau - für die Statusanzeige."""
        text = self.nfo_preview()
        lines = text.split("\n")
        return len(lines), max((len(line) for line in lines), default=0)

    # -------------------------------------------------------- Namensvorschau

    def preview_names(self) -> dict:
        """Wie Verzeichnis und Dateien nach dem Umbenennen hießen.

        Rein rechnerisch, ohne etwas anzufassen - gedacht für eine Anzeige,
        die sich beim Tippen mitändert. ``rows`` enthält je Datei, was eine
        Oberfläche zum Bearbeiten braucht; ``files`` ist dasselbe als Paare
        (alt, neu).
        """
        from .naming import release_dirname

        if self.release is None:
            return {"directory": None, "files": [], "rows": [],
                    "collisions": []}

        directory = release_dirname(self.release, self.naming)
        rows = [row for row, _track in self._file_rows()]
        return {
            "directory": (self.root.name if self.root else "", directory),
            "files": [(row["old"], row["new"]) for row in rows],
            "rows": rows,
            "collisions": [row["new"] for row in rows if row["collision"]],
        }

    def _file_rows(self) -> list[tuple[dict, object]]:
        """Je umzubenennender Datei eine Zeile samt zugehörigem Track.

        Die Reihenfolge ist die des Plans; ``index`` ist die Position darin
        und dient den Oberflächen als Schlüssel für :meth:`set_file_name`.
        """
        from .naming import pattern_stem, track_stem

        rows: list[tuple[dict, object]] = []
        if self.release is None:
            return rows
        # Je Verzeichnis, wie beim echten Plan: CD1/01-intro.mp3 und
        # CD2/01-intro.mp3 kollidieren nicht. Mehrere CUE-Tracks teilen sich
        # eine Datei und zaehlen nur einmal.
        seen: set[tuple[str, str]] = set()
        sources: set[str] = set()
        images = self.release.images
        for disc in self.release.discs:
            for track in disc.tracks:
                if track.path and track.path in sources:
                    continue
                if track.path:
                    sources.add(track.path)
                path = Path(track.path) if track.path else None
                # Ein CUE-Image behaelt seinen Namen - wie im echten Plan
                # (naming.plan_rename), sonst zeigte die Vorschau etwas an,
                # was nicht passiert.
                locked = bool(path) and track.path in images
                suffix = path.suffix if locked else (
                    path.suffix.lower() if path else "")
                stem = (path.stem if locked else
                        track_stem(self.release, track, disc, self.naming))
                name = stem + suffix
                folder = str(path.parent) if path else ""
                key = (folder, name.lower())
                rows.append(({
                    "index": len(rows),
                    "old": path.name if path else "",
                    "folder": (path.parent.name if path and self.root
                               and path.parent != self.root else ""),
                    "stem": stem,
                    "suffix": suffix,
                    "new": name,
                    "pattern": (stem if locked else
                                pattern_stem(self.release, track, disc,
                                             self.naming)),
                    "manual": bool(track.manual_stem) and not locked,
                    "collision": key in seen,
                    #: CUE-Image - der Name bleibt, das CUE verweist darauf
                    "locked": locked,
                }, track))
                seen.add(key)
        return rows

    def set_file_name(self, index: int, text: str) -> bool:
        """Setzt den Namen einer Datei von Hand - oder mit leerem Text zurück.

        Der Name gilt ohne Endung; wer sie mittippt, bekommt sie nicht
        doppelt. Er wird wörtlich übernommen, nur verbotene Zeichen fallen weg
        (:func:`releaser.naming.clean_manual_stem`). Entspricht er genau dem,
        was das Muster ohnehin ergibt, bleibt die Datei beim Muster - dann
        folgt sie auch späteren Änderungen am Muster.
        """
        from .naming import clean_manual_stem

        rows = self._file_rows()
        if not 0 <= index < len(rows):
            self.say(f"keine Datei an Position {index}", Level.ERROR)
            self._changed()
            return False
        row, track = rows[index]
        if row["locked"]:
            self.say(f"{row['old']}: CUE-Image behält seinen Namen - das CUE "
                     "verweist darauf.", Level.WARNING)
            self._changed()
            return False

        cleaned = clean_manual_stem(text, self.naming, row["suffix"])
        if text.strip() and not cleaned:
            self.say(f"{text!r} ergibt keinen gültigen Dateinamen.", Level.ERROR)
            self._changed()
            return False
        manual = "" if cleaned == row["pattern"] else cleaned
        if manual == track.manual_stem:
            return True

        track.manual_stem = manual
        # Der Plan bezieht sich auf die alten Namen und ist jetzt hinfällig.
        self.rename_plan = None
        if manual:
            self.say(f"{row['old']}: von Hand benannt: {manual}{row['suffix']}")
        else:
            self.say(f"{row['old']}: Name wieder aus dem Muster")
        self._changed()
        return True

    def set_pattern(self, which: str, value: str) -> bool:
        """Ändert ein Namensmuster oder das Gruppenkürzel.

        ``which`` ist ``dir``, ``file``, ``group``, ``case``, ``case_dir``
        oder ``case_file``. Verzeichnis und Dateien haben getrennte
        Schreibweisen - in der Szene ist der Ordner oft groß und die Dateien
        klein geschrieben.

        Bestehende Pläne verfallen, weil sie sich auf die alten Regeln
        beziehen.
        """
        from dataclasses import replace

        from .naming import Scope
        from .text import CharCase

        from .naming import unknown_tags

        if which in ("dir", "file"):
            for tag in unknown_tags(value):
                self.say(f"{tag} ist kein bekannter Tag - er landet wörtlich "
                         "im Namen", Level.WARNING)

        try:
            if which == "dir":
                self.naming = replace(self.naming, dir_pattern=value)
                self.usual_dir_pattern = None
            elif which == "file":
                self.naming = replace(self.naming, file_pattern=value)
            elif which == "group":
                self.naming = replace(self.naming, group=value)
            elif which in ("case", "case_dir", "case_file"):
                case = CharCase(value)
                scopes = {"case_dir": (Scope.DIRECTORY,),
                          "case_file": (Scope.FILENAME,)}.get(
                              which, (Scope.DIRECTORY, Scope.FILENAME))
                self.naming = replace(self.naming, charcase={
                    **self.naming.charcase,
                    **{scope: case for scope in scopes}})
            else:
                self.say(f"unbekanntes Muster: {which}", Level.ERROR)
                return False
        except ValueError as exc:
            self.say(str(exc), Level.ERROR)
            self._changed()
            return False

        self.rename_plan = None
        self._changed()
        return True

    def set_companion_prefix(self, prefix: str, include_all: bool = True) -> None:
        """Präfix für die erzeugten Dateien, z. B. ``00-``.

        ``include_all`` nimmt auch ``.sfv`` und ``.m3u`` mit. Ohne die Option
        gilt es nur für ``.nfo`` und Bilder - so hielt es das Original.
        """
        from dataclasses import replace

        suffixes = {".nfo", ".jpg", ".jpeg", ".png", ".pdf"}
        if include_all:
            suffixes |= {".sfv", ".m3u", ".m3u8"}
        self.naming = replace(self.naming, companion_prefix=prefix,
                              prefixed_suffixes=frozenset(suffixes))
        self.rename_plan = None
        self._changed()

    def companion_preview(self) -> list[str]:
        """Wie die erzeugten Begleitdateien heißen würden."""
        from .naming import companion_name

        if self.release is None:
            return []
        from .naming import future_companion_stem

        # Den kuenftigen Namen verwenden, nicht den aktuellen: beim Erzeugen
        # nach dem Umbenennen heissen die Dateien danach.
        stem = future_companion_stem(self.release, self.naming)
        suffixes = [".nfo", ".sfv", ".m3u"]
        covers = self.covers()
        if covers:
            suffixes.append(covers[0].suffix.lower())
        return [companion_name(self.release, suffix, self.naming, stem=stem)
                for suffix in suffixes]

    def covers(self) -> list[Path]:
        """Bilddateien im Releaseverzeichnis."""
        from .companions import find_covers

        return find_covers(self.root) if self.root else []

    def set_literal_dirname(self, name: str) -> bool:
        """Legt den Verzeichnisnamen von Hand fest.

        Umgesetzt als Muster ohne Tags - dann liefert die Regelkette genau
        diesen Namen. Die Zeichenregeln (verbotene Zeichen, Leerzeichen)
        greifen weiter, damit nichts Unmögliches herauskommt.

        Der Name gilt nur für dieses Release: Beim nächsten gilt wieder das
        Muster von vorher, und „Als Standard speichern“ sichert ebenfalls das
        Muster. Früher hieß jedes weitere Release so wie das erste.
        """
        if not name.strip():
            self.say("Der Verzeichnisname darf nicht leer sein.", Level.ERROR)
            self._changed()
            return False
        if "#" in name:
            self.say("Der Name darf kein '#' enthalten - das wäre ein Tag.",
                     Level.ERROR)
            self._changed()
            return False
        usual = self.default_naming.dir_pattern
        done = self.set_pattern("dir", name)
        self.usual_dir_pattern = usual
        return done

    @property
    def default_naming(self) -> NamingProfile:
        """Die Namensregeln ohne einen von Hand gesetzten Verzeichnisnamen -
        was für andere Releases gilt und als Standard gespeichert wird."""
        from dataclasses import replace

        if self.usual_dir_pattern is None:
            return self.naming
        return replace(self.naming, dir_pattern=self.usual_dir_pattern)

    # ---------------------------------------------------------------- Pläne

    @property
    def release_id(self) -> str:
        """Kennung des eingelesenen Releases - leer, wenn keins da ist.

        Zwei Browserfenster teilen sich eine Sitzung. Lädt eins ein anderes
        Release, zeigt das andere noch das alte; an der Kennung erkennt der
        Dienst, dass sein nächster Klick dem alten galt.
        """
        if self.release is None:
            return ""
        return _token([str(self.current_path)])

    @staticmethod
    def plan_id(plan) -> str:
        """Woran sich ein gezeigter Plan wiedererkennen lässt: sein Inhalt.

        Kein laufender Zähler: Es kommt darauf an, dass genau das geschieht,
        was im Dialog stand - nicht darauf, wer den Plan zuletzt berechnet hat.
        """
        if isinstance(plan, TagPlan):
            return _token([f"{c.path}\0{c.field}\0{c.old}\0{c.new}"
                           for c in plan.changes])
        return _token([f"{op.src}\0{op.dst}" for op in plan.changes])

    def _as_shown(self, plan, shown, expected: Optional[str]) -> bool:
        """Ist ``plan`` noch der, dem der Dialog galt?

        ``expected`` ist dessen Kennung; ohne sie gilt ``shown``, der zuletzt
        berechnete. Früher wurde beim Bestätigen neu geplant und ausgeführt,
        was dabei herauskam - hatte ein zweites Fenster inzwischen ein
        anderes Release geladen, traf es dieses.
        """
        if self.plan_id(plan) == (expected or self.plan_id(shown)):
            return True
        self.say("Inzwischen hat sich etwas geändert - nichts ausgeführt. "
                 "Bitte die Vorschau noch einmal öffnen.", Level.ERROR)
        self._changed()
        return False

    def preview_tags(self) -> Optional[TagPlan]:
        if self.release is None:
            return None
        self.tag_plan = service.preview_tags(self.release, self.tags)
        for warning in self.tag_plan.warnings:
            self.say(warning, Level.WARNING)
        if not self.tag_plan.changes:
            self.say("Die Tags sind bereits so, wie sie sein sollen.")
        self._changed()
        return self.tag_plan

    def apply_tags(self, expected: Optional[str] = None) -> int:
        """Schreibt die Tags. Rückgabe ist die Anzahl geschriebener Dateien.

        ``expected`` ist die Kennung des Plans, den der Bestätigungsdialog
        gezeigt hat (:meth:`plan_id`). Weicht der heutige davon ab, geschieht
        nichts.
        """
        if self.release is None or (self.tag_plan is None and not expected):
            return 0
        if self._refuse_if_readonly("Tags schreiben"):
            return 0
        from .tagwriter import apply_tags as write_plan

        plan = service.preview_tags(self.release, self.tags)
        if not self._as_shown(plan, self.tag_plan, expected):
            return 0
        try:
            written = write_plan(plan, self.tags)
        except Exception as exc:                # noqa: BLE001 - Anzeige statt Absturz
            # Ein Teil der Dateien kann schon geschrieben sein - Protokoll
            # und Groessen muessen trotzdem nachgezogen werden.
            self._remember(plan.journal)
            service.refresh_sizes(self.release)
            self._failed("Tags schreiben", exc)
            return 0
        self._remember(plan.journal)
        # Tags aendern die Dateigroesse - sonst stuende in der .nfo die alte
        service.refresh_sizes(self.release)
        self.say(f"{len(written)} Datei(en) geschrieben")
        self.tag_plan = None
        self.modified.clear()
        self._changed()
        return len(written)

    def preview_rename(self) -> Optional[RenamePlan]:
        if self.release is None or self.root is None:
            return None
        plan = service.preview_rename(self.release, self.root, self.naming)
        if self._refuse_mount("Umbenennen", plan):
            self.rename_plan = None
            return None
        self.rename_plan = plan
        for warning in self.rename_plan.warnings:
            self.say(warning, Level.WARNING)
        for collision in self.rename_plan.collisions:
            self.say(collision, Level.ERROR)
        if not self.rename_plan.changes:
            self.say("Die Namen passen bereits.")
        self._changed()
        return self.rename_plan

    def apply_rename(self, expected: Optional[str] = None) -> bool:
        """Benennt um. ``expected`` wie bei :meth:`apply_tags`."""
        if self.release is None or self.root is None:
            return False
        if self._refuse_if_readonly("Umbenennen"):
            return False
        if not expected and (self.rename_plan is None
                             or not self.rename_plan.is_safe):
            self.say("Kein ausführbarer Umbenennungsplan.", Level.ERROR)
            self._changed()
            return False
        now = service.preview_rename(self.release, self.root, self.naming)
        if self._refuse_mount("Umbenennen", now):
            return False
        # Eine inzwischen entstandene Kollision meldet perform_rename genauer
        if now.is_safe and not self._as_shown(now, self.rename_plan, expected):
            return False
        try:
            plan, new_root = service.perform_rename(self.release, self.root,
                                                    self.naming)
        except Exception as exc:                # noqa: BLE001 - Anzeige statt Absturz
            # apply_plan hat bereits zurueckgerollt; die Pfade im Modell
            # zeigen deshalb weiter auf die alten Namen.
            self._failed("Umbenennen", exc)
            return False
        if not plan.is_safe:
            # Zwischen Vorschau und Ausfuehrung hat sich etwas geaendert -
            # perform_rename hat dann nichts angefasst. Frueher meldete die
            # Oberflaeche trotzdem "ausgefuehrt".
            for collision in plan.collisions:
                self.say(collision, Level.ERROR)
            self.say("Nichts umbenannt - der Plan hat inzwischen Kollisionen.",
                     Level.ERROR)
            self.rename_plan = plan
            self._changed()
            return False
        self._remember(plan.journal)
        self.root = new_root
        try:
            self.current_path = self.source.to_virtual(new_root)
        except AccessError:
            self.current_path = str(new_root)
        self._refresh_listing()
        self.rename_plan = None
        self.say(f"{len(plan.changes)} Umbenennung(en) ausgeführt - "
                 f"neuer Ordner: {new_root.name}")
        self._changed()
        return True

    def build(self, template: Optional[Template] = None) -> list[Path]:
        """Erzeugt die Begleitdateien. ``template`` ist die schon gelesene
        Vorlage, wenn es sie gibt."""
        if self.release is None or self.root is None:
            return []
        if self._refuse_if_readonly("Dateien erzeugen"):
            return []
        options = self.build_options
        if options.nfo and options.template is None:
            self.say("Für die .nfo wird eine Vorlage gebraucht.", Level.ERROR)
            self._changed()
            return []
        try:
            outcome = service.build(self.release, self.root, options,
                                    self.naming, template)
        except Exception as exc:                # noqa: BLE001 - Anzeige statt Absturz
            self._failed("Dateien erzeugen", exc)
            return []
        for warning in outcome.warnings:
            self.say(warning, Level.WARNING)
        for path in outcome.removed:
            self.say(f"{path.name} entfernt")
        # Wie beim Umbenennen: Im Dienst darf diese Sitzung nur ihre eigenen
        # Eintraege zuruecknehmen
        self._remember(outcome.journal)
        self.say(f"{len(outcome.created)} Datei(en) erzeugt")
        self._changed()
        return outcome.created

    def produce(self) -> Optional[list[str]]:
        """Das fertige Release in einem Schritt: Tags schreiben, umbenennen,
        .nfo, .sfv und .m3u erzeugen - in dieser Reihenfolge.

        Vorher waren das drei Knöpfe mit je eigener Vorschau. Die Reihenfolge
        ist nicht beliebig: Entstünde das SFV vor dem Tag-Lauf, wären die
        Prüfsummen sofort falsch, und die Begleitdateien heißen wie der
        *neue* Ordner.

        Bevor etwas angefasst wird, wird geprüft, ob alles gehen kann: ein
        Release ist eingelesen und beschreibbar, eine Vorlage für die .nfo ist
        da, und der Umbenennungsplan hat keine Kollision. Sonst ändert sich
        nichts - früher konnten die Tags schon geschrieben sein, wenn das
        Umbenennen danach scheiterte.

        Rückgabe: was getan wurde, Zeile für Zeile; ``None``, wenn nichts
        oder nicht alles getan wurde - die Meldungen sagen, warum.
        """
        if self.release is None or self.root is None:
            self.say("Kein Release eingelesen.", Level.ERROR)
            self._changed()
            return None
        if self._refuse_if_readonly("Release erstellen"):
            return None
        if self.build_options.nfo and self.build_options.template is None:
            self.say("Für die .nfo wird eine Vorlage gebraucht - erst eine "
                     "Vorlage laden.", Level.ERROR)
            self._changed()
            return None
        try:
            # Jetzt lesen, nicht erst nach Tags und Umbenennung: Ist sie weg
            # oder kaputt, soll noch nichts geschehen sein
            template = service.read_template(self.build_options)
        except Exception as exc:                # noqa: BLE001 - Anzeige statt Absturz
            self.say("Nichts geändert: Die Vorlage lässt sich nicht lesen.",
                     Level.ERROR)
            self._failed("Vorlage lesen", exc)
            return None
        rename_plan = service.preview_rename(self.release, self.root,
                                             self.naming)
        if self._refuse_mount("Release erstellen",
                              None if self.output_path else rename_plan):
            return None
        if not rename_plan.is_safe:
            for collision in rename_plan.collisions:
                self.say(collision, Level.ERROR)
            self.say("Nichts geändert: Beim Umbenennen gäbe es eine "
                     "Namenskollision (siehe Reiter „Namen“).", Level.ERROR)
            self.rename_plan = rename_plan
            self._changed()
            return None

        problems = self._write_problems(rename_plan)
        if problems:
            for problem in problems:
                self.say(problem, Level.ERROR)
            self.say("Nichts geändert: Es fehlen Schreibrechte"
                     + self._rights_hint(), Level.ERROR)
            self._changed()
            return None

        # Auch das Verschieben vorher pruefen - unter dem Namen, den der
        # Ordner nach dem Umbenennen hat. Sonst stuende am Ende ein fertiges
        # Release im Eingang, weil im Ausgang schon eins gleichen Namens liegt.
        future = next((op.dst.name for op in rename_plan.changes
                       if op.kind == "root"), self.root.name)
        problems = self._output_problems(future)
        if problems:
            for problem in problems:
                self.say(problem, Level.ERROR)
            self.say("Nichts geändert: Das Release ließe sich nicht in den "
                     "Ausgabeordner schieben.", Level.ERROR)
            self._changed()
            return None

        errors = self._error_count()
        done: list[str] = []

        tag_plan = service.preview_tags(self.release, self.tags)
        for warning in tag_plan.warnings:
            self.say(warning, Level.WARNING)
        if tag_plan.changes:
            self.tag_plan = tag_plan
            written = self.apply_tags()
            if self._error_count() > errors:
                return self._stopped(done, "nach dem Tag-Schreiben")
            done.append(f"Tags geschrieben: {written} Datei(en)")
        else:
            done.append("Tags: waren schon so, wie sie sein sollen")

        if rename_plan.changes:
            self.rename_plan = rename_plan
            if not self.apply_rename():
                return self._stopped(done, "beim Umbenennen")
            done.append(f"Umbenannt: {len(rename_plan.changes)} Name(n), "
                        f"Ordner jetzt {self.root.name}")
        else:
            done.append("Namen: passten bereits")

        created = self.build(template)
        if self._error_count() > errors:
            return self._stopped(done, "beim Erzeugen der Dateien")
        done.append("Erzeugt: " + (", ".join(p.name for p in created)
                                    or "nichts"))
        if self.output_path:
            moved = self.move_to_output()
            if moved is None:
                return self._stopped(done, "beim Verschieben")
            done.append(f"Verschoben nach: {self.current_path}" if moved
                        else "Ausgabeordner: Release lag schon dort")
        self.say(f"Release erstellt: {self.root.name}")
        self._changed()
        return done

    def _refresh_listing(self) -> None:
        """Liest den links gezeigten Ordner neu ein.

        Nach dem Umbenennen oder Verschieben zeigte die Auswahl sonst weiter
        den alten Ordnernamen - ein Klick darauf fuehrte ins Leere.
        """
        if not self.listed_path:
            return
        try:
            self.entries = self.source.list(self.listed_path)
        except AccessError:
            return
        if self.selected_path and all(e.path != self.selected_path
                                      for e in self.entries):
            self.selected_path = None

    def move_to_output(self) -> Optional[bool]:
        """Schiebt das geladene Release in den Ausgabeordner.

        Rueckgabe: ``True`` verschoben, ``False`` lag schon dort, ``None``
        ging nicht - die Meldungen sagen, warum.
        """
        from .output import move_release

        target = self.output_dir()
        if self.release is None or self.root is None or target is None:
            return None
        try:
            new_root, entry = move_release(self.release, self.root, target)
        except Exception as exc:                # noqa: BLE001 - Anzeige statt Absturz
            self._failed("Verschieben in den Ausgabeordner", exc)
            return None
        self._remember(entry)
        self.root = new_root
        try:
            self.current_path = self.source.to_virtual(new_root)
        except AccessError:
            self.current_path = str(new_root)
        self._refresh_listing()
        if entry is None:
            self.say("Release liegt bereits im Ausgabeordner.")
            return False
        self.say(f"Verschoben nach {self.current_path}")
        return True

    def _error_count(self) -> int:
        return sum(1 for message in self.messages if message.level is Level.ERROR)

    def _stopped(self, done: list[str], where: str) -> None:
        detail = "; ".join(done) if done else "noch nichts geändert"
        self.say(f"Abgebrochen {where} - bis dahin: {detail}.", Level.ERROR)
        self._changed()
        return None

    # ------------------------------------------------ was gerade benutzbar ist

    def enabled(self) -> dict[Action, bool]:
        """Welche Schaltflächen aktiv sein dürfen.

        Die Oberfläche fragt das nach jeder Änderung ab und setzt die
        Empfindlichkeit ihrer Knöpfe danach. Dadurch steht die Regel an einer
        Stelle statt verteilt über Ereignisbehandler.
        """
        selected = self.selected_entry()
        loaded = self.release is not None
        # Vorschauen bleiben erlaubt - sie aendern nichts. Ausfuehren nicht.
        can_write = self.writable
        return {
            Action.OPEN: selected is not None and selected.is_dir,
            Action.RELOAD: loaded,
            Action.PREVIEW_TAGS: loaded,
            Action.APPLY_TAGS: can_write and bool(self.tag_plan
                                                  and self.tag_plan.changes),
            Action.PREVIEW_RENAME: loaded,
            Action.APPLY_RENAME: can_write and bool(self.rename_plan
                                                    and self.rename_plan.changes
                                                    and self.rename_plan.is_safe),
            Action.BUILD: can_write and loaded and (
                self.template is not None or not self.build_options.nfo),
            Action.PRODUCE: can_write and loaded and (
                self.template is not None or not self.build_options.nfo),
        }

    def selected_entry(self) -> Optional[Entry]:
        if self.selected_path is None:
            return None
        for entry in self.entries:
            if entry.path == self.selected_path:
                return entry
        return None

    def status(self) -> str:
        """Eine Zeile für die Statusleiste."""
        if self.release is None:
            return "Kein Release geladen"
        release = self.release
        parts = [
            release.release_name or "(ohne Namen)",
            f"{release.total_tracks} Tracks",
            f"{release.size_mb:.1f} MB",
        ]
        if release.multi_disc:
            parts.insert(1, f"{len(release.discs)} CDs")
        if not self.writable:
            parts.append("nur lesend")
        if self.dirty:
            parts.append(f"{len(self.modified)} Feld(er) geändert")
        uncertain = self.origins.uncertain()
        if uncertain:
            parts.append(f"{len(uncertain)} unsicher")
        return "  |  ".join(parts)
