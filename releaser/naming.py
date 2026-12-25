"""Naming-Schema.

Das Original löste das Umbenennen über rund vierzig Checkboxen. Dahinter
stecken aber nur zwei Konzepte:

1. **Ein Muster** — wie sich der Name zusammensetzt. Hier dieselbe Tag-Sprache
   wie in den SKL-Templates, nur ohne Spaltenlogik::

       "#Artist-#Album-#Source-#Year-#Grp"   ->  Artist-Album-CDDA-2026-GRP
       "#N-#Artist-#Trk"                     ->  01-artist-titel

   Ein Vokabular für NFO *und* Dateinamen statt zweier paralleler Systeme.

2. **Eine Regelkette** — was danach mit dem Text passiert. Jede Regel ist eine
   reine Funktion ``str -> str`` mit einem Namen. Die Konfiguration ist eine
   lesbare Liste statt eines Dutzends Boolescher Flags::

       pipeline = ("inch", "transliterate", "forbidden", "spaces", "collapse")

Der Rest sind Geltungsbereiche: Verzeichnis, Dateiname, Tag und NFO haben je
eine eigene Schreibweise, teilen sich aber die Kette.
"""

from __future__ import annotations

import errno
import os
import re
import unicodedata
from dataclasses import dataclass, field, replace as dc_replace
from functools import lru_cache
from uuid import uuid4
from enum import Enum
from pathlib import Path
from typing import Callable, Optional, Sequence

from .model import Disc, Release, Track, is_split
from .tags import LITERALS, LITERAL_ORDER, Context, Settings
from .text import CharCase, to_ascii


class Scope(Enum):
    DIRECTORY = "directory"
    FILENAME = "filename"
    TAG = "tag"
    NFO = "nfo"


# ================================================================= Musterteil

#: Zusätzliche Tags, die nur beim Benennen sinnvoll sind. Sie landen bewusst
#: nicht in der globalen Registry, damit ``inspect`` weiter nur SKL-Tags zeigt.
#: Formatkennung im Verzeichnisnamen. MP3 ist der stillschweigende Normalfall
#: und bekommt keine - so hielt es auch die Szene. Alles, was hier nicht steht,
#: bleibt ebenfalls unbenannt.
FORMAT_MARKERS: dict[str, str] = {
    "FLAC": "FLAC",
    "AAC": "AAC",
}


def format_marker(release: Release) -> str:
    """Kennung wie ``FLAC`` oder ``ATMOS``, sonst leer.

    Atmos sticht das Containerformat: eine EC-3-Datei mit JOC ist fuer den
    Hoerer ein Atmos-Release, nicht ein EAC3-Release.
    """
    if "atmos" in (release.released_with or "").lower():
        return "ATMOS"
    return FORMAT_MARKERS.get((release.audio_format or "").upper(), "")


#: Platzhalter fuer den Trenner eines Split-Releases ("A / B" -> "A__B"),
#: siehe ``NamingProfile.render_name``. Nur Buchstaben und Ziffern - jede
#: Regel der Kette laesst ihn unveraendert.
_SPLIT_MARK = "qx7splitmark7xq"
_SPLIT_IN = re.compile(r"\s+/\s+")
_SPLIT_OUT = re.compile(r"[ _.\-]*" + _SPLIT_MARK + r"[ _.\-]*", re.IGNORECASE)


def _name_artist(c: "NameContext") -> str:
    """``#Artist`` in Namen: bei mehreren Artists der des Tracks.

    So heisst ein Track eines Samplers ``01-artist_eins-titel`` statt
    ``01-va-artist_eins-titel``. Ohne Track (Verzeichnis, Begleitdateien)
    der des Releases - bei einem Split mit Platzhalter fuer den Trenner.
    """
    track = c.track
    if track is not None and track.artist and c.release.multi_artist:
        value = track.artist
    else:
        value = c.release.artist
    return _SPLIT_IN.sub(f" {_SPLIT_MARK} ", value or "")


EXTRA_RESOLVERS: dict[str, Callable[["NameContext"], str]] = {
    "#Artist": _name_artist,
    "#Cd": lambda c: str(c.disc.number) if c.disc else "",
    "#Cd2": lambda c: f"{c.disc.number:02d}" if c.disc else "",
    "#Grp": lambda c: c.group,
    "#Ext": lambda c: c.extension.lstrip("."),
    "#Fmt": lambda c: format_marker(c.release),
    # In Namen gilt die eigene Quelle des Verzeichnisnamens, nicht die der
    # .nfo - siehe ``Release.dir_source``. Sonst fuellte das eine Feld das
    # andere aus.
    "#Source": lambda c: c.release.dir_source,
}


@dataclass
class NameContext:
    """Auswertungskontext eines Musters."""

    release: Release
    settings: Settings = field(default_factory=Settings)
    track: Optional[Track] = None
    disc: Optional[Disc] = None
    group: str = ""
    extension: str = ""

    def as_tag_context(self) -> Context:
        return Context(release=self.release, settings=self.settings,
                       track=self.track, disc=self.disc)


@lru_cache(maxsize=64)
def compile_pattern(source: str) -> "Pattern":
    """Muster werden pro Track ausgewertet - einmal zerlegen reicht."""
    return Pattern(source)


class Pattern:
    """Ein Namensmuster. Substituiert Tags ohne Spaltenausrichtung."""

    def __init__(self, source: str):
        self.source = source
        self._parts = self._split(source)

    @staticmethod
    def _split(source: str) -> list[tuple[bool, str]]:
        """Zerlegt in (ist_tag, text). Longest-Match wie im SKL-Parser."""
        order = sorted(set(LITERAL_ORDER) | set(EXTRA_RESOLVERS), key=len, reverse=True)
        parts: list[tuple[bool, str]] = []
        buffer = ""
        i = 0
        while i < len(source):
            for lit in order:
                if source.startswith(lit, i):
                    if buffer:
                        parts.append((False, buffer))
                        buffer = ""
                    parts.append((True, lit))
                    i += len(lit)
                    break
            else:
                buffer += source[i]
                i += 1
        if buffer:
            parts.append((False, buffer))
        return parts

    def tags(self) -> list[str]:
        return [text for is_tag, text in self._parts if is_tag]

    def render(self, ctx: NameContext) -> str:
        out: list[str] = []
        tag_ctx = ctx.as_tag_context()
        # Steht #Artist schon im Muster, traegt #Trk nur den Titel - sonst
        # stuende der Artist eines Samplers doppelt im Dateinamen
        plain_title = (ctx.track is not None and "#Artist" in self.tags()
                       and ctx.release.multi_artist)
        for is_tag, text in self._parts:
            if not is_tag:
                out.append(text)
            elif text == "#Trk" and plain_title:
                out.append(ctx.track.title)
            elif text in EXTRA_RESOLVERS:
                out.append(EXTRA_RESOLVERS[text](ctx) or "")
            else:
                out.append(LITERALS[text].resolve(tag_ctx) or "")
        return "".join(out)


# ================================================================ Regelkette

#: Zeichen, die auf gängigen Dateisystemen nicht in Namen dürfen.
FORBIDDEN = set('<>:"/\\|?*') | {chr(c) for c in range(32)}

_INCH = re.compile(r'(?<=\d)\s*"')
_MULTI_SEP = re.compile(r"([_\-.])\1+")
_SEP_RUN = re.compile(r"[_\-.\s]{2,}")


def rule_inch(value: str) -> str:
    """``12"`` wird zu ``12INCH`` - Anführungszeichen sind im Dateinamen tabu."""
    value = _INCH.sub("INCH", value)
    return value.replace('"', "")


def rule_transliterate(value: str) -> str:
    """Umlaute und Akzente nach ASCII."""
    return to_ascii(value)


#: Zeichen, die spurlos verschwinden statt zu einem Trenner zu werden.
#: "Don't" soll "dont" ergeben, nicht "don_t".
_DROPPED = "'’ʼ`´"
_NOT_ALLOWED = re.compile(r"[^0-9A-Za-z\s_-]")


def rule_alnum(value: str) -> str:
    """Laesst nur Buchstaben, Ziffern und Trennzeichen stehen.

    Alles andere wird zu einem Leerzeichen - die nachfolgenden Regeln machen
    daraus das eingestellte Trennzeichen. Nur Apostrophe verschwinden ganz,
    weil "Don't" sonst zu "don_t" wuerde.

    Die Regel gilt ausschliesslich fuer Datei- und Verzeichnisnamen. Was in
    die Tags oder ins NFO geschrieben wird, bleibt unveraendert - dort sind
    Kommas und Klammern erwuenscht.

    Laeuft nach ``transliterate``, damit aus "ä" erst "ae" wird und nicht
    nichts.
    """
    for char in _DROPPED:
        value = value.replace(char, "")
    return _NOT_ALLOWED.sub(" ", value)


def rule_forbidden(value: str) -> str:
    """Entfernt Zeichen, die im Dateisystem nicht erlaubt sind."""
    return "".join(c for c in value if c not in FORBIDDEN)


def rule_spaces(value: str, space_char: str = "_") -> str:
    return re.sub(r"\s+", space_char, value.strip())


def rule_collapse(value: str) -> str:
    """Fasst wiederholte Trennzeichen zusammen.

    Das Original nannte das "cuts all the letters that is dupe in the
    filenames". Was genau gemeint war, geht aus der Doku nicht hervor; hier
    ist es als Zusammenfassen aufeinanderfolgender Trennzeichen umgesetzt
    (``a__-_b`` -> ``a_b``).
    """
    value = _MULTI_SEP.sub(r"\1", value)

    def merge(match: re.Match) -> str:
        # Enthaelt die Folge einen Bindestrich, gewinnt er: er trennt im
        # Muster die Bestandteile. Sonst frisst ein Sonderzeichen direkt
        # davor den Strich - aus "…mix)-cdda…" wuerde "…mix_cdda…".
        return "-" if "-" in match.group(0) else "_"

    return _SEP_RUN.sub(merge, value)


def rule_trim(value: str) -> str:
    return value.strip(" ._-")


def rule_strip_diacritics(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


#: Name -> Funktion. Die Konfiguration referenziert nur Namen.
RULES: dict[str, Callable[..., str]] = {
    "inch": rule_inch,
    "transliterate": rule_transliterate,
    "alnum": rule_alnum,
    "strip_diacritics": rule_strip_diacritics,
    "forbidden": rule_forbidden,
    "spaces": rule_spaces,
    "collapse": rule_collapse,
    "trim": rule_trim,
}

DEFAULT_PIPELINE: tuple[str, ...] = (
    "inch", "transliterate", "alnum", "forbidden", "spaces", "collapse", "trim",
)


# ================================================================== Profil


@dataclass
class NamingProfile:
    """Vollständige Benennungsregeln eines Releases."""

    dir_pattern: str = "#Artist-#Album-#Source-#Fmt-#Year-#Grp"
    disc_dir_pattern: str = "CD#Cd"
    file_pattern: str = "#N-#Artist-#Trk"
    group: str = ""

    pipeline: tuple[str, ...] = DEFAULT_PIPELINE
    space_char: str = "_"

    charcase: dict[Scope, CharCase] = field(default_factory=lambda: {
        Scope.DIRECTORY: CharCase.LOWER,
        Scope.FILENAME: CharCase.LOWER,
        Scope.TAG: CharCase.UNCHANGED,
        Scope.NFO: CharCase.UNCHANGED,
    })

    #: Längengrenzen. Das Original warnte, statt abzuschneiden.
    max_dir_length: int = 100
    max_file_length: int = 120

    #: Präfix für Dateien, die vorn einsortieren sollen. Voreingestellt gilt
    #: es für alle Begleitdateien einschließlich .sfv und .m3u; wer es wie
    #: das Original nur für .nfo und Bilder will, nimmt die beiden aus
    #: ``prefixed_suffixes`` heraus (Konfiguration: ``prefix_all = false``).
    companion_prefix: str = "00-"
    prefixed_suffixes: frozenset[str] = frozenset({
        ".nfo", ".sfv", ".m3u", ".m3u8", ".jpg", ".jpeg", ".png", ".pdf"})
    #: Muster für den Namen der Begleitdateien. ``#Fullrelease`` heißt: so
    #: heißen wie das Verzeichnis. Leer bedeutet: ``dir_pattern`` verwenden.
    companion_pattern: str = "#Fullrelease"

    #: "intro" bekommt den Artist vorangestellt, um Namensdopplungen zu
    #: vermeiden (Option ``RenameIntroFiles`` des Originals).
    rename_intro: bool = True
    intro_names: frozenset[str] = frozenset({"intro", "outro"})

    def sanitize(self, value: str, scope: Scope,
                 charcase: Optional[CharCase] = None) -> str:
        """Regelkette anwenden, danach die Schreibweise des Geltungsbereichs.

        ``charcase`` überschreibt die Schreibweise - gebraucht für Namen, die
        ihre Schreibweise schon mitbringen und nicht ein zweites Mal umgestellt
        werden dürfen.
        """
        for name in self.pipeline:
            fn = RULES.get(name)
            if fn is None:
                raise KeyError(f"unbekannte Namensregel: {name}")
            value = fn(value, self.space_char) if name == "spaces" else fn(value)
        if charcase is None:
            charcase = self.charcase.get(scope, CharCase.UNCHANGED)
        # Jeder Artist eines Splits fuer sich: "Wörter Groß" hielt das "A" in
        # "Artist A / Artist B" sonst fuer das Fuellwort "a" - es stand durch
        # den Trenner nicht mehr am Ende.
        parts = re.split(f"({_SPLIT_MARK})", value, flags=re.IGNORECASE)
        return "".join(part if part.lower() == _SPLIT_MARK
                       else charcase.apply(part) for part in parts)

    def render_name(self, pattern: "Pattern", ctx: "NameContext",
                    scope: Scope) -> str:
        """Muster auswerten, dann Regelkette und Schreibweise.

        Im **Verzeichnisnamen** bleibt das Gruppenkuerzel dabei aussen vor:
        Es steht dort genau so, wie es im Feld eingegeben ist - "GrP" bleibt
        "GrP", die Schreibweise des Verzeichnisses gilt nur fuer den Rest.
        Dateien und Begleitdateien im Verzeichnis folgen weiter ganz der
        Schreibweise der Dateien.

        Umgesetzt mit einem Platzhalter an der Stelle der Gruppe, solange
        Regelkette und Schreibweise laufen - nur aus Buchstaben und Ziffern,
        die jede Regel unveraendert laesst -, und erst danach der Gruppe
        selbst. Fehlt sie, verschwindet ihr Trenner wie bei jedem leeren Tag.
        """
        group = clean_group(ctx.group, self.space_char)
        literal = not pattern.tags()
        if scope is not Scope.DIRECTORY or not group:
            raw = self._mark_split(pattern.render(ctx), pattern, ctx)
            return self._unmark_split(self.sanitize(raw, scope))
        raw = pattern.render(dc_replace(ctx, group=_GROUP_MARK))
        if literal:
            # Ein von Hand gesetzter Name ist ein Muster ohne Tags - die
            # Gruppe darin ist das letzte Wort, das ihr entspricht.
            raw = _mark_group(raw, group)
        raw = self._mark_split(raw, pattern, ctx)
        value = self.sanitize(raw, scope)
        return self._unmark_split(
            _GROUP_MARK_RE.sub(lambda _match: group, value))

    def _mark_split(self, raw: str, pattern: "Pattern",
                    ctx: "NameContext") -> str:
        """Der doppelte Trenner eines Splits ("A__B") uebersteht die
        Regelkette - die fasste "__" sonst zu "_" zusammen.

        Er kommt auch ueber ``#Fullrelease`` herein, den fertigen
        Verzeichnisnamen: Die Begleitdateien eines Splits hiessen sonst
        ``00-artist_a_artist_b-…``, das Cover aber ``00-artist_a__artist_b-…``.
        Ein von Hand gesetzter Name darf den Split auch als "A / B" nennen.

        In einem Muster gilt ein doppeltes Ersatzzeichen nur dann als
        Trenner, wenn das Release ein Split ist und das Muster
        ``#Fullrelease`` enthaelt - nur dort kommt es aus einem fertigen
        Namen. Bis 0.28.3 galt es immer: Mit "-" als Ersatzzeichen hiess ein
        gewoehnliches Release ``band-das-album--2026-GRP`` (zwei leere
        Felder), mit "." wurde aus "Warten..." ``warten...mp3``. Ein von Hand
        gesetzter Name bleibt, wie er eingetippt wurde.
        """
        literal = not pattern.tags()
        if literal or (is_split(ctx.release.artist)
                       and "#Fullrelease" in pattern.tags()):
            raw = raw.replace(self.space_char * 2, f" {_SPLIT_MARK} ")
        return _SPLIT_IN.sub(f" {_SPLIT_MARK} ", raw) if literal else raw

    def _unmark_split(self, value: str) -> str:
        """Split-Trenner nach der Regelkette: "Artist_1__Artist_2"."""
        return _SPLIT_OUT.sub(lambda _match: self.space_char * 2, value)


#: Platzhalter fuer das Gruppenkuerzel, siehe ``NamingProfile.render_name``
_GROUP_MARK = "qx7grpmark7xq"
_GROUP_MARK_RE = re.compile(re.escape(_GROUP_MARK), re.IGNORECASE)
#: Zeichen, die ein Wort im Namen begrenzen
_BOUNDARY = "-_. "


def clean_group(group: str, space_char: str = "_") -> str:
    """Das Gruppenkuerzel fuer Namen: wie eingegeben, nur gueltig gemacht.

    Weder Regelkette noch Schreibweise - nur, was kein Dateiname enthalten
    darf, faellt weg, und Leerzeichen werden zum eingestellten Trenner.
    """
    value = rule_spaces(rule_forbidden(group.strip()), space_char)
    return value.strip(_BOUNDARY)


def _mark_group(text: str, group: str) -> str:
    """Ersetzt das letzte Vorkommen der Gruppe als eigenes Wort durch den
    Platzhalter - ohne Ruecksicht auf Gross und Klein, damit auch ein
    frueher klein geschriebenes "-grp" wieder zu "-GRP" wird."""
    pattern = re.compile(
        rf"(?:(?<=^)|(?<=[{re.escape(_BOUNDARY)}])){re.escape(group)}"
        rf"(?=$|[{re.escape(_BOUNDARY)}])", re.IGNORECASE)
    matches = list(pattern.finditer(text))
    if not matches:
        return text
    last = matches[-1]
    return text[:last.start()] + _GROUP_MARK + text[last.end():]


# ================================================================ Planung


@dataclass
class RenameOp:
    src: Path
    dst: Path
    kind: str                      # "file" | "disc" | "root"

    @property
    def changed(self) -> bool:
        return self.src != self.dst


@dataclass
class RenamePlan:
    ops: list[RenameOp] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    collisions: list[str] = field(default_factory=list)
    #: der Rueckgaengig-Eintrag, nachdem der Plan ausgefuehrt wurde
    journal: Optional[object] = None

    @property
    def changes(self) -> list[RenameOp]:
        return [op for op in self.ops if op.changed]

    @property
    def is_safe(self) -> bool:
        return not self.collisions


def track_stem(release: Release, track: Track, disc: Disc,
               profile: NamingProfile) -> str:
    """Dateiname ohne Endung für einen Track.

    Ein von Hand gesetzter Name (``Track.manual_stem``) hat Vorrang vor dem
    Muster - siehe :func:`clean_manual_stem`.
    """
    if track.manual_stem:
        suffix = Path(track.path).suffix if track.path else ""
        manual = clean_manual_stem(track.manual_stem, profile, suffix)
        if manual:
            return manual
    return pattern_stem(release, track, disc, profile)


def clean_manual_stem(value: str, profile: NamingProfile,
                      suffix: str = "") -> str:
    """Ein von Hand eingegebener Dateiname - wörtlich, bis auf das Unmögliche.

    Weder Regelkette noch Schreibweise greifen: genau die haben den Namen ja
    verändert, den jemand von Hand richtigstellt (``collapse`` machte etwa
    aus "Titel I - Teil 2" ein "titel_i-teil_2"). Übrig bleiben nur Regeln,
    ohne die kein gültiger Dateiname entsteht: verbotene Zeichen fallen weg,
    Leerzeichen werden zum eingestellten Trennzeichen, Punkte am Rand
    verschwinden (ein führender Punkt versteckte die Datei), und eine
    mitgetippte Endung wird abgeschnitten statt verdoppelt.
    """
    value = value.strip()
    if suffix and value.lower().endswith(suffix.lower()):
        value = value[:-len(suffix)]
    value = rule_spaces(rule_forbidden(value), profile.space_char)
    return value.strip(". ")


def pattern_stem(release: Release, track: Track, disc: Disc,
                 profile: NamingProfile) -> str:
    """Dateiname ohne Endung, wie ihn das Dateimuster ergibt.

    Der "intro"-Sonderfall des Originals stellt den Artist voran, damit nicht
    mehrere Releases im selben Verzeichnis eine Datei ``intro.mp3`` haben.
    Enthält das Muster ohnehin schon ``#Artist``, wäre das eine Dopplung - dann
    greift die Regel nicht.
    """
    pattern = compile_pattern(profile.file_pattern)
    patched = track
    if (profile.rename_intro
            and track.title.strip().lower() in profile.intro_names
            and release.artist
            and "#Artist" not in pattern.tags()):
        patched = dc_replace(track, title=f"{release.artist}-{track.title}")
    ctx = NameContext(release=release, track=patched, disc=disc,
                      group=profile.group)
    # Bleibt nichts uebrig (ein Titel nur aus Schriftzeichen, die in Namen
    # nicht vorkommen, und ein Muster nur aus #Trk), dann die Nummer - sonst
    # hiess die Datei ".mp3" und war versteckt.
    return (profile.render_name(pattern, ctx, Scope.FILENAME)
            or f"{track.no:02d}")


_UNKNOWN_TAG = re.compile(r"#\w+")


def unknown_tags(pattern: str) -> list[str]:
    """Tag-artige Reste, die kein bekannter Tag sind.

    Ein Tippfehler wie ``#Quatsch`` waere sonst unsichtbar: er ueberlebt die
    Regelkette und landet woertlich im Dateinamen.
    """
    # Jeden Textteil fuer sich pruefen. Zusammengefuegt entstanden Tags, die
    # es nicht gibt: bei "x##Albumfoo" wurden "x#" und "foo" zu "#foo".
    return [tag
            for is_tag, text in compile_pattern(pattern)._parts if not is_tag
            for tag in _UNKNOWN_TAG.findall(text)]


def companion_stem(release: Release, profile: NamingProfile) -> str:
    """Namensrumpf für .nfo, .sfv, .m3u und Cover.

    Begleitdateien sind Dateien - sie folgen deshalb der Schreibweise der
    Dateien, nicht der des Verzeichnisses. Ein Ordner darf
    ``Der_Artist-Das_Album-2026-GRP`` heißen und die Dateien darin trotzdem
    durchgehend klein.
    """
    pattern = profile.companion_pattern or profile.dir_pattern
    ctx = NameContext(release=release, group=profile.group)
    return profile.render_name(compile_pattern(pattern), ctx, Scope.FILENAME)


def companion_name(release: Release, suffix: str, profile: NamingProfile,
                   stem: Optional[str] = None) -> str:
    """Vollständiger Dateiname einer Begleitdatei, inklusive Präfixregel."""
    if not suffix.startswith("."):
        suffix = "." + suffix
    base = stem if stem is not None else companion_stem(release, profile)
    prefix = (profile.companion_prefix
              if suffix.lower() in profile.prefixed_suffixes else "")
    return f"{prefix}{base}{suffix.lower()}"


def future_companion_stem(release: Release, profile: NamingProfile) -> str:
    """Namensrumpf der Begleitdateien *nach* einer Umbenennung.

    ``companion_stem`` geht vom aktuellen Verzeichnisnamen aus. Beim Planen
    ist aber noch nichts umbenannt - dann wird der kuenftige gebraucht, und
    zwar in der Schreibweise der Dateien, nicht der des Verzeichnisses.
    """
    pattern = profile.companion_pattern or profile.dir_pattern
    if pattern == "#Fullrelease":
        pattern = profile.dir_pattern
    ctx = NameContext(release=release, group=profile.group)
    return profile.render_name(compile_pattern(pattern), ctx, Scope.FILENAME)


def release_dirname(release: Release, profile: NamingProfile) -> str:
    ctx = NameContext(release=release, group=profile.group)
    return profile.render_name(compile_pattern(profile.dir_pattern), ctx,
                               Scope.DIRECTORY)


def disc_dirname(release: Release, disc: Disc, profile: NamingProfile) -> str:
    ctx = NameContext(release=release, disc=disc, group=profile.group)
    return profile.render_name(compile_pattern(profile.disc_dir_pattern), ctx,
                               Scope.DIRECTORY)


def plan_rename(release: Release, root: str | Path,
                profile: NamingProfile) -> RenamePlan:
    """Berechnet alle Umbenennungen, ohne etwas anzufassen.

    Drei Stufen, jeweils in sich abgeschlossen: erst Dateien innerhalb ihres
    Verzeichnisses, dann CD-Verzeichnisse, zuletzt das Wurzelverzeichnis.
    Dadurch bleiben die Pfade jeder Stufe während der Planung gültig.
    """
    root = Path(root)
    plan = RenamePlan()

    # Ein CUE-Image behaelt seinen Namen: Das CUE verweist mit "FILE" darauf.
    # Umbenannt passte es nicht mehr und wuerde beim naechsten Einlesen
    # ignoriert. Frueher hiess das Image danach wie sein *erster* Track.
    images = release.images

    # --- Stufe 1: Dateien --------------------------------------------------
    per_directory: dict[Path, set[str]] = {}
    for disc in release.discs:
        for track in disc.tracks:
            if not track.path:
                plan.warnings.append(
                    f"Track {disc.number}-{track.no} hat keinen Dateipfad, übersprungen")
                continue
            src = Path(track.path)
            if track.path in images:
                if not any(op.src == src for op in plan.ops):
                    plan.ops.append(RenameOp(src, src, "file"))
                    per_directory.setdefault(src.parent, set()).add(
                        src.name.lower())
                    plan.warnings.append(
                        f"{src.name}: CUE-Image behält seinen Namen - das CUE "
                        "verweist darauf")
                continue
            stem = track_stem(release, track, disc, profile)
            name = f"{stem}{src.suffix.lower()}"

            if len(name) > profile.max_file_length:
                plan.warnings.append(
                    f"{name} ist {len(name)} Zeichen lang "
                    f"(Grenze {profile.max_file_length})")

            if any(op.src == src for op in plan.ops):
                # Mehrere Tracks aus einem CUE zeigen auf dieselbe Datei.
                continue
            taken = per_directory.setdefault(src.parent, set())
            if name.lower() in taken:
                plan.collisions.append(f"Namenskollision in {src.parent.name}: {name}")
            taken.add(name.lower())
            plan.ops.append(RenameOp(src, src.parent / name, "file"))

    # --- Stufe 1b: Cover --------------------------------------------------
    from .companions import find_covers

    covers = find_covers(root)
    # Der Zielname der Cover folgt dem *neuen* Verzeichnisnamen - aber in der
    # Schreibweise der Dateien, denn ein Cover ist eine Begleitdatei.
    cover_stem = future_companion_stem(release, profile)
    for index, cover in enumerate(covers):
        stem = cover_stem
        if len(covers) > 1:
            stem = f"{stem}-{index + 1:02d}"
        name = companion_name(release, cover.suffix, profile, stem=stem)
        plan.ops.append(RenameOp(cover, cover.parent / name, "file"))

    # --- Stufe 2: CD-Verzeichnisse ----------------------------------------
    if release.multi_disc:
        seen: set[str] = set()
        places = [disc.directory(root) for disc in release.discs]
        for index, (disc, directory) in enumerate(zip(release.discs, places)):
            if directory == root:
                continue
            if any(directory == other or directory in other.parents
                   for i, other in enumerate(places) if i != index):
                # Enthaelt auch eine andere CD - welcher Nummer sollte er
                # folgen? Frueher waren das zwei Umbenennungen desselben
                # Ordners, und die zweite brach ab.
                warning = (f"{directory.name}: enthält mehrere CDs - der "
                           "Ordner behält seinen Namen")
                if warning not in plan.warnings:
                    plan.warnings.append(warning)
                continue
            name = disc_dirname(release, disc, profile)
            if name.lower() in seen:
                plan.collisions.append(f"CD-Verzeichnisse kollidieren: {name}")
            seen.add(name.lower())
            plan.ops.append(RenameOp(directory, directory.parent / name, "disc"))

    # --- Stufe 3: Wurzelverzeichnis ---------------------------------------
    dirname = release_dirname(release, profile)
    if not dirname:
        plan.collisions.append(
            "Der Verzeichnisname waere leer - das Muster liefert nichts")
        _check_existing_targets(plan)
        return plan
    if len(dirname) > profile.max_dir_length:
        plan.warnings.append(
            f"Releasename ist {len(dirname)} Zeichen lang "
            f"(Grenze {profile.max_dir_length})")
    plan.ops.append(RenameOp(root, root.parent / dirname, "root"))

    _check_existing_targets(plan)
    return plan


def _check_existing_targets(plan: RenamePlan) -> None:
    """Meldet Ziele, die bereits auf der Platte liegen.

    Quellen des Plans zaehlen nicht: die weichen im Lauf der Ausfuehrung
    ohnehin. Alles andere waere ein Ueberschreiben fremder Daten.
    """
    sources = {op.src for op in plan.ops}
    for op in plan.ops:
        if not op.changed or op.dst in sources:
            continue
        if os.path.lexists(op.dst) and not _same_entry(op.src, op.dst):
            plan.collisions.append(f"Ziel existiert bereits: {op.dst}")


def _same_entry(src: Path, dst: Path) -> bool:
    """Ist ``dst`` nur ein anderer Name fuer ``src``?

    Auf Dateisystemen ohne Unterscheidung von Gross- und Kleinschreibung
    (FAT/exFAT-Sticks, SMB-Freigaben) "existiert" ``track.mp3`` bereits,
    wenn ``Track.mp3`` umbenannt werden soll - es ist aber dieselbe Datei.
    Das ist keine Kollision; ``apply_plan`` benennt ueber einen
    Zwischennamen um und kommt damit zurecht.
    """
    try:
        return src.exists() and src.samefile(dst)
    except OSError:
        return False


# =============================================================== Ausführung


def apply_plan(plan: RenamePlan, release: Optional[Release] = None,
               force: bool = False) -> list[RenameOp]:
    """Führt den Plan aus und aktualisiert optional die Pfade im Release.

    Umbenennungen laufen zweistufig über temporäre Namen. Das ist nötig, weil
    Zielnamen mit noch vorhandenen Quellnamen kollidieren können - etwa beim
    Tausch zweier Tracknummern oder bei einer reinen Schreibweisenänderung auf
    einem Dateisystem, das Groß- und Kleinschreibung nicht unterscheidet.
    """
    if plan.collisions and not force:
        raise ValueError("Plan hat Kollisionen: " + "; ".join(plan.collisions))

    done: list[RenameOp] = []
    stages: list[dict[Path, Path]] = []
    new_root: Optional[Path] = None
    for kind in ("file", "disc", "root"):
        stage = [RenameOp(_remap(op.src, stages), _remap(op.dst, stages), op.kind)
                 for op in plan.ops if op.kind == kind and op.changed]
        stage = [op for op in stage if op.changed]
        if not stage:
            continue
        done += stage
        if kind == "root":
            new_root = stage[-1].dst
        stages.append({op.src: op.dst for op in stage})
    root = next((op.src for op in plan.ops if op.kind == "root"), None)
    rename_stages([list(stage.items()) for stage in stages], root)

    if release is not None:
        _update_release_paths(release, stages, new_root)
    return done


#: So heissen Dateien und Ordner, waehrend sie auf ihren neuen Namen warten
TEMPORARY = ".mp3releaser-"


def rename_stages(stages: Sequence[Sequence[tuple[Path, Path]]],
                  root: Optional[Path] = None) -> None:
    """Benennt Stufe fuer Stufe um - ganz oder gar nicht.

    Innerhalb einer Stufe gelten alle Paare gleichzeitig: Zwei Dateien duerfen
    ihre Namen tauschen. Deshalb weichen erst alle auf Zwischennamen aus und
    bekommen dann ihren neuen. Vorwaerts (:func:`apply_plan`) und rueckwaerts
    (:mod:`releaser.undo`) laeuft das ueber dieselbe Funktion.

    Verknuepfungen im Release, die auf etwas darin zeigen, ziehen mit;
    ``root`` ist der Ordner, in dem sie gesucht werden.

    Scheitert ein Schritt, steht danach alles wieder unter dem alten Namen.
    """
    token = uuid4().hex[:8]
    links = _moving_links(root, [dict(stage) for stage in stages])
    #: je Stufe: [wo es gerade liegt, wo es herkommt]
    finished: list[list[list[Path]]] = []
    try:
        # Zuerst, solange alles noch an seinem alten Platz liegt: So steht
        # nach einem Fehler auch das alte Ziel wieder an derselben Stelle
        for link, (_before, after) in links.items():
            _point_to(link, after, token)
        for stage in stages:
            moved: list[list[Path]] = []
            finished.append(moved)
            for index, (src, _dst) in enumerate(stage):
                waiting = src.parent / f"{TEMPORARY}{token}-{index}"
                src.rename(waiting)
                moved.append([waiting, src])
            for entry, (_src, dst) in zip(moved, stage):
                dst.parent.mkdir(parents=True, exist_ok=True)
                _rename_free(entry[0], dst)
                entry[0] = dst
    except BaseException as exc:
        stuck = _rollback(finished, token)
        for link, (before, _after) in links.items():
            try:
                _point_to(link, before, token)
            except OSError as problem:
                stuck.append(f"{link} zeigte auf {before} ({problem})")
        if stuck:
            raise OSError(
                f"{exc} - und nicht alles kam an seinen alten Platz zurück: "
                + "; ".join(stuck)) from exc
        raise


def _moving_links(root: Optional[Path], stages: Sequence[dict[Path, Path]]
                  ) -> dict[Path, tuple[str, str]]:
    """Verknuepfungen, die nach dem Umbenennen ins Leere zeigten.

    ``folder.jpg`` als Verknuepfung auf ``cover.jpg``: Bekommt das Cover einen
    neuen Namen, muss die Verknuepfung ihn kennen. Rueckgabe je Verknuepfung
    ihr Ziel jetzt und danach, so wie es in ihr steht. Was aus dem Release
    hinauszeigt, bleibt unberuehrt.
    """
    links: dict[Path, tuple[str, str]] = {}
    if root is None or not stages:
        return links
    # Ein voller Pfad kann das Release anders nennen als der Aufruf: Der war
    # vielleicht relativ, oder ein Ordner darueber ist selbst eine Verknuepfung
    # (/home -> /var/home)
    aliases = (Path(os.path.abspath(root)),
               Path(os.path.realpath(root.parent)) / root.name)
    for folder, folders, files in os.walk(root):
        for name in (*folders, *files):
            link = Path(folder, name)
            if not link.is_symlink():
                continue
            before = os.readlink(link)
            if os.path.isabs(before):
                target = Path(os.path.normpath(before))
                alias = next((alias for alias in aliases
                              if target.is_relative_to(alias)), None)
                if alias is None:
                    continue
                goal = _remap(root / target.relative_to(alias), stages)
                goal = Path(os.path.normpath(
                    alias.parent / os.path.relpath(goal, root.parent)))
                if goal != target:
                    links[link] = (before, str(goal))
                continue
            target = Path(os.path.normpath(link.parent / before))
            if not target.is_relative_to(root):
                continue
            home = _remap(link, stages).parent
            goal = _remap(target, stages)
            if Path(os.path.normpath(home / before)) != goal:
                links[link] = (before, os.path.relpath(goal, home))
    return links


def _point_to(link: Path, target: str, token: str) -> None:
    """Gibt einer Verknuepfung ein neues Ziel - in einem Schritt."""
    if os.readlink(link) == target:
        return
    fresh = link.parent / f"{TEMPORARY}{token}-v"
    os.symlink(target, fresh)
    try:
        os.replace(fresh, link)
    except OSError:
        fresh.unlink()
        raise


def _rename_free(src: Path, dst: Path) -> None:
    """Benennt um, aber nie auf einen Namen, den schon etwas anderes traegt.

    ``rename`` ersetzt unter Linux eine vorhandene Datei ohne Rueckfrage.
    """
    if os.path.lexists(dst):
        raise FileExistsError(errno.EEXIST, "Ziel existiert bereits", str(dst))
    src.rename(dst)


def _rollback(finished: Sequence[Sequence[list[Path]]], token: str) -> list[str]:
    """Macht alle bereits ausgefuehrten Umbenennungen rueckgaengig.

    Ohne das bliebe bei einem Fehler ein halb umbenanntes Release zurueck -
    inklusive temporaerer Namen, die den naechsten Versuch blockieren.

    Auch der Rueckweg geht ueber Zwischennamen: Hatten zwei Dateien ihre Namen
    getauscht, war der alte Name der einen noch von der anderen belegt - das
    Zurueckbenennen ersetzte sie, und ihr Inhalt war weg.

    Rueckgabe: was nicht an seinen alten Platz zurueckkam, und wo es liegt.
    """
    stuck: list[str] = []
    for stage in reversed(finished):
        for index, entry in enumerate(stage):
            current = entry[0]
            if current.name.startswith(f"{TEMPORARY}{token}"):
                continue
            waiting = current.parent / f"{TEMPORARY}{token}-z{index}"
            try:
                current.rename(waiting)
                entry[0] = waiting
            except OSError:
                pass                    # faellt gleich beim Zuruecksetzen auf
        for current, original in stage:
            if current == original:
                continue
            try:
                original.parent.mkdir(parents=True, exist_ok=True)
                _rename_free(current, original)
            except OSError as exc:
                stuck.append(f"{original} liegt jetzt unter {current} ({exc})")
    return stuck


def _remap(path: Path, stages: Sequence[dict[Path, Path]]) -> Path:
    """Zieht ausgeführte Umbenennungen nach.

    Die Stufen wirken nacheinander - eine Datei wird erst selbst umbenannt,
    dann ihr CD-Verzeichnis, zuletzt das Wurzelverzeichnis. *Innerhalb* einer
    Stufe darf dagegen nur ein Treffer greifen: bei einem Zyklus (zwei Dateien
    tauschen ihre Namen) würde ein zweiter Treffer die Datei wieder auf den
    Ausgangsnamen zurückdrehen.
    """
    for mapping in stages:
        for src, dst in mapping.items():
            if path == src:
                path = dst
                break
            if path.is_relative_to(src):
                path = dst / path.relative_to(src)
                break
    return path


def _update_release_paths(release: Release, stages: Sequence[dict[Path, Path]],
                          new_root: Optional[Path]) -> None:
    for track in release.tracks:
        if track.path:
            track.path = str(_remap(Path(track.path), stages))
    if new_root is not None:
        release.dirname = new_root.name


#: Das Original warnte, wenn .nfo/.m3u/.sfv zu lang wurden - lange Namen
#: ueberleben manche Uebertragungswege nicht.
MAX_COMPANION_NAME = 64


def check_filename_lengths(paths: Sequence[Path],
                           limit: int = MAX_COMPANION_NAME) -> list[str]:
    """Meldet erzeugte Dateinamen, die eine Laengengrenze reissen."""
    return [f"{p.name} ist {len(p.name)} Zeichen lang (Grenze {limit})"
            for p in paths if len(p.name) > limit]


def format_plan(plan: RenamePlan, root: Path) -> str:
    """Menschenlesbare Vorschau."""
    lines: list[str] = []
    for op in plan.changes:
        try:
            src = op.src.relative_to(root.parent)
            dst = op.dst.relative_to(root.parent)
        except ValueError:
            src, dst = op.src, op.dst
        lines.append(f"  {src}  ->  {dst}")
    if not lines:
        lines.append("  (nichts zu tun)")
    for warning in plan.warnings:
        lines.append(f"  ! {warning}")
    for collision in plan.collisions:
        lines.append(f"  x {collision}")
    return "\n".join(lines)
