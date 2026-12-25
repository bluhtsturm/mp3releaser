"""Das fertige Release in einen Ausgabeordner schieben.

Letzter Schritt von "Release erstellen", sofern ein Ausgabeordner eingestellt
ist: Eingang und Ausgang getrennt zu halten heisst, dass im Eingang nur liegt,
was noch zu tun ist.

**Ueber Dateisystemgrenzen.** Im Container sind Eingang und Ausgang meist
zwei Volumes - fuer den Kernel zwei Dateisysteme, und ``rename`` scheitert
dort mit ``EXDEV``. Dann wird kopiert und erst *nach* vollstaendiger Kopie das
Original geloescht. Die Kopie entsteht in einem eigenen Zwischenordner im Ziel
und bekommt ihren Namen erst, wenn sie fertig ist. Scheitert sie, verschwindet
der Zwischenordner; das Original bleibt, wie es war. Stuerzt das Programm dabei
ab, raeumt ein spaeterer Lauf ihn weg.

**Rueckgaengig.** Das Verschieben landet im selben Protokoll wie Umbenennen
und Taggen (:mod:`releaser.undo`), als eigener Eintrag - die Ruecknahme holt
das Release zurueck an seinen alten Platz.
"""

from __future__ import annotations

import errno
import os
import re
import shutil
from pathlib import Path
from typing import Optional
from uuid import uuid4

from .model import Release
from .naming import TEMPORARY


def move_path(src: Path, dst: Path) -> None:
    """Verschiebt eine Datei oder einen Ordner, notfalls per Kopie.

    ``dst`` darf noch nicht existieren - geprueft wird das vom Aufrufer, hier
    nur noch einmal als letzte Sicherung, damit nie etwas ueberschrieben wird.
    """
    src, dst = Path(src), Path(dst)
    if os.path.lexists(dst):
        raise FileExistsError(errno.EEXIST, "Ziel existiert bereits", str(dst))
    try:
        src.rename(dst)
        return
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
    # Eine halbe Kopie ist schlimmer als keine: sie blockierte den naechsten
    # Versuch und saehe aus wie ein fertiges Release. Aufgeraeumt wird aber nur
    # der eigene Zwischenordner - frueher war es der Zielname selbst, und hatte
    # inzwischen ein zweiter Lauf dort sein Release abgelegt, war dessen Ordner
    # weg.
    workshop = dst.parent / f"{TEMPORARY}{uuid4().hex[:8]}"
    workshop.mkdir()
    _sweep(workshop)
    try:
        copy = workshop / dst.name
        if src.is_dir():
            shutil.copytree(src, copy, symlinks=True)
        else:
            shutil.copy2(src, copy)
        _publish(copy, dst)
    except shutil.Error as exc:
        raise OSError(_reason(exc)) from exc
    finally:
        shutil.rmtree(workshop, ignore_errors=True)
    try:
        if src.is_dir() and not src.is_symlink():
            shutil.rmtree(src)
        else:
            src.unlink()
    except OSError as exc:
        raise OSError(f"Die Kopie liegt vollständig unter {dst}, das Original "
                      f"ließ sich aber nicht ganz löschen: {exc}") from exc


#: So heissen die Zwischenordner von move_path - und nur sie: Dateien, die beim
#: Umbenennen auf ihren neuen Namen warten, sind Originale und haben hinten
#: noch eine Nummer (naming.rename_stages).
_WORKSHOP = re.compile(re.escape(TEMPORARY) + r"[0-9a-f]{8}(-weg)?")

#: Sekunden ohne jede Aenderung, bis ein Zwischenordner als verlassen gilt
ABANDONED = 3600


def _sweep(own: Path) -> None:
    """Entfernt Zwischenordner, die ein abgestuerzter Lauf hinterlassen hat.

    Sie sind in der Oberflaeche nicht zu sehen und koennen so gross sein wie
    ein Release. Verloren geht nichts: Das Original wird erst geloescht, wenn
    die Kopie ihren Namen hat, und dann ist sie nicht mehr darin.

    Wird noch kopiert, aendert sich staendig etwas. Massgeblich ist ``ctime``;
    ``mtime`` uebernimmt die Kopie vom Original. Verglichen wird mit dem eben
    angelegten eigenen Ordner, denn auf einem Netzlaufwerk geht die Uhr des
    Servers.
    """
    try:
        now = own.stat().st_ctime
        leftovers = [Path(entry.path) for entry in os.scandir(own.parent)
                     if entry.name != own.name
                     and _WORKSHOP.fullmatch(entry.name)
                     and entry.is_dir(follow_symlinks=False)]
    except OSError:
        return
    for leftover in leftovers:
        try:
            if now - _last_change(leftover) < ABANDONED:
                continue
            # Erst umbenennen: Arbeitete doch noch jemand darin, scheitert
            # dessen Kopie sofort - statt unbemerkt unvollstaendig zu werden
            if not leftover.name.endswith("-weg"):
                leftover = leftover.rename(f"{leftover}-weg")
        except OSError:
            continue
        shutil.rmtree(leftover, ignore_errors=True)


def _last_change(folder: Path) -> float:
    newest = folder.lstat().st_ctime
    for place, folders, files in os.walk(folder):
        for name in (*folders, *files):
            newest = max(newest, os.lstat(os.path.join(place, name)).st_ctime)
    return newest


def _reason(error: shutil.Error) -> str:
    """``copytree`` sammelt je Datei ein Tripel (Quelle, Ziel, Grund).

    Als Text ist das eine Python-Liste ueber mehrere Zeilen, mit den Namen
    des Zwischenordners darin. Zu sagen ist: was, und bei welcher Datei.
    """
    failures = error.args[0]
    source, _target, why = failures[0]
    found = re.match(r"\[Errno \d+\] ([^:]+)", str(why))
    more = len(failures) - 1
    return (f"{found.group(1) if found else why}: {source}"
            + (f" (und {more} weitere)" if more else ""))


def _publish(copy: Path, dst: Path) -> None:
    """Gibt der fertigen Kopie ihren Namen - nur, wenn er noch frei ist.

    Nachsehen und dann umbenennen liesse eine Luecke, und ``rename`` ersetzt
    Dateien ohne Rueckfrage. ``mkdir`` und ``O_EXCL`` belegen den Namen
    dagegen in einem Schritt oder scheitern; der leere Platzhalter ist unser
    eigener und darf ersetzt werden.
    """
    folder = copy.is_dir() and not copy.is_symlink()
    if folder:
        dst.mkdir()
    else:
        os.close(os.open(dst, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    try:
        os.replace(copy, dst)
    except OSError:
        # Manche Netzlaufwerke ersetzen keinen Ordner, auch keinen leeren
        if folder:
            dst.rmdir()                 # scheitert, wenn etwas darin liegt
        else:
            dst.unlink()
        if not folder or os.path.lexists(dst):
            raise
        os.rename(copy, dst)


def writable_dir(path: Path) -> bool:
    """Darf dieser Prozess im Ordner anlegen, umbenennen und loeschen?

    Der Schalter ``:ro`` eines Einhaengepunkts sagt das nicht vollstaendig:
    Ein mit ``sudo`` angelegter Ordner gehoert root, und der Dienst im
    Container (Benutzer 1000) darf trotzdem nicht hinein.
    """
    return os.access(path, os.W_OK | os.X_OK)


def target_for(root: Path, output_dir: Path, name: Optional[str] = None) -> Path:
    """Wo das Release nach dem Verschieben liegt."""
    return Path(output_dir) / (name or Path(root).name)


def check_move(root: Path, output_dir: Path,
               name: Optional[str] = None) -> list[str]:
    """Was dem Verschieben im Weg steht - leer heisst: es kann laufen.

    ``name`` ist der Ordnername *nach* dem Umbenennen. Geprueft wird vorher,
    damit "Release erstellen" gar nicht erst anfaengt, wenn es am Ende nicht
    abschliessen koennte.
    """
    root, output_dir = Path(root), Path(output_dir)
    if not output_dir.is_dir():
        return [f"Ausgabeordner gibt es nicht: {output_dir}"]
    try:
        out = output_dir.resolve()
        here = root.resolve()
    except OSError as exc:
        return [f"Ausgabeordner nicht auflösbar: {exc}"]
    if out == here or here in out.parents:
        return [f"Ausgabeordner liegt im Release selbst: {output_dir}"]
    if out == here.parent:
        return []                       # liegt schon dort - nichts zu tun
    target = target_for(root, output_dir, name)
    if target.exists() or target.is_symlink():
        return [f"Im Ausgabeordner gibt es schon {target.name}"]
    # Die Rechte erst jetzt - aber vor jedem Schritt von "Release erstellen":
    # Frueher fiel ein fehlendes Schreibrecht erst beim Verschieben auf, mit
    # Tags und Umbenennung schon erledigt - ein halb fertiges Release.
    if not writable_dir(output_dir):
        return [f"Ausgabeordner ist nicht beschreibbar: {output_dir}"]
    if not writable_dir(here.parent):
        return [f"Das Release kann nicht aus {here.parent} heraus verschoben "
                "werden - dort fehlt das Schreibrecht"]
    return []


def move_release(release: Release, root: Path,
                 output_dir: Path) -> tuple[Path, Optional[object]]:
    """Schiebt das Release nach ``output_dir``.

    Rueckgabe: der neue Wurzelpfad und der Protokolleintrag (``None``, wenn
    das Release schon dort lag). Die Pfade im Modell werden nachgefuehrt, so
    dass nichts neu eingelesen werden muss.
    """
    root = Path(root)
    problems = check_move(root, output_dir)
    if problems:
        raise ValueError("; ".join(problems))
    target = target_for(root, output_dir)
    if target.resolve() == root.resolve():
        return root, None
    move_path(root, target)

    for track in release.tracks:
        if not track.path:
            continue
        path = Path(track.path)
        if path == root or root in path.parents:
            track.path = str(target / path.relative_to(root))

    from . import undo as undo_journal

    entry = undo_journal.record_move(root, target, release.dirname or root.name)
    return target, entry
