"""Weboberfläche.

Wie die Desktop-Anwendung eine dünne Schicht über :mod:`releaser.uistate` -
nur dass zwischen Zustand und Anzeige hier ein Netz liegt. Das hat drei
Folgen, die im Code sichtbar sind:

**Der Zustand liegt auf dem Server.** Jede Sitzung hat dort ihren eigenen
``AppState``. Wer den Dienst betreibt, hat Zugriff darauf. Bei der lokalen
Fassung liegt derselbe Zustand im Arbeitsspeicher des eigenen Rechners.

**Die Dateiauswahl ist beschränkt.** Es gibt hier ausschließlich
:class:`~releaser.browse.MountedSource`. Sichtbar ist, was jemand vorher in
die Compose-Datei geschrieben hat - der Nutzer der Oberfläche entscheidet das
nicht. Ein Hochladen per Drag & Drop gibt es bewusst nicht: Browser können
die Originaldateien nicht umbenennen, es entstünde eine Kopie im Container
und ein ZIP zurück. Voller Funktionsumfang geht nur über eingehängte Ordner.

**Pfade bleiben virtuell.** Nach außen geht nie ein Pfad des Wirtsystems.

**Gespeichert wird in eine eigene Datei.** Die Konfiguration ist im
Container nur lesbar eingehängt; was die Oberfläche als Standard speichert,
geht in die Einstellungsdatei aus ``$RELEASER_SETTINGS`` (ein eigenes
Volume) und gilt danach für jede neue Sitzung - siehe :mod:`releaser.config`.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Optional

try:
    # Auf Modulebene, nicht in der Funktion: wegen ``from __future__ import
    # annotations`` sind Typangaben Zeichenketten, und FastAPI loest sie
    # gegen die Modulebene auf. Lokale Importe waeren dort unsichtbar - die
    # Endpunkte wuerden dann Query-Parameter statt Response und Cookie sehen.
    import anyio                       # kommt mit FastAPI (Starlette)
    from fastapi import (Body, Cookie, FastAPI, Header, HTTPException,
                         Response)
    from fastapi.responses import FileResponse, JSONResponse
    from starlette.requests import cookie_parser

    FASTAPI_AVAILABLE = True
except ImportError:                    # pragma: no cover - ohne FastAPI
    FASTAPI_AVAILABLE = False

import os
import sys

from ...browse import (AccessError, MountedSource, describe, display_path,
                       from_environment)
from ...fields import expands_umlauts
from ...naming import NamingProfile, Scope, format_plan as format_rename_plan
from ...runtime import as_dict as metrics_dict, collect as collect_metrics
from ...service import BuildOptions
from ...tagwriter import TagProfile, format_plan as format_tag_plan
from ...text import printable
from ...uistate import AppState, Level
from ...undo import detail as undo_detail, owner_of, produce_hint

STATIC = Path(__file__).parent / "static"
COOKIE = "releaser_session"
#: Sitzungen werden verworfen, wenn sie lange nicht benutzt wurden.
SESSION_TTL = 3600.0
MAX_SESSIONS = 64
#: Woran ↶ einen Browser wiedererkennt, wenn seine Sitzung laengst weg ist -
#: eine Zufallszahl, sonst nichts. Browser heben Cookies hoechstens 400 Tage
#: auf; jeder Aufruf der Seite verlaengert.
BROWSER_COOKIE = "releaser_browser"
BROWSER_COOKIE_AGE = 365 * 24 * 3600
_BROWSER_TOKEN = re.compile(r"[A-Za-z0-9_-]{32}")
#: der Browser hinter der laufenden Anfrage, als Fingerabdruck
_OWNER: ContextVar[str] = ContextVar("releaser_owner", default="")


if FASTAPI_AVAILABLE:
    class Answer(JSONResponse):
        """JSON, das auch mit Dateinamen in alter Kodierung zustande kommt.

        Ein Name, der kein UTF-8 ist, laesst sich nicht kodieren - die
        Anfrage endete mit "Internal Server Error". Pfade kommen schon
        uebersetzt an (siehe MountedSource.to_virtual), hier geht es um alles
        Angezeigte: Dateinamen, Plaene, Meldungen.
        """

        def render(self, content) -> bytes:
            return printable(json.dumps(
                content, ensure_ascii=False, allow_nan=False,
                separators=(",", ":"))).encode("utf-8", errors="replace")


class MaskPaths:
    """ASGI-Middleware: echte Einhaengepfade in JSON-Antworten maskieren.

    Viele Meldungen kennen nur echte Pfade ("Ziel existiert bereits:
    /data/eingang/…", Probleme beim Zuruecknehmen, Systemfehler). Statt jede
    einzeln umzuschreiben - und die naechste zu vergessen -, wird an der
    Ausgangstuer jede JSON-Antwort durch :meth:`MountedSource.mask`
    geschickt.
    """

    def __init__(self, app, mask):
        self.app = app
        self.mask = mask

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start: dict = {}
        chunks: list[bytes] = []

        async def masked(message):
            if message["type"] == "http.response.start":
                start.update(message)
                return
            if message["type"] != "http.response.body":
                await send(message)
                return
            headers = dict(start.get("headers", []))
            is_json = headers.get(b"content-type", b"").startswith(
                b"application/json")
            if not is_json:
                if start:
                    await send(dict(start))
                    start.clear()
                await send(message)
                return
            chunks.append(message.get("body", b""))
            if message.get("more_body"):
                return
            body = self.mask(b"".join(chunks).decode("utf-8")).encode("utf-8")
            start["headers"] = [(k, v) for k, v in start.get("headers", [])
                                if k != b"content-length"] + [
                (b"content-length", str(len(body)).encode())]
            await send(dict(start))
            await send({"type": "http.response.body", "body": body})

        await self.app(scope, receive, masked)


class OneAtATime:
    """ASGI-Middleware: die Anfragen einer Sitzung nacheinander.

    FastAPI fuehrt synchrone Endpunkte in einem Thread-Pool aus - zwei
    Anfragen derselben Sitzung liefen gleichzeitig auf demselben Zustand.
    Ein Doppelklick auf "Release erstellen" startete so zwei Laeufe: Der
    zweite schrieb Tags, waehrend der erste schon umbenannte, scheiterte an
    "No such file" und meldete "bis dahin: noch nichts geaendert". Ebenso
    lief der Abgleich bei der Rueckkehr in den Tab mitten in einen Lauf.

    Verschiedene Sitzungen bleiben parallel; ohne Sitzungs-Cookie (die
    allererste Anfrage) gibt es nichts zu ordnen. Gewartet wird in einem
    Hilfsthread, nicht in der Ereignisschleife - die bedient derweil die
    anderen Sitzungen. Eine Sperre der Ereignisschleife (asyncio.Lock)
    taugte nicht: Sie haengt an *einer* Schleife, und der Testclient
    startet je Anfrage eine eigene.
    """

    def __init__(self, app):
        self.app = app
        #: Sitzung -> [Sperre, wie viele Anfragen sie gerade halten/wollen]
        self.locks: dict[str, list] = {}
        self._book = threading.Lock()

    async def __call__(self, scope, receive, send):
        key = _cookie(scope, COOKIE) if scope["type"] == "http" else None
        if not key:
            await self.app(scope, receive, send)
            return
        with self._book:
            slot = self.locks.setdefault(key, [threading.Lock(), 0])
            slot[1] += 1
        try:
            await anyio.to_thread.run_sync(slot[0].acquire)
            try:
                await self.app(scope, receive, send)
            finally:
                slot[0].release()
        finally:
            with self._book:
                slot[1] -= 1
                if slot[1] == 0:
                    self.locks.pop(key, None)


def _cookie(scope, wanted: str) -> Optional[str]:
    # Derselbe Leser wie in FastAPI. SimpleCookie gab bei einem einzigen
    # fremden Cookie, das ihm nicht gefiel, gar nichts zurueck - unter
    # "localhost" teilen sich alle Dienste die Cookies.
    for name, value in scope.get("headers", []):
        if name == b"cookie":
            found = cookie_parser(value.decode("latin-1")).get(wanted)
            if found:
                return found
    return None


class KnowBrowser:
    """Erkennt den Browser wieder, auch ueber das Ende der Sitzung hinaus.

    Eine Sitzung lebt im Arbeitsspeicher: Nach einer Stunde Pause, einem
    Neustart oder Neubau des Containers ist sie weg, und ↶ kannte die eigenen
    Laeufe nicht mehr. Fuer alle freigeben kam nicht in Frage - dann naehme
    einer zurueck, was ein anderer getan hat. Deshalb bekommt der Browser
    eine eigene, langlebige Kennung, und das Protokoll merkt sich ihren
    Fingerabdruck.

    Gesetzt wird das Cookie hier und nicht in den Endpunkten: So steht es
    schon in der Antwort auf die Seite selbst, bevor sie mehrere Anfragen
    zugleich stellt. "lax", nicht "strict" wie bei der Sitzung: Sonst kaeme
    es nicht mit, wenn jemand die Seite ueber einen Link von anderswo oeffnet
    (etwa von einer Startseite fuer seine Dienste) - und bekaeme eine neue
    Kennung, die alte waere ueberschrieben.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        token = _cookie(scope, BROWSER_COOKIE)
        known = bool(token and _BROWSER_TOKEN.fullmatch(token))
        if not known:
            token = secrets.token_urlsafe(24)

        async def tell(message):
            if message["type"] == "http.response.start" \
                    and (not known or scope["path"] == "/"):
                cookie = (f"{BROWSER_COOKIE}={token}; HttpOnly; "
                          f"Max-Age={BROWSER_COOKIE_AGE}; Path=/; "
                          "SameSite=lax")
                message = {**message, "headers": [
                    *message.get("headers", []),
                    (b"set-cookie", cookie.encode("ascii"))]}
            await send(message)

        previous = _OWNER.set(owner_of(token))
        try:
            await self.app(scope, receive, tell)
        finally:
            _OWNER.reset(previous)


@dataclass
class Session:
    state: AppState
    touched: float = field(default_factory=time.monotonic)


class SessionStore:
    """Ein Zustand je Sitzung - auf dem Server, nicht beim Nutzer.

    Genau hier unterscheidet sich die Webfassung von den anderen beiden: was
    der Nutzer eingegeben hat, liegt im Arbeitsspeicher eines fremden
    Rechners, bis die Sitzung abläuft.
    """

    def __init__(self, source: MountedSource, naming: NamingProfile,
                 tags: TagProfile, ttl: float = SESSION_TTL,
                 limit: int = MAX_SESSIONS,
                 default_template: Optional[Path] = None,
                 build_options: Optional[BuildOptions] = None,
                 start: Optional[str] = None,
                 output: Optional[str] = None):
        self.source = source
        #: Ausgabeordner jeder neuen Sitzung - siehe AppState.set_output
        self.output = output
        #: wird in jeder neuen Sitzung gleich geladen
        self.default_template = default_template
        #: der Ordner, den eine neue Sitzung zeigt (``None``: die Wurzel)
        self.start = start
        self.naming = naming
        self.tags = tags
        #: Vorlage fuer die Erzeugungsoptionen; jede Sitzung bekommt eine
        #: eigene Kopie, weil das Laden einer Vorlage sie veraendert
        self.build_options = build_options or BuildOptions()
        self.ttl = ttl
        self.limit = limit
        self._sessions: dict[str, Session] = {}
        # FastAPI fuehrt synchrone Endpunkte in einem Thread-Pool aus. Ohne
        # Sperre konnten zwei gleichzeitige Anfragen das Sitzungsverzeichnis
        # waehrend des Aufraeumens veraendern ("dictionary changed size
        # during iteration").
        self._lock = threading.RLock()

    def __len__(self) -> int:
        with self._lock:
            return len(self._sessions)

    def _expire(self) -> None:
        now = time.monotonic()
        for key in [k for k, s in self._sessions.items()
                    if now - s.touched > self.ttl]:
            del self._sessions[key]
        while len(self._sessions) > self.limit:
            oldest = min(self._sessions, key=lambda k: self._sessions[k].touched)
            del self._sessions[oldest]

    def get(self, key: Optional[str]) -> tuple[str, AppState]:
        with self._lock:
            self._expire()
            if key and key in self._sessions:
                session = self._sessions[key]
                session.touched = time.monotonic()
                return key, session.state

            key = secrets.token_urlsafe(16)
            # Das Protokoll liegt einmal auf dem Server und gehoert allen
            # Sitzungen gemeinsam. Rueckgaengig darf jede aber nur das eigene
            # - und das desselben Browsers von frueher, siehe KnowBrowser.
            state = AppState(source=self.source,
                             naming=self.naming, tags=self.tags,
                             build_options=replace(self.build_options),
                             undo_scope="session", start_path=self.start)
            if self.default_template is not None:
                state.load_template(self.default_template)
                state.clear_messages()
            if self.output:
                # Leise, solange es klappt - ein fehlender Ausgabeordner
                # (Volume nicht eingehaengt) soll aber auffallen
                state.set_output(self.output, announce=False)
            state.show_start()
            self._sessions[key] = Session(state)
            self._expire()
            return key, state

    def drop(self, key: Optional[str]) -> bool:
        if not key:
            return False
        with self._lock:
            return self._sessions.pop(key, None) is not None

    def adopt(self, state: AppState) -> None:
        """Übernimmt die Einstellungen einer Sitzung für alle neuen.

        Laufende Sitzungen behalten ihren Stand - wer gerade ein Release
        bearbeitet, dem ändert sich nichts unter der Hand.
        """
        with self._lock:
            self.naming = state.default_naming
            if state.template_path is not None:
                self.default_template = state.template_path
            self.start = state.listed_path
            self.output = state.output_path


# --------------------------------------------------------- Einstellungsdatei


def settings_info(path: Optional[Path]) -> dict:
    """Ob gespeichert werden kann - für die Oberfläche.

    Ohne den Pfad: Auch er ist ein Pfad des Systems, auf dem der Dienst
    läuft. Wo die Datei liegt, sagt das Protokoll beim Start.
    """
    if path is None:
        return {"enabled": False, "exists": False, "writable": False}
    folder = path.parent
    writable = (os.access(path, os.W_OK) if path.exists()
                else folder.is_dir() and os.access(folder, os.W_OK))
    return {"enabled": True, "exists": path.is_file(), "writable": writable}


def template_value(path: Path, templates: Optional[Path]) -> str:
    """Wie die Vorlage in der Einstellungsdatei steht.

    Aus dem eingehängten Vorlagenordner nur der Dateiname: Der Ordner liegt
    im Container immer unter demselben Pfad, gewählt wird aber nach Namen.
    """
    from ...service import template_setting

    if templates is not None and path.parent == templates:
        return path.name
    return template_setting(path)


def resolve_template(value: Optional[str],
                     templates: Optional[Path]) -> Optional[Path]:
    """Findet die gespeicherte Vorlage wieder - zuerst im Vorlagenordner."""
    from ...service import find_template

    if not value:
        return None
    if templates is not None and len(Path(value).parts) == 1:
        candidate = templates / value
        if candidate.is_file():
            return candidate
    return find_template(value)


def save_settings(state: AppState, target: Path,
                  templates: Optional[Path]) -> Path:
    """Schreibt Vorlage, Gruppe, Ordner, Muster, Schreibweisen, Ausgabeordner.

    Was sonst in der Datei steht, bleibt erhalten. Die Konfiguration darunter
    wird nicht angefasst - sie ist im Container ohnehin nur lesbar.
    """
    from ...config import Config, load, save
    from ...service import naming_settings

    config = load(target) if target.is_file() else Config()
    config.naming = {**config.naming, **naming_settings(state.default_naming)}
    config.build = dict(config.build)
    if state.template_path is not None:
        config.build["template"] = template_value(state.template_path,
                                                  templates)
    # Der echte Pfad, nicht der der Auswahl: Die Kommandozeile im selben
    # Container liest dieselbe Datei und kennt "ausgang/..." nicht.
    output = state.output_dir()
    if output is not None:
        config.build["output_dir"] = str(output)
    else:
        config.build.pop("output_dir", None)
    config.web = dict(config.web)
    if state.listed_path:
        config.web["start"] = state.listed_path
    else:
        config.web.pop("start", None)
    return save(config, target)


def settings_summary(state: AppState) -> str:
    """Was gespeichert wurde - für die Bestätigung."""
    naming = state.default_naming
    prefix = naming.companion_prefix
    return "\n".join([
        "Gespeichert in der Einstellungsdatei des Dienstes",
        "",
        f"Vorlage              "
        f"{state.template_path.name if state.template_path else '(keine)'}",
        f"Gruppe               {naming.group or '(keine)'}",
        f"Ordner beim Start    {state.listed_path or '(Wurzel)'}",
        f"Ausgabeordner        {state.output_path or '(keiner)'}",
        f"Verzeichnismuster    {naming.dir_pattern}",
        f"Dateimuster          {naming.file_pattern}",
        f"Schreibweise Ordner  {CASE_LABELS[_case(naming, Scope.DIRECTORY)]}",
        f"Schreibweise Dateien {CASE_LABELS[_case(naming, Scope.FILENAME)]}",
        "Begleitdateien       "
        + (f"beginnen mit „{prefix}“" if prefix else "ohne Vorsilbe"),
        "",
        "Gilt für jede neue Sitzung, auch nach einem Neustart des Containers.",
        "Laufende Sitzungen behalten ihren Stand.",
    ])


#: Schreibweisen, wie die Oberfläche sie anbietet - dieselben wie im Desktop
from ...text import CHARCASE_LABELS as CASE_LABELS  # noqa: E402


def _case(naming: NamingProfile, scope: Scope) -> str:
    from ...text import CharCase

    return naming.charcase.get(scope, CharCase.UNCHANGED).value


# ------------------------------------------------------------- Darstellung


def entry_json(entry) -> dict:
    return {
        "name": entry.name,
        "path": entry.path,
        "kind": entry.kind.value,
        "is_dir": entry.is_dir,
        "audio_files": entry.audio_files,
        "size": entry.size,
    }


def state_json(state: AppState) -> dict:
    """Alles, was die Oberfläche zum Zeichnen braucht."""
    groups = [
        {
            "title": title,
            "fields": [
                {
                    "name": view.spec.name,
                    "label": view.spec.label,
                    "value": view.value,
                    "width": view.width,
                    "origin": view.origin_label,
                    "hint": view.spec.hint,
                    "kind": view.spec.kind,
                    "overflows": view.overflows,
                    #: mehrzeilig und in der .nfo umbrochen statt gekuerzt
                    "wraps": view.wraps,
                    #: Umlaute zaehlen doppelt, weil die .nfo sie ausschreibt
                    "umlauts": expands_umlauts(view.spec),
                }
                for view in views
            ],
        }
        for title, views in state.field_groups()
    ]
    preview = state.preview_names()
    return {
        "loaded": state.release is not None,
        #: schickt die Seite mit jedem Klick zurueck - siehe foreign()
        "release_id": state.release_id,
        "names": {
            "dir_pattern": state.naming.dir_pattern,
            "file_pattern": state.naming.file_pattern,
            "group": state.naming.group,
            # Schreibweisen getrennt fuer Verzeichnis und Dateien - wie im
            # Desktop. Der Weboberflaeche fehlte die Auswahl bis 0.25.2.
            "case_dir": _case(state.naming, Scope.DIRECTORY),
            "case_file": _case(state.naming, Scope.FILENAME),
            "companion_prefix": state.naming.companion_prefix,
            "output": state.output_path or "",
            "directory": preview["directory"],
            "files": preview["files"],
            # je Datei bearbeitbar - ohne Begrenzung, sonst liessen sich
            # die hinteren Dateien grosser Releases nicht umbenennen
            "rows": preview["rows"],
            "collisions": preview["collisions"],
            "companions": state.companion_preview(),
            "covers": [p.name for p in state.covers()],
        },
        "current_path": state.current_path,
        #: der Ordner, den die Liste zeigt - danach richten sich Pfadzeile
        #: und "eine Ebene nach oben"
        "listed_path": state.listed_path,
        "listed_label": display_path(state.listed_path or ""),
        "selected_path": state.selected_path,
        "entries": [entry_json(e) for e in state.entries],
        "groups": groups,
        "overflows": state.overflows(),
        "status": state.status(),
        "messages": [{"level": m.level.value, "text": display_path(m.text)}
                     for m in state.messages[-40:]],
        "enabled": {action.value: value
                    for action, value in state.enabled().items()},
        "template": state.template_path.name if state.template_path else None,
        "uncertain": state.origins.uncertain(),
    }


def create_app(source: Optional[MountedSource] = None,
               naming: Optional[NamingProfile] = None,
               tags: Optional[TagProfile] = None,
               templates_dir: Optional[Path] = None,
               build_options: Optional[BuildOptions] = None,
               config=None,
               settings_file: Optional[Path] = None):
    """Baut die Anwendung. Ohne Quelle werden die eingehängten Ordner gelesen.

    ``config`` liefert gespeicherte Vorlage und Startordner, ``settings_file``
    ist die Datei, in die „Als Standard speichern“ schreibt - ohne sie ist
    das Speichern abgeschaltet.
    """
    if not FASTAPI_AVAILABLE:
        raise RuntimeError(requirements_hint())

    from ...service import naming_from_config

    from ...service import STANDARD_TEMPLATE, bundled_template

    resolved = source if source is not None else from_environment()
    templates = Path(templates_dir) if templates_dir else None
    # Die gespeicherte Vorlage, sonst die Standardvorlage aus dem
    # eingehaengten Vorlagenordner, sonst die mitgelieferte - jede neue
    # Sitzung hat damit gleich eine.
    preloaded = resolve_template(
        config.get("build", "template") if config is not None else None,
        templates)
    if preloaded is None and templates is not None \
            and (templates / STANDARD_TEMPLATE).is_file():
        preloaded = templates / STANDARD_TEMPLATE
    elif preloaded is None and templates is None:
        preloaded = bundled_template()
    store = SessionStore(resolved, naming or naming_from_config(config),
                         tags or TagProfile(), default_template=preloaded,
                         build_options=build_options,
                         start=(config.get("web", "start")
                                if config is not None else None),
                         output=(config.get("build", "output_dir")
                                 if config is not None else None))

    app = FastAPI(title="mp3releaser", docs_url="/api/docs",
                  default_response_class=Answer)
    app.state.store = store
    # Nie ein Pfad des Wirtsystems nach aussen - auch nicht in Meldungen,
    # die tief unten mit echten Pfaden entstehen (siehe MaskPaths)
    app.add_middleware(MaskPaths, mask=resolved.mask)
    # Zuletzt hinzugefuegt, also zuaeusserst: Die Sperre umfasst die ganze
    # Anfrage, das Maskieren der Antwort eingeschlossen
    app.add_middleware(OneAtATime)
    app.add_middleware(KnowBrowser)

    def session(response: Response, key: Optional[str]) -> AppState:
        key, state = store.get(key)
        response.set_cookie(COOKIE, key, httponly=True, samesite="strict")
        state.undo_owner = _OWNER.get()
        return state

    def foreign(state: AppState, shown: Optional[str]) -> bool:
        """Galt der Klick einem Release, das gar nicht mehr geladen ist?

        Zwei Fenster nebeneinander teilen sich die Sitzung. "Release
        erstellen" im ersten haette sonst das Release des zweiten getroffen,
        und eine Eingabe waere in dessen Feldern gelandet.
        """
        if shown is None or shown == state.release_id:
            return False
        state.say("Nichts geändert: In einem anderen Fenster wurde inzwischen "
                  "etwas anderes geladen. Die Anzeige ist jetzt auf dem "
                  "aktuellen Stand.", Level.ERROR)
        return True

    def answer(response: Response, state: AppState) -> Answer:
        payload = state_json(state)
        # Meldungen sind gelesen, sobald sie ausgeliefert wurden - sonst
        # wiederholt die Oberflaeche sie bei jedem Abruf.
        state.clear_messages()
        return Answer(payload, headers=dict(response.headers))

    # ----------------------------------------------------------- Auslieferung

    @app.get("/")
    def index():
        # Ohne Angabe darf ein Browser die Seite eine Weile ungefragt
        # wiederverwenden - nach einem Update sah man dann noch die alte
        # Oberflaeche. "no-cache" heisst: jedes Mal beim Server nachfragen.
        return FileResponse(STATIC / "index.html",
                            headers={"Cache-Control": "no-cache"})

    @app.get("/api/info")
    def info():
        from ... import __version__

        return {
            # Nach einem Neubau des Containers die erste Frage: welche
            # Fassung laeuft? Die Seite zeigt sie in der Kopfzeile.
            "version": __version__,
            "mounts": describe(store.source),
            "sessions": len(store),
            "templates": ([p.name for p in sorted(templates.glob("*.skl"))]
                          if templates else []),
            "settings": settings_info(settings_file),
            "cases": CASE_LABELS,
        }

    @app.post("/api/settings")
    def store_settings(response: Response,
                       releaser_session: Optional[str] = Cookie(default=None)):
        """„Als Standard speichern“: in die Einstellungsdatei, für alle neuen
        Sitzungen - auch nach einem Neustart des Containers."""
        from ...config import ConfigError

        state = session(response, releaser_session)
        if settings_file is None:
            raise HTTPException(
                409, "Speichern ist nicht eingerichtet: RELEASER_SETTINGS "
                     "nennt keine Einstellungsdatei")
        # Die Einzelheiten samt Pfad gehen ins Protokoll des Dienstes, nicht
        # an den Browser - siehe settings_info
        try:
            save_settings(state, settings_file, templates)
        except ConfigError as exc:
            # Eine vorhandene, aber kaputte Datei wird nicht ueberschrieben
            print(f"Einstellungen nicht gespeichert: {exc}", file=sys.stderr)
            raise HTTPException(
                409, "Die Einstellungsdatei ist nicht lesbar und wurde nicht "
                     "überschrieben - Einzelheiten im Protokoll des Dienstes")
        except OSError as exc:
            print(f"Einstellungen nicht gespeichert: {settings_file}: {exc}",
                  file=sys.stderr)
            raise HTTPException(
                500, f"Einstellungen nicht gespeichert: {exc.strerror or exc}"
                     " - ist das Volume beschreibbar eingehängt? Einzelheiten "
                     "im Protokoll des Dienstes")
        store.adopt(state)
        return Answer({"summary": settings_summary(state)},
                            headers=dict(response.headers))

    @app.get("/api/metrics")
    def metrics():
        return metrics_dict(collect_metrics())

    # --------------------------------------------------------------- Auswahl

    @app.get("/api/state")
    def read_state(response: Response,
                   releaser_session: Optional[str] = Cookie(default=None)):
        """Der Zustand beim (Wieder-)Öffnen der Seite.

        Die Sitzung überlebt das Schließen der Seite. Was sie sich gemerkt
        hat, wird deshalb erst mit der Platte abgeglichen - sonst zeigte die
        Liste Ordner, die es inzwischen nicht mehr gibt.
        """
        state = session(response, releaser_session)
        state.revisit()
        return answer(response, state)

    @app.post("/api/browse")
    def browse(response: Response, path: Optional[str] = Body(None, embed=True),
               releaser_session: Optional[str] = Cookie(default=None)):
        state = session(response, releaser_session)
        state.navigate(path)
        return answer(response, state)

    @app.post("/api/select")
    def select(response: Response, path: Optional[str] = Body(None, embed=True),
               releaser_session: Optional[str] = Cookie(default=None)):
        state = session(response, releaser_session)
        state.select(path)
        return answer(response, state)

    @app.post("/api/load")
    def load(response: Response, path: str = Body(..., embed=True),
             releaser_session: Optional[str] = Cookie(default=None)):
        state = session(response, releaser_session)
        state.load(path)
        return answer(response, state)

    @app.post("/api/template")
    def template(response: Response, name: str = Body(..., embed=True),
                 releaser_session: Optional[str] = Cookie(default=None)):
        state = session(response, releaser_session)
        if templates is None:
            raise HTTPException(404, "keine Vorlagen eingehängt")
        # Nur Dateinamen, keine Pfade - sonst waere das ein Weg nach draussen.
        if ("/" in name or "\\" in name or "\x00" in name
                or name.startswith(".")):
            raise HTTPException(400, "unzulässiger Vorlagenname")
        candidate = templates / name
        if not candidate.is_file():
            raise HTTPException(404, f"Vorlage nicht gefunden: {name}")
        state.load_template(candidate)
        return answer(response, state)

    @app.get("/api/nfo")
    def nfo_preview(response: Response,
                    releaser_session: Optional[str] = Cookie(default=None)):
        """Die fertige .nfo als Vorschau.

        Eigener Endpunkt statt im Zustand: die Datei ist mehrere Kilobyte
        gross und wird nicht bei jedem Klick gebraucht.
        """
        from ...nfoview import WEB_CELL, shapes_for

        state = session(response, releaser_session)
        lines, width = state.nfo_dimensions()
        text = state.nfo_preview()
        return Answer({
            "text": text,
            # Block- und Rahmenzeichen als Flaechen fuer das Raster der Seite -
            # dieselbe Geometrie wie im Desktop, siehe releaser.nfoview
            "cell": list(WEB_CELL),
            "shapes": shapes_for(text, *WEB_CELL),
            "lines": lines,
            "width": width,
            "template": state.template_path.name if state.template_path else None,
            "overflows": state.overflows(),
            "truncated_tracks": state.truncated_tracks(),
        }, headers=dict(response.headers))

    @app.get("/api/check")
    def check(response: Response, what: str = "release",
              releaser_session: Optional[str] = Cookie(default=None)):
        """Prueft Vorlage oder Release - dieselben Pruefungen wie im Desktop."""
        state = session(response, releaser_session)
        report = (state.check_template() if what == "template"
                  else state.check_release())
        if report is None:
            return Answer({"ok": False, "text": "",
                                 "messages": [{"level": m.level.value,
                                               "text": m.text}
                                              for m in state.messages[-5:]]},
                                headers=dict(response.headers))
        state.clear_messages()
        return Answer({
            "ok": report.ok,
            "summary": report.summary(),
            "text": report.render(),
            "issues": [{"level": i.level.value, "message": i.message,
                        "subject": i.subject} for i in report.issues],
        }, headers=dict(response.headers))

    @app.get("/api/undo")
    def undo_list(response: Response,
                  releaser_session: Optional[str] = Cookie(default=None)):
        state = session(response, releaser_session)
        entries = state.undo_entries()
        last = entries[-1] if entries else None
        return Answer(
            {"note": state.undo_note(), "nothing": state.nothing_to_undo(),
             "entries": [{"id": e.timestamp,
                          "when": e.when, "release": e.release,
                          "count": e.count, "kind": e.kind.value,
                          "label": e.kind.label,
                          # Einzelheiten nur fuer den Eintrag, der dran ist -
                          # bei erzeugten Dateien wird dafuer jede gelesen
                          "detail": undo_detail(e) if e is last else ""}
                         for e in entries]},
            headers=dict(response.headers))

    @app.post("/api/undo")
    def undo_apply(response: Response, force: bool = Body(False, embed=True),
                   entry: Optional[float] = Body(None, embed=True),
                   releaser_session: Optional[str] = Cookie(default=None)):
        state = session(response, releaser_session)
        state.undo_last(force=force, expected=entry)
        return answer(response, state)

    @app.post("/api/pattern")
    def set_pattern(response: Response, which: str = Body(...),
                    value: str = Body(""),
                    releaser_session: Optional[str] = Cookie(default=None)):
        """Namensmuster ändern - dieselbe Logik wie im Desktop-Reiter „Namen“."""
        state = session(response, releaser_session)
        if which == "dirname":
            state.set_literal_dirname(value)
        elif which == "companion_prefix":
            state.set_companion_prefix(value, include_all=True)
        elif which == "output":
            state.set_output(value)
        elif which == "output_here":
            # der Ordner, den die Auswahl links gerade zeigt
            if state.listed_path:
                state.set_output(state.listed_path)
            else:
                state.say("Erst links einen Ordner öffnen, dann „hier“ "
                          "wählen.", Level.WARNING)
        else:
            state.set_pattern(which, value)
        return answer(response, state)

    @app.post("/api/filename")
    def set_filename(response: Response, index: int = Body(...),
                     value: str = Body(""),
                     x_release: Optional[str] = Header(default=None),
                     releaser_session: Optional[str] = Cookie(default=None)):
        """Dateiname von Hand - leerer Wert heisst: wieder aus dem Muster."""
        state = session(response, releaser_session)
        if not foreign(state, x_release):
            state.set_file_name(index, value)
        return answer(response, state)

    # ----------------------------------------------------------------- Felder

    @app.post("/api/field")
    def set_field(response: Response, name: str = Body(...),
                  value: str = Body(""),
                  x_release: Optional[str] = Header(default=None),
                  releaser_session: Optional[str] = Cookie(default=None)):
        state = session(response, releaser_session)
        if not foreign(state, x_release):
            state.set_field(name, value)
        return answer(response, state)

    # ------------------------------------------------------------------ Pläne

    @app.post("/api/plan/tags")
    def plan_tags_(response: Response,
                   x_release: Optional[str] = Header(default=None),
                   releaser_session: Optional[str] = Cookie(default=None)):
        state = session(response, releaser_session)
        plan = (None if foreign(state, x_release)
                else state.preview_tags())
        payload = state_json(state)
        payload["plan"] = {
            "kind": "tags",
            #: kommt beim Ausfuehren zurueck - siehe AppState.plan_id
            "id": state.plan_id(plan) if plan else "",
            "changes": len(plan.changes) if plan else 0,
            "safe": True,
            "text": format_tag_plan(plan, state.root) if plan else "",
        }
        state.clear_messages()
        return Answer(payload, headers=dict(response.headers))

    @app.post("/api/plan/rename")
    def plan_rename_(response: Response,
                     x_release: Optional[str] = Header(default=None),
                     releaser_session: Optional[str] = Cookie(default=None)):
        state = session(response, releaser_session)
        plan = (None if foreign(state, x_release)
                else state.preview_rename())
        payload = state_json(state)
        payload["plan"] = {
            "kind": "rename",
            "id": state.plan_id(plan) if plan else "",
            "changes": len(plan.changes) if plan else 0,
            "safe": bool(plan and plan.is_safe),
            "text": (format_rename_plan(plan, state.root)
                     if plan and state.root else ""),
        }
        state.clear_messages()
        return Answer(payload, headers=dict(response.headers))

    @app.post("/api/apply/tags")
    def apply_tags_(response: Response,
                    plan: Optional[str] = Body(None, embed=True),
                    releaser_session: Optional[str] = Cookie(default=None)):
        """``plan`` ist die Kennung des Plans, der im Dialog stand."""
        state = session(response, releaser_session)
        state.apply_tags(expected=plan)
        return answer(response, state)

    @app.post("/api/apply/rename")
    def apply_rename_(response: Response,
                      plan: Optional[str] = Body(None, embed=True),
                      releaser_session: Optional[str] = Cookie(default=None)):
        state = session(response, releaser_session)
        state.apply_rename(expected=plan)
        return answer(response, state)

    @app.post("/api/build")
    def build(response: Response,
              x_release: Optional[str] = Header(default=None),
              releaser_session: Optional[str] = Cookie(default=None)):
        state = session(response, releaser_session)
        created = [] if foreign(state, x_release) else state.build()
        payload = state_json(state)
        payload["created"] = [p.name for p in created]
        state.clear_messages()
        return Answer(payload, headers=dict(response.headers))

    @app.post("/api/produce")
    def produce(response: Response,
                x_release: Optional[str] = Header(default=None),
                releaser_session: Optional[str] = Cookie(default=None)):
        """Das fertige Release in einem Schritt - siehe AppState.produce."""
        state = session(response, releaser_session)
        done = None if foreign(state, x_release) else state.produce()
        payload = state_json(state)
        payload["done"] = done
        if done is not None:
            # Der Text steht an einer Stelle (undo.produce_hint) - die Seite
            # setzte ihn frueher selbst zusammen, und er lief auseinander.
            payload["undo_hint"] = produce_hint(
                any(line.startswith("Verschoben") for line in done))
        state.clear_messages()
        return Answer(payload, headers=dict(response.headers))

    @app.post("/api/session/end")
    def end_session(response: Response,
                    releaser_session: Optional[str] = Cookie(default=None)):
        dropped = store.drop(releaser_session)
        response.delete_cookie(COOKIE)
        # Wer sich verabschiedet, hinterlaesst auch keine Laeufe fuer den
        # Naechsten am selben Rechner
        response.delete_cookie(BROWSER_COOKIE)
        return {"dropped": dropped}

    @app.exception_handler(AccessError)
    def access_denied(_request, exc: AccessError):
        return Answer({"detail": str(exc)}, status_code=403)

    return app


def run(host: str = "0.0.0.0", port: int = 8000,
        source: Optional[MountedSource] = None,
        naming: Optional[NamingProfile] = None,
        tags: Optional[TagProfile] = None,
        templates_dir: Optional[Path] = None,
        build_options: Optional[BuildOptions] = None,
        config=None,
        settings_file: Optional[Path] = None) -> int:
    import uvicorn

    uvicorn.run(create_app(source, naming, tags, templates_dir, build_options,
                           config=config, settings_file=settings_file),
                host=host, port=port, log_level="info")
    return 0


def is_available() -> bool:
    if not FASTAPI_AVAILABLE:
        return False
    try:
        import uvicorn

        return uvicorn is not None
    except ImportError:
        return False


def requirements_hint() -> str:
    return (
        "Die Weboberfläche braucht FastAPI und uvicorn:\n"
        "    pip install 'mp3releaser[web]'\n"
        "Im Container sind beide bereits enthalten."
    )
