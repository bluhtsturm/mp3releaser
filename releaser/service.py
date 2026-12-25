"""Dienstschicht.

Hier liegen die Abläufe, die alle Oberflächen brauchen: scannen, taggen,
umbenennen, Begleitdateien erzeugen, prüfen. Die Funktionen geben
Ergebnisobjekte zurück und schreiben **nichts** auf die Konsole - Ausgabe ist
Sache der jeweiligen Oberfläche.

Das ist die Voraussetzung dafür, dass CLI, Desktop-Anwendung und
Weboberfläche wirklich dasselbe Programm sind und nicht drei Nachbauten mit
je eigenen Abweichungen. Was hier nicht steht, kann in einer Oberfläche
anders funktionieren als in der anderen - und genau das soll nicht passieren.

Alles, was Daten verändert, läuft weiterhin zweistufig: erst ein Plan, den
man ansehen kann, dann die Ausführung.
"""

from __future__ import annotations

import os
from contextlib import suppress
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path
from typing import Iterable, Optional

from .config import ConfigError
from .model import Release
from .provenance import Origin, OriginMap
from .naming import (
    NamingProfile,
    RenamePlan,
    apply_plan,
    check_filename_lengths,
    companion_name,
    companion_stem,
    plan_rename,
)
from .playlist import write_release_m3us
from .sfv import VerifyResult, verify_sfv, write_release_sfvs
from .skl import Template
from .tags import Settings
from .tagwriter import TagPlan, TagProfile, apply_tags, plan_tags
from .text import write_nfo


#: Voreinstellung der Anwendungen: Ordner kapitalisiert, Dateien klein - die
#: in der Szene uebliche Schreibweise. Die Bibliothek selbst bleibt bei
#: "klein fuer beides", damit eingebettete Aufrufe sich nicht unbemerkt
#: aendern; wer die Anwendung startet, bekommt diese Voreinstellung.
PRESET_CASE: dict[str, str] = {"directory": "capitalize", "file": "lower"}

#: Format des vorbelegten Releasedatums (``strftime``). Ein leeres Format
#: schaltet das Vorbelegen ab - einstellbar unter ``[build]
#: release_date_format``.
RELEASE_DATE_FORMAT = "%Y-%m-%d"


def naming_from_config(config=None, group: Optional[str] = None,
                       **overrides) -> NamingProfile:
    """Baut das Namensprofil aus der Konfiguration.

    Eine Stelle fuer alle Oberflaechen - sonst zeigt die eine Fassung andere
    Namen an als die andere, obwohl beide denselben Kern benutzen.
    """
    from dataclasses import replace

    from .naming import Scope
    from .text import CharCase

    section = config.section("naming") if config is not None else {}
    base = NamingProfile()
    # "case" gilt fuer beide Geltungsbereiche, case_dir/case_file schlagen
    # es - dieselbe Regel wie auf der Kommandozeile. Frueher werteten nur
    # die CLI "case", "pipeline" und "companion_pattern" aus; Desktop und
    # Weboberflaeche uebergingen sie stillschweigend.
    case = section.get("case")
    try:
        charcase = {
            Scope.DIRECTORY: CharCase(
                section.get("case_dir", case or PRESET_CASE["directory"])),
            Scope.FILENAME: CharCase(
                section.get("case_file", case or PRESET_CASE["file"])),
            Scope.TAG: CharCase.UNCHANGED,
            Scope.NFO: CharCase.UNCHANGED,
        }
    except ValueError as exc:
        raise ConfigError(f"[naming] unbekannte Schreibweise: {exc}") from exc
    values = dict(
        dir_pattern=section.get("dir_pattern", base.dir_pattern),
        file_pattern=section.get("file_pattern", base.file_pattern),
        group=group if group is not None else section.get("group", ""),
        space_char=section.get("space", base.space_char),
        pipeline=tuple(_as_list(section.get("pipeline", base.pipeline))),
        companion_prefix=section.get("companion_prefix", base.companion_prefix),
        companion_pattern=section.get("companion_pattern",
                                      base.companion_pattern),
        charcase=charcase,
    )
    # Ausdrueckliche Vorgaben des Aufrufers schlagen die Datei - als
    # Woerterbuch zusammengefuehrt, damit ein doppelt genannter Schluessel
    # kein TypeError wird.
    values.update(overrides)
    profile = replace(base, **values)
    if not section.get("prefix_all", True):
        profile = replace(profile, prefixed_suffixes=UNPREFIXED_COMPANIONS)
    return profile


def naming_settings(naming: NamingProfile) -> dict:
    """Was die Oberflaechen unter ``[naming]`` als Standard speichern.

    Die Umkehrung von :func:`naming_from_config` fuer alles, was sich in den
    Oberflaechen einstellen laesst - Desktop und Web speichern dasselbe.
    """
    from .naming import Scope
    from .text import CharCase

    return {
        "dir_pattern": naming.dir_pattern,
        "file_pattern": naming.file_pattern,
        "group": naming.group,
        "case_dir": naming.charcase.get(
            Scope.DIRECTORY, CharCase.UNCHANGED).value,
        "case_file": naming.charcase.get(
            Scope.FILENAME, CharCase.UNCHANGED).value,
        "companion_prefix": naming.companion_prefix,
        "prefix_all": ".sfv" in naming.prefixed_suffixes,
    }


#: Begleitdateien mit Praefix, wenn ``prefix_all`` aus ist - wie im Original.
UNPREFIXED_COMPANIONS: frozenset[str] = frozenset(
    {".nfo", ".jpg", ".jpeg", ".png", ".pdf"})


def _as_list(value) -> list:
    """Ein einzelner Wert, wo eine Liste erwartet wird, bleibt ein Eintrag.

    ``sfv_include = "log"`` ergab sonst ``("l", "o", "g")``.
    """
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


def tags_from_config(config=None) -> TagProfile:
    """Baut das Tag-Profil aus dem Abschnitt ``[tags]``.

    Die Kommandozeile las ``[tags]`` schon immer; die Desktop-Anwendung nahm
    stattdessen fest die Voreinstellung - dieselbe Konfiguration schrieb
    dort also andere Tags.
    """
    from .text import CharCase

    section = config.section("tags") if config is not None else {}
    base = TagProfile()
    try:
        charcase = CharCase(section.get("case", base.charcase.value))
    except ValueError as exc:
        raise ConfigError(f"[tags] unbekannte Schreibweise: {exc}") from exc
    id3v2 = section.get("id3v2", base.id3v2_version)
    if id3v2 not in (3, 4):
        raise ConfigError(f"[tags] id3v2 muss 3 oder 4 sein, nicht {id3v2!r}")

    def flag(key: str, default: bool) -> bool:
        return bool(section.get(key, default))

    return TagProfile(
        charcase=charcase,
        comment=str(section.get("comment", base.comment)),
        label_in_comment=flag("label_in_comment", base.label_in_comment),
        catalog_in_album=flag("catalog_in_album", base.catalog_in_album),
        album_addition=str(section.get("album_addition", base.album_addition)),
        write_totals=flag("write_totals", base.write_totals),
        write_disc_for_single=flag("write_disc_for_single",
                                   base.write_disc_for_single),
        write_id3v1=flag("write_id3v1", base.write_id3v1),
        id3v2_version=id3v2,
        strip_existing=flag("strip_existing", base.strip_existing),
        normalise_genre=flag("normalise_genre", base.normalise_genre),
        write_apev2=flag("write_apev2", base.write_apev2),
        write_lyrics3=flag("write_lyrics3", base.write_lyrics3),
    )


def build_options_from_config(config=None) -> "BuildOptions":
    """Baut die Erzeugungsoptionen aus dem Abschnitt ``[build]``.

    Die Vorlage bleibt aussen vor - die laden die Oberflaechen selbst, weil
    sie dabei auch Feldbreiten und Pruefungen brauchen.
    """
    section = config.section("build") if config is not None else {}
    return BuildOptions(
        audio_crc=bool(section.get("audio_crc", False)),
        sfv_comment=str(section.get("sfv_comment", "")),
        sfv_include=tuple(_as_list(section.get("sfv_include"))),
        clean=bool(section.get("clean", False)),
        use_catalog_no=bool(section.get("catalog_no", False)),
        m3u_windows_paths=bool(section.get("m3u_windows_paths", False)),
        release_date_format=str(section.get("release_date_format",
                                            RELEASE_DATE_FORMAT)),
        output_dir=output_dir_setting(section.get("output_dir")),
    )


def output_dir_setting(value) -> Optional[Path]:
    """``[build] output_dir`` als voller Pfad; leer heisst: kein Ausgabeordner."""
    text = str(value or "").strip()
    return full_path(Path(text).expanduser()) if text else None


def full_path(path: str | Path) -> Path:
    """Der volle Pfad, ohne ``..``.

    Wird ein Ordner umbenannt, fuehrt ``album/../aus`` danach ins Leere, und
    ``.`` laesst sich gar nicht erst umbenennen. Verknuepfungen bleiben stehen,
    wie sie angegeben sind; nur was vor einem ``..`` liegt, muss das System
    aufloesen - rein am Text gekuerzt, kaeme ein anderer Ordner heraus.
    """
    path = Path(path).absolute()
    if ".." not in path.parts:
        return path
    if path.name == "..":
        return path.resolve()
    return path.parent.resolve() / path.name


#: Name der mitgelieferten Standardvorlage
STANDARD_TEMPLATE = "standard.skl"


def bundled_template() -> Optional[Path]:
    """Die mitgelieferte Standardvorlage, sofern auffindbar.

    Gesucht wird dort, wo die drei Auslieferungsformen sie ablegen: im
    AppImage unter ``$APPDIR/usr/share/mp3releaser``, im Container und im
    Quelltext unter ``templates/``. Ohne Fund gibt es keine Voreinstellung -
    dann muss eine Vorlage gewaehlt werden, wie vorher auch.
    """
    candidates = []
    appdir = os.environ.get("APPDIR")
    if appdir:
        candidates.append(Path(appdir) / "usr" / "share" / "mp3releaser"
                          / STANDARD_TEMPLATE)
    candidates.append(Path(__file__).resolve().parents[1] / "templates"
                      / STANDARD_TEMPLATE)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def template_setting(path: str | Path) -> str:
    """Wie eine Vorlage in der Konfiguration abgelegt wird.

    Die mitgelieferten Vorlagen liegen im AppImage unter einem Pfad, der bei
    jedem Start anders heisst (``/tmp/.mount_…``). Gespeichert, zeigte er beim
    naechsten Start ins Leere. Fuer sie steht deshalb nur der Dateiname in der
    Konfiguration; :func:`find_template` findet sie darueber wieder. Alle
    anderen Vorlagen bekommen einen absoluten Pfad, damit es nicht darauf
    ankommt, aus welchem Verzeichnis das Programm gestartet wird.
    """
    path = Path(path).expanduser()
    bundled = bundled_template()
    if bundled is not None:
        try:
            if path.resolve().parent == bundled.resolve().parent:
                return path.name
        except OSError:
            pass
    return str(path.absolute())


def template_label(path: Optional[str | Path]) -> str:
    """Wie eine Vorlage angezeigt wird - so, wie sie gespeichert wird."""
    if path is None:
        return "(keine)"
    value = template_setting(path)
    return value if Path(value).is_absolute() else f"{value} (mitgeliefert)"


def find_template(value: str | Path) -> Optional[Path]:
    """Sucht eine Vorlage, wie sie in Konfiguration oder Aufruf steht.

    Ein Pfad gilt wie angegeben. Ein blosser Dateiname, den es hier nicht
    gibt, wird bei den mitgelieferten Vorlagen gesucht - so legt
    :func:`template_setting` sie ab.
    """
    path = Path(value).expanduser()
    if path.is_file():
        return path
    bundled = bundled_template()
    if bundled is not None and len(path.parts) == 1:
        candidate = bundled.parent / path.name
        if candidate.is_file():
            return candidate
    return None


@dataclass
class BuildOptions:
    """Was beim Erzeugen der Begleitdateien entsteht und wie."""

    template: Optional[Path] = None
    nfo: bool = True
    sfv: bool = True
    m3u: bool = True
    clean: bool = False
    audio_crc: bool = False
    sfv_comment: str = ""
    sfv_include: tuple[str, ...] = ()
    use_catalog_no: bool = False
    codepage: str = "cp437"
    #: Rueckwaerts-Schraegstriche in der M3U wie beim Original
    m3u_windows_paths: bool = False
    #: leeres Releasedatum beim Einlesen mit dem heutigen Datum fuellen -
    #: in diesem Format; leer = nicht vorbelegen
    release_date_format: str = RELEASE_DATE_FORMAT
    #: das fertige Release zum Schluss hierher schieben - siehe
    #: :mod:`releaser.output`; None = es bleibt, wo es ist
    output_dir: Optional[Path] = None


@dataclass
class ScanOutcome:
    release: Release
    root: Path
    warnings: list[str] = field(default_factory=list)
    #: Herkunft der einzelnen Werte - Oberflächen zeigen sie am Feld an
    origins: OriginMap = field(default_factory=OriginMap)


@dataclass
class BuildOutcome:
    root: Path
    created: list[Path] = field(default_factory=list)
    removed: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    #: Kollisionen aus einem vorgeschalteten Umbenennen
    collisions: list[str] = field(default_factory=list)
    #: Protokolleintrag der neu angelegten Dateien (``None``: keine neuen)
    journal: Optional[object] = None

    @property
    def ok(self) -> bool:
        return not self.collisions


# ---------------------------------------------------------------- Einlesen


def scan(directory: str | Path, strict: bool = False,
         release_date_format: str = RELEASE_DATE_FORMAT) -> ScanOutcome:
    """Verzeichnis einlesen. Der Audio-Layer wird erst hier geladen.

    Ab hier gelten volle Pfade, siehe :func:`full_path`.
    """
    from .audio import scan_directory

    root = full_path(directory)
    result = scan_directory(root, strict=strict)
    fill_release_date(result.release, result.origins, release_date_format)
    return ScanOutcome(release=result.release, root=root,
                       warnings=list(result.warnings), origins=result.origins)


def fill_release_date(release: Release, origins: Optional[OriginMap] = None,
                      fmt: str = RELEASE_DATE_FORMAT, today=None) -> bool:
    """Belegt ein leeres Releasedatum mit dem heutigen Datum vor.

    Das Releasedatum einer NFO ist der Tag, an dem das Release entsteht -
    fast immer also heute. Bisher blieb das Feld leer, bis man es von Hand
    ausfuellte. Ein vorhandener Wert bleibt unangetastet, ebenso alles bei
    leerem ``fmt``. ``today`` ist fuer Tests da.
    """
    if release.release_date or not fmt:
        return False
    from datetime import date

    release.release_date = (today or date.today()).strftime(fmt)
    if origins is not None:
        origins.set("release_date", Origin.SYSTEM)
    return True


# ------------------------------------------------------------------ Tags


def preview_tags(release: Release, profile: TagProfile) -> TagPlan:
    return plan_tags(release, profile)


def write_tags(release: Release, profile: TagProfile) -> list[Path]:
    """Schreibt die Tags. Das Rueckgaengig-Protokoll fuehrt ``apply_tags``."""
    written = apply_tags(plan_tags(release, profile), profile)
    refresh_sizes(release)
    return written


def refresh_sizes(release: Release) -> None:
    """Liest die Dateigroessen nach dem Tag-Schreiben neu ein.

    Tags aendern die Dateigroesse - ein neuer ID3v2-Block, ein angehaengtes
    ID3v1 oder APEv2. Das Modell hielt aber die Groessen vom Einlesen fest,
    und ``#Size`` in der anschliessend erzeugten .nfo stimmte nicht mehr mit
    den Dateien ueberein. Tracks aus einem CUE teilen sich eine Datei; ihre
    Anteile werden im alten Verhaeltnis neu verteilt.
    """
    by_path: dict[str, list] = {}
    for track in release.tracks:
        if track.path:
            by_path.setdefault(track.path, []).append(track)
    for path, tracks in by_path.items():
        try:
            size = Path(path).stat().st_size
        except OSError:
            continue
        if len(tracks) == 1:
            tracks[0].size_bytes = size
            continue
        before = sum(t.size_bytes for t in tracks)
        if before <= 0:
            continue
        for track in tracks:
            track.size_bytes = int(size * track.size_bytes / before)


# ------------------------------------------------------------ Umbenennen


def preview_rename(release: Release, root: str | Path,
                   profile: NamingProfile) -> RenamePlan:
    return plan_rename(release, Path(root), profile)


def perform_rename(release: Release, root: str | Path,
                   profile: NamingProfile) -> tuple[RenamePlan, Path]:
    """Führt die Umbenennung aus und gibt den neuen Wurzelpfad zurück.

    Bei Kollisionen wird nichts angefasst; das erkennt der Aufrufer an
    ``plan.is_safe``.
    """
    root = Path(root)
    plan = plan_rename(release, root, profile)
    if not plan.is_safe:
        return plan, root

    done = apply_plan(plan, release)
    # Umbenennen laesst sich nicht aus den Dateien zurueckrechnen - hinterher
    # weiss niemand mehr, wie es vorher hiess. Deshalb ein Protokoll.
    from . import undo as undo_journal

    plan.journal = undo_journal.record(
        ((op.src, op.dst) for op in done), release.dirname,
        stages=[len(list(ops)) for _kind, ops in groupby(done,
                                                         lambda op: op.kind)])
    # Der Plan weiss, wo der Ordner jetzt liegt. Frueher wurde er vom ersten
    # Track aus am Namen gesucht - und hiess der CD-Ordner wie das Release,
    # galt CD 1 als das ganze Release.
    return plan, next((op.dst for op in done if op.kind == "root"), root)


# -------------------------------------------------------- Begleitdateien


def read_template(options: BuildOptions) -> Optional[Template]:
    """Die Vorlage für die .nfo, fertig gelesen - ``None``, wenn keine .nfo
    gewünscht ist.

    Ein eigener Schritt, damit er *vor* dem ersten Schreiben stehen kann:
    Fehlte die Vorlage, fiel das früher erst auf, wenn Tags und Umbenennung
    erledigt und mit ``--clean`` die alten Begleitdateien schon gelöscht waren.
    """
    if not options.nfo:
        return None
    if options.template is None:
        raise ValueError("für die .nfo wird eine Vorlage gebraucht")
    return Template.from_file(options.template, codepage=options.codepage)


def build(release: Release, root: str | Path, options: BuildOptions,
          naming: Optional[NamingProfile] = None,
          template: Optional[Template] = None) -> BuildOutcome:
    """Erzeugt .nfo, .sfv und .m3u für ein bereits eingelesenes Release.

    Geht dabei etwas schief, ist danach alles wie vorher: was schon angelegt
    war, verschwindet, was überschrieben oder aufgeräumt wurde, kommt zurück.
    """
    root = Path(root)
    template = template or read_template(options)
    companions = _read_companions(root)
    try:
        return _build(release, root, options, naming, template)
    except BaseException:
        _restore_companions(root, companions)
        raise


def _read_companions(root: Path) -> dict[Path, Optional[bytes]]:
    from .companions import find_companions

    found: dict[Path, Optional[bytes]] = {}
    for path in find_companions(root):
        try:
            found[path] = path.read_bytes()
        except OSError:
            found[path] = None          # gibt es, laesst sich aber nicht sichern
    return found


def _restore_companions(root: Path,
                        before: dict[Path, Optional[bytes]]) -> None:
    """Stellt den Stand vor einem gescheiterten Lauf wieder her."""
    from .companions import find_companions

    for path in find_companions(root):
        if path not in before:
            with suppress(OSError):
                path.unlink()
    for path, content in before.items():
        if content is None:
            continue
        with suppress(OSError):
            if not path.is_file() or path.read_bytes() != content:
                path.write_bytes(content)


def _build(release: Release, root: Path, options: BuildOptions,
           naming: Optional[NamingProfile],
           template: Optional[Template]) -> BuildOutcome:
    # Ohne ausdrueckliches Profil die gemeinsame Voreinstellung nehmen, nicht
    # die Bibliotheksvorgabe - sonst benennt ein Aufruf ohne Profil anders als
    # jede Oberflaeche.
    naming = naming or naming_from_config()
    outcome = BuildOutcome(root=root)
    # Was schon da war - vor dem Aufraeumen gemerkt. Ins Protokoll kommt nur,
    # was dieser Lauf neu anlegt; eine vorhandene .nfo, die er ueberschreibt,
    # darf eine Ruecknahme nicht loeschen.
    existed = _files_below(root)

    if options.clean:
        from .companions import remove_companions

        outcome.removed = remove_companions(root)

    if template is not None:
        target = root / companion_name(release, ".nfo", naming)
        write_nfo(target,
                  template.render(release, Settings(codepage=options.codepage)),
                  codepage=options.codepage)
        outcome.created.append(target)

    # Ein Rumpf fuer alle Begleitdateien - sonst folgt die .nfo dem
    # eingestellten Muster und .sfv/.m3u heissen anders. Das Praefix haengt
    # an der Endung, deshalb je Endung einmal fragen: .sfv und .m3u bilden
    # ihren Namen selbst und kennen die Praefixregel nicht.
    stem = companion_stem(release, naming)

    def stem_for(suffix: str) -> str:
        return companion_name(release, suffix, naming,
                              stem=stem)[:-len(suffix)]

    if options.sfv:
        outcome.created += write_release_sfvs(
            release, root,
            comments=[options.sfv_comment] if options.sfv_comment else [],
            extra_extensions=options.sfv_include,
            use_catalog_no=options.use_catalog_no,
            with_audio_crc=options.audio_crc,
            stem=stem_for(".sfv"),
        )

    if options.m3u:
        outcome.created += write_release_m3us(
            release, root, use_catalog_no=options.use_catalog_no,
            stem=stem_for(".m3u"), windows_paths=options.m3u_windows_paths)

    outcome.warnings += check_filename_lengths(outcome.created)

    from . import undo as undo_journal

    outcome.journal = undo_journal.record_created(
        [path for path in outcome.created if path not in existed], root.name)
    return outcome


def _files_below(root: Path) -> set[Path]:
    try:
        return {path for path in root.rglob("*") if path.is_file()}
    except OSError:
        return set()


def process(directory: str | Path, options: BuildOptions,
            naming: Optional[NamingProfile] = None,
            tags: Optional[TagProfile] = None,
            do_tag: bool = False, do_rename: bool = False,
            strict: bool = False) -> BuildOutcome:
    """Der komplette Ablauf in einem Aufruf.

    Die Reihenfolge ist nicht beliebig: erst taggen, dann umbenennen, dann
    die Begleitdateien. Entstünde das SFV vor dem Tag-Lauf, wären sämtliche
    Prüfsummen sofort falsch.
    """
    scanned = scan(directory, strict=strict,
                   release_date_format=options.release_date_format)
    release, root = scanned.release, scanned.root
    outcome = BuildOutcome(root=root, warnings=list(scanned.warnings))
    naming = naming or naming_from_config()
    # Vor dem ersten Schreiben - und festgehalten, falls die Vorlage in dem
    # Ordner liegt, der gleich umbenannt wird
    template = read_template(options)

    future = root.name
    if do_rename:
        # Erst pruefen, dann anfassen: Frueher waren die Tags schon
        # geschrieben, wenn das Umbenennen danach an einer Kollision
        # scheiterte - ein halb fertiges Release.
        preview = plan_rename(release, root, naming)
        if not preview.is_safe:
            outcome.warnings += preview.warnings
            outcome.collisions = list(preview.collisions)
            return outcome
        future = next((op.dst.name for op in preview.changes
                       if op.kind == "root"), root.name)

    if options.output_dir is not None:
        # Ebenso das Verschieben am Ende - unter dem kuenftigen Namen
        from .output import check_move

        problems = check_move(root, options.output_dir, future)
        if problems:
            outcome.collisions = problems
            return outcome

    if do_tag:
        profile = tags or TagProfile()
        plan = plan_tags(release, profile)
        outcome.warnings += plan.warnings
        apply_tags(plan, profile)
        refresh_sizes(release)

    if do_rename:
        plan, root = perform_rename(release, root, naming)
        outcome.warnings += plan.warnings
        if not plan.is_safe:
            outcome.collisions = list(plan.collisions)
            return outcome

    built = build(release, root, options, naming, template)
    outcome.root = built.root
    outcome.created = built.created
    outcome.removed = built.removed
    outcome.warnings += built.warnings

    if options.output_dir is not None:
        from .output import move_release

        old_root = outcome.root
        outcome.root, _entry = move_release(release, old_root,
                                            options.output_dir)
        outcome.created = [outcome.root / path.relative_to(old_root)
                           if path.is_relative_to(old_root) else path
                           for path in outcome.created]
    return outcome


# ---------------------------------------------------------------- Prüfen


def verify(sfv_path: str | Path,
           directory: Optional[str | Path] = None) -> VerifyResult:
    return verify_sfv(sfv_path, Path(directory) if directory else None)


def check_dupe(name: str, against: str | Path, threshold: float = 0.88):
    from .dupecheck import load, normalise

    index = load(against)
    return index, normalise(name), index.check(name, threshold=threshold)


def companion_names(release: Release, naming: NamingProfile,
                    suffixes: Iterable[str] = (".nfo", ".sfv", ".m3u")) -> dict[str, str]:
    """Wie die Begleitdateien heißen würden - für Vorschauen in Oberflächen."""
    return {suffix: companion_name(release, suffix, naming) for suffix in suffixes}
