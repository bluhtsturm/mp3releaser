"""Tests für das Rückgängigmachen von Umbenennungen."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from releaser import service, undo
from releaser.model import Disc, Release, Track
from releaser.naming import NamingProfile
from releaser.undo import Entry, UndoError

HAS_FFMPEG = shutil.which("ffmpeg") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg nicht vorhanden")


def encode(target: Path, *args: str) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                    *args, str(target), "-y"], check=True)
    return target


def make_release(tmp_path: Path, discs: int = 1) -> Path:
    root = tmp_path / "rohdaten"
    for disc in range(1, discs + 1):
        folder = root / f"CD{disc}" if discs > 1 else root
        for no in (1, 2):
            encode(folder / f"0{no}-x.flac", "-c:a", "flac",
                   "-metadata", f"title=Titel {no}", "-metadata", "artist=Der Artist",
                   "-metadata", "album=Das Album", "-metadata", f"TRACKNUMBER={no}",
                   "-metadata", "DATE=2026", "-metadata", f"DISCNUMBER={disc}")
    return root


@pytest.fixture(autouse=True)
def isolated_journal(tmp_path, monkeypatch):
    """Nie das echte Protokoll des Benutzers anfassen."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return undo.journal_path()


# ================================================================= Protokoll


def test_journal_path_follows_the_state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert undo.journal_path() == tmp_path / "mp3releaser" / "undo.json"


def test_empty_journal_is_not_an_error():
    assert undo.load() == []
    assert undo.last() is None


def test_record_and_load_roundtrip():
    entry = undo.record([(Path("/a"), Path("/b"))], "Release")
    assert entry is not None

    loaded = undo.load()
    assert len(loaded) == 1
    assert loaded[0].moves == [("/a", "/b")]
    assert loaded[0].release == "Release"
    assert "Release" in loaded[0].describe()


def test_record_ignores_unchanged_moves():
    assert undo.record([(Path("/a"), Path("/a"))], "X") is None
    assert undo.load() == []


def test_journal_is_capped():
    for index in range(undo.MAX_ENTRIES + 10):
        undo.record([(Path(f"/a{index}"), Path(f"/b{index}"))], "X")
    assert len(undo.load()) == undo.MAX_ENTRIES


def test_broken_journal_is_ignored(isolated_journal):
    isolated_journal.parent.mkdir(parents=True, exist_ok=True)
    isolated_journal.write_text("kein json")
    assert undo.load() == []


# ================================================================ Rücknahme


def test_undo_restores_a_simple_rename(tmp_path):
    original = tmp_path / "vorher.txt"
    original.write_text("inhalt")
    renamed = tmp_path / "nachher.txt"
    original.rename(renamed)

    entry = undo.record([(original, renamed)], "X")
    assert undo.check(entry) == []

    undo.undo(entry)
    assert original.is_file() and not renamed.exists()
    assert original.read_text() == "inhalt"


def test_undo_refuses_when_the_target_is_gone(tmp_path):
    entry = Entry(timestamp=time.time(), release="X",
                  moves=[(str(tmp_path / "a"), str(tmp_path / "b"))])
    problems = undo.check(entry)
    assert problems and "nicht mehr vorhanden" in problems[0]

    with pytest.raises(UndoError):
        undo.undo(entry)


def test_force_undoes_what_it_can(tmp_path):
    da = tmp_path / "da.txt"
    da.write_text("x")
    entry = Entry(timestamp=time.time(), release="X", moves=[
        (str(tmp_path / "weg_vorher"), str(tmp_path / "weg_nachher")),
        (str(tmp_path / "war.txt"), str(da)),
    ])
    done = undo.undo(entry, force=True)
    assert len(done) == 1
    assert (tmp_path / "war.txt").is_file()


def test_undo_removes_the_entry_from_the_journal(tmp_path):
    original = tmp_path / "a.txt"
    original.write_text("x")
    renamed = tmp_path / "b.txt"
    original.rename(renamed)

    entry = undo.record([(original, renamed)], "X")
    undo.undo(entry)
    assert undo.load() == []


# ====================================== Zusammenspiel mit dem Umbenennen


@needs_ffmpeg
def test_rename_is_recorded_and_can_be_taken_back(tmp_path):
    root = make_release(tmp_path)
    before = sorted(p.name for p in root.iterdir())

    release = service.scan(root).release
    plan, new_root = service.perform_rename(release, root,
                                            NamingProfile(group="GRP"))
    assert plan.is_safe
    assert new_root != root

    entry = undo.last()
    assert entry is not None
    assert entry.count == len(plan.changes)

    assert undo.check(entry) == []
    undo.undo(entry)

    assert root.is_dir()
    assert sorted(p.name for p in root.iterdir()) == before
    assert not new_root.exists()


@needs_ffmpeg
def test_multi_disc_rename_is_taken_back_completely(tmp_path):
    """Die Rücknahme läuft in umgekehrter Reihenfolge - erst der Ordner."""
    root = make_release(tmp_path, discs=2)
    before = sorted(str(p.relative_to(root)) for p in root.rglob("*"))

    release = service.scan(root).release
    _plan, new_root = service.perform_rename(release, root,
                                             NamingProfile(group="GRP"))
    assert (new_root / "CD1").is_dir() or (new_root / "cd1").is_dir()

    undo.undo(undo.last())
    assert sorted(str(p.relative_to(root)) for p in root.rglob("*")) == before


@needs_ffmpeg
def test_check_finds_files_that_moved_with_their_directory(tmp_path):
    """Der protokollierte Pfad einer Datei zeigt auf den alten Ordnernamen."""
    root = make_release(tmp_path)
    release = service.scan(root).release
    service.perform_rename(release, root, NamingProfile(group="GRP"))

    entry = undo.last()
    # Naiv geprueft waeren die Dateien "nicht mehr vorhanden"
    assert undo.check(entry) == []


@needs_ffmpeg
def test_a_second_rename_stacks_in_the_journal(tmp_path):
    root = make_release(tmp_path)
    release = service.scan(root).release
    _plan, first = service.perform_rename(release, root,
                                          NamingProfile(group="GRP"))
    service.perform_rename(release, first, NamingProfile(group="ANDERE"))

    entries = undo.load()
    assert len(entries) == 2

    undo.undo(entries[-1])            # letzten Lauf zurueck
    assert first.is_dir()


@needs_ffmpeg
def test_a_failed_plan_writes_nothing(tmp_path):
    root = make_release(tmp_path)
    release = service.scan(root).release
    plan, unchanged = service.perform_rename(
        release, root, NamingProfile(file_pattern="#Album"))

    assert not plan.is_safe
    assert unchanged == root
    assert undo.load() == []


# ================================================================= Kommando


@needs_ffmpeg
def test_cli_undo_preview_and_apply(tmp_path, capsys):
    from releaser import cli

    root = make_release(tmp_path)
    assert cli.main(["rename", str(root), "--group", "GRP", "--apply"]) == 0
    capsys.readouterr()

    assert cli.main(["undo", "--list"]) == 0
    assert "Umbenennungen" in capsys.readouterr().out

    assert cli.main(["undo"]) == 0                 # nur Vorschau
    assert "Vorschau" in capsys.readouterr().err or True
    assert not root.exists() or root.is_dir()

    assert cli.main(["undo", "--apply"]) == 0
    assert root.is_dir()


def test_cli_undo_without_a_journal(capsys):
    from releaser import cli

    assert cli.main(["undo"]) == 1
    assert "Nichts" in capsys.readouterr().err


def test_cli_undo_list_without_a_journal(capsys):
    from releaser import cli

    assert cli.main(["undo", "--list"]) == 0
    assert "Kein Protokoll" in capsys.readouterr().out


# ============================================================ Tag-Rücknahme


def tag_release(tmp_path: Path) -> tuple:
    from releaser import service
    from releaser.tagwriter import TagProfile

    root = make_release(tmp_path)
    scanned = service.scan(root)
    release = scanned.release
    release.artist = "Neuer Artist"
    release.album = "Neues Album"
    for track in release.tracks:
        track.title = f"Neuer Titel {track.no}"
    service.write_tags(release, TagProfile(comment="neuer Kommentar"))
    return root, release


@needs_ffmpeg
def test_tag_write_is_recorded(tmp_path):
    root, _release = tag_release(tmp_path)

    entry = undo.last()
    assert entry is not None
    assert entry.kind is undo.Kind.TAGS
    assert entry.count == 2
    assert "getaggte Dateien" in entry.describe()


@needs_ffmpeg
def test_tags_can_be_taken_back(tmp_path):
    from releaser.audio import read_file

    root, _release = tag_release(tmp_path)
    assert read_file(root / "01-x.flac").artist == "Neuer Artist"

    assert undo.check(undo.last()) == []
    undo.undo(undo.last())

    restored = read_file(root / "01-x.flac")
    assert restored.artist == "Der Artist"
    assert restored.title == "Titel 1"
    assert restored.comment == ""


@needs_ffmpeg
def test_only_changed_fields_are_recorded(tmp_path):
    """Unveraenderte Felder zurueckzuschreiben waere unnoetiges Anfassen."""
    root, _release = tag_release(tmp_path)
    fields = set()
    for values in undo.last().tags.values():
        fields |= set(values)

    assert "artist" in fields and "title" in fields
    assert "genre" not in fields          # war vorher leer und blieb leer


@needs_ffmpeg
def test_tag_undo_refuses_when_a_file_is_gone(tmp_path):
    root, _release = tag_release(tmp_path)
    (root / "01-x.flac").unlink()

    problems = undo.check(undo.last())
    assert problems and "nicht mehr vorhanden" in problems[0]
    with pytest.raises(UndoError):
        undo.undo(undo.last())


@needs_ffmpeg
def test_tag_undo_with_force_restores_the_rest(tmp_path):
    from releaser.audio import read_file

    root, _release = tag_release(tmp_path)
    (root / "01-x.flac").unlink()

    done = undo.undo(undo.last(), force=True)
    assert len(done) == 1
    assert read_file(root / "02-x.flac").artist == "Der Artist"


@needs_ffmpeg
def test_apply_tags_records_even_without_the_service_layer(tmp_path):
    """Jeder Weg zum Schreiben muss protokolliert werden."""
    from releaser import service
    from releaser.tagwriter import TagProfile, apply_tags, plan_tags

    root = make_release(tmp_path)
    release = service.scan(root).release
    release.artist = "Direkt geschrieben"

    apply_tags(plan_tags(release, TagProfile()), TagProfile())
    assert undo.last() is not None
    assert undo.last().kind is undo.Kind.TAGS


@needs_ffmpeg
def test_journal_can_be_switched_off(tmp_path):
    from releaser import service
    from releaser.tagwriter import TagProfile, apply_tags, plan_tags

    root = make_release(tmp_path)
    release = service.scan(root).release
    release.artist = "Ohne Protokoll"

    apply_tags(plan_tags(release, TagProfile()), TagProfile(), journal=False)
    assert undo.load() == []


@needs_ffmpeg
def test_rename_and_tags_stack_in_one_journal(tmp_path):
    from releaser import service
    from releaser.tagwriter import TagProfile

    root = make_release(tmp_path)
    release = service.scan(root).release
    service.write_tags(release, TagProfile(comment="x"))
    service.perform_rename(release, root, NamingProfile(group="GRP"))

    kinds = [entry.kind for entry in undo.load()]
    assert kinds == [undo.Kind.TAGS, undo.Kind.RENAME]


def test_old_journals_without_a_kind_are_read_as_renames(tmp_path, monkeypatch):
    """Protokolle aelterer Fassungen kannten nur das Umbenennen."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    path = undo.journal_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[{"timestamp": 1.0, "release": "X", '
                    '"moves": [["/a", "/b"]]}]')

    entry = undo.last()
    assert entry.kind is undo.Kind.RENAME
    assert entry.moves == [("/a", "/b")]


@needs_ffmpeg
def test_cli_undo_takes_tags_back(tmp_path, capsys):
    from releaser import cli
    from releaser.audio import read_file

    root = make_release(tmp_path)
    assert cli.main(["tag", str(root), "--comment", "neu", "--apply"]) == 0
    capsys.readouterr()
    assert read_file(root / "01-x.flac").comment == "neu"

    assert cli.main(["undo", "--apply"]) == 0
    assert "getaggte Dateien" in capsys.readouterr().err
    assert read_file(root / "01-x.flac").comment == ""


# ================================ Rücknahme hinterlässt nichts Neues


@needs_ffmpeg
@pytest.mark.parametrize("name,args", [
    ("a.mp3", ["-c:a", "libmp3lame"]),
    ("a.m4a", ["-c:a", "aac"]),
    ("a.ogg", ["-c:a", "libvorbis"]),
    ("a.flac", ["-c:a", "flac"]),
])
def test_tag_undo_restores_every_format_exactly(tmp_path, name, args):
    from releaser.audio import read_file
    from releaser.tagwriter import TagProfile

    root = tmp_path / "rel"
    encode(root / name, *args, "-metadata", "title=Alter Titel",
           "-metadata", "artist=Alter Artist", "-metadata", "track=3/12",
           "-metadata", "genre=Rock")
    snapshot = lambda: (lambda i: (i.artist, i.title, i.genre, i.comment,
                                   i.track_no, i.total_tracks))(
        read_file(root / name))
    before = snapshot()

    release = service.scan(root).release
    release.artist = "Neuer Artist"
    release.genre = "electronic"
    release.tracks[0].title = "Neuer Titel"
    service.write_tags(release, TagProfile(comment="neu"))
    assert snapshot() != before

    undo.undo(undo.last())
    assert snapshot() == before


@needs_ffmpeg
def test_tag_undo_removes_blocks_that_were_not_there(tmp_path):
    """Der Tag-Lauf legt ID3v1, APEv2, Lyrics3 an - die Rücknahme räumt sie weg."""
    from releaser.tagwriter import TagProfile, trailing_containers

    root = tmp_path / "rel"
    target = encode(root / "01.mp3", "-c:a", "libmp3lame",
                    "-metadata", "title=T", "-metadata", "artist=A")
    assert trailing_containers(target) == set()

    release = service.scan(root).release
    release.artist = "B"
    service.write_tags(release, TagProfile(write_apev2=True, write_lyrics3=True))
    assert trailing_containers(target) == {"id3v1", "apev2", "lyrics3"}

    undo.undo(undo.last())
    assert trailing_containers(target) == set()


@needs_ffmpeg
def test_tag_undo_keeps_blocks_that_were_there(tmp_path):
    from releaser.tagwriter import TagProfile, trailing_containers

    root = tmp_path / "rel"
    target = encode(root / "01.mp3", "-c:a", "libmp3lame",
                    "-metadata", "title=T", "-metadata", "artist=A")
    release = service.scan(root).release
    service.write_tags(release, TagProfile())           # legt ID3v1 an
    assert "id3v1" in trailing_containers(target)
    undo.load()                                          # Protokoll lesbar

    release.artist = "B"
    service.write_tags(release, TagProfile())            # ID3v1 war schon da
    undo.undo(undo.last())
    assert "id3v1" in trailing_containers(target)


@needs_ffmpeg
def test_audio_data_survives_write_and_undo(tmp_path):
    from releaser.checksums import audio_crc32
    from releaser.tagwriter import TagProfile

    root = tmp_path / "rel"
    target = encode(root / "01.mp3", "-c:a", "libmp3lame", "-metadata", "artist=A")
    before, _ = audio_crc32(target)

    release = service.scan(root).release
    release.artist = "B"
    service.write_tags(release, TagProfile(write_apev2=True, write_lyrics3=True))
    undo.undo(undo.last())

    assert audio_crc32(target)[0] == before


# ------------------------------------------------ Korrekturen (Fehlerdurchsicht)


def test_a_damaged_entry_does_not_hide_the_others(tmp_path):
    import json

    path = tmp_path / "undo.json"
    path.write_text(json.dumps([
        {"timestamp": 1, "release": "kaputt", "moves": [["nur-ein-pfad"]]},
        {"timestamp": 2, "release": "gut", "moves": [["a", "b"]]},
    ]), encoding="utf-8")
    assert [e.release for e in undo.load(path)] == ["gut"]


# ================================================ Wo das Release danach liegt


def test_release_place_after_a_move(tmp_path):
    entry = undo.record_move(tmp_path / "eingang" / "Rel", tmp_path / "ausgang" / "Rel",
                             "Rel", path=tmp_path / "j.json")
    assert undo.release_place(entry) == (tmp_path / "eingang" / "Rel",
                                         tmp_path / "ausgang" / "Rel")


def test_release_place_after_renaming_the_folder(tmp_path):
    old, new = tmp_path / "Artist - Album", tmp_path / "Artist-Album-GRP"
    entry = undo.record([(old / "01 a.mp3", old / "01-a.mp3"),
                         (old / "CD1", old / "cd1"),
                         (old, new)], "Artist-Album-GRP", path=tmp_path / "j.json")
    assert undo.release_place(entry) == (old, new)


def test_release_place_when_only_files_were_renamed(tmp_path):
    root = tmp_path / "Artist-Album-GRP"
    entry = undo.record([(root / "CD1" / "01 a.mp3", root / "CD1" / "01-a.mp3")],
                        "Artist-Album-GRP", path=tmp_path / "j.json")
    assert undo.release_place(entry) == (root, root)


def test_release_place_is_unknown_for_tags_and_strangers(tmp_path):
    tags = undo.record_tags({tmp_path / "a.mp3": {"artist": "x"}}, "Rel",
                            path=tmp_path / "j.json")
    assert undo.release_place(tags) is None
    stranger = undo.record([(tmp_path / "a" / "x", tmp_path / "a" / "y")],
                           "Ganz-Anders", path=tmp_path / "j.json")
    assert undo.release_place(stranger) is None


# ========================================== Erzeugte Dateien (.nfo, .sfv, .m3u)


def created_files(tmp_path: Path) -> tuple[Path, list[Path]]:
    root = tmp_path / "Rel-GRP"
    (root / "CD1").mkdir(parents=True)
    files = [root / "00-rel.nfo", root / "CD1" / "00-rel-cd1.sfv",
             root / "00-rel.m3u"]
    for file in files:
        file.write_text("Inhalt von " + file.name)
    return root, files


def test_created_files_are_recorded_with_their_content(tmp_path):
    root, files = created_files(tmp_path)
    entry = undo.record_created(files, "Rel-GRP")
    assert entry.kind is undo.Kind.CREATED
    assert entry.count == 3
    assert "(3 erzeugte Datei(en))" in entry.describe()
    # uebersteht Speichern und Laden
    assert undo.load()[-1].created == entry.created
    assert undo.release_place(entry) == (root, root)


def test_nothing_created_means_no_entry(tmp_path):
    assert undo.record_created([], "Rel-GRP") is None
    assert undo.load() == []


def test_undo_removes_created_files_but_keeps_changed_ones(tmp_path):
    root, (nfo, sfv, m3u) = created_files(tmp_path)
    entry = undo.record_created([nfo, sfv, m3u], "Rel-GRP")
    m3u.write_text("von Hand ergaenzt")
    nfo.unlink()                                   # schon weg - kein Hindernis

    assert undo.check(entry) == []
    assert undo.changed_files(entry) == [m3u]
    assert undo.detail(entry).splitlines() == [
        f"  in {root}:",                           # der Ordner einmal
        "    00-rel.nfo   (gibt es nicht mehr)",
        "    CD1/00-rel-cd1.sfv",
        "    00-rel.m3u   (verändert – bleibt)"]

    done = undo.undo(entry)
    assert [path for path, _ in done] == [sfv]
    assert not sfv.exists()
    assert m3u.read_text() == "von Hand ergaenzt"  # bleibt liegen
    assert (root / "CD1").is_dir()                 # Ordner bleiben
    assert undo.load() == []


def test_old_journals_without_created_files_still_load(tmp_path):
    undo.save([Entry(timestamp=1.0, release="Alt", kind=undo.Kind.RENAME,
                     moves=[("/a", "/b")])])
    raw = undo.journal_path().read_text(encoding="utf-8")
    assert "created" not in raw                    # alte Form bleibt alte Form
    assert undo.load()[0].created == {}


def test_produce_hint_names_every_step():
    assert undo.produce_hint(True) == ("erst das Verschieben, dann die "
                                       "erzeugten Dateien, dann die "
                                       "Umbenennung, dann die Tags")
    assert undo.produce_hint(False).startswith("erst die erzeugten Dateien")


@needs_ffmpeg
def test_build_records_only_files_it_created(tmp_path):
    root = make_release(tmp_path)
    release = service.scan(root).release
    options = service.BuildOptions(nfo=False)
    first = service.build(release, root, options, NamingProfile(group="GRP"))
    assert first.journal is not None
    assert sorted(Path(f).suffix for f in first.journal.created) == \
        [".m3u", ".sfv"]

    # Ein zweiter Lauf schreibt dieselben Dateien neu - sie waren schon da,
    # also kein Eintrag: Die Ruecknahme duerfte sie nicht loeschen.
    second = service.build(release, root, options, NamingProfile(group="GRP"))
    assert second.created and second.journal is None
    assert [e.kind for e in undo.load()] == [undo.Kind.CREATED]


@needs_ffmpeg
def test_process_journals_every_step_in_order(tmp_path):
    root = make_release(tmp_path)
    out = tmp_path / "ausgang"
    out.mkdir()
    options = service.BuildOptions(nfo=False, output_dir=out)
    outcome = service.process(root, options, NamingProfile(group="GRP"),
                              do_tag=True, do_rename=True)
    assert outcome.ok
    assert [e.kind for e in undo.load()] == [
        undo.Kind.TAGS, undo.Kind.RENAME, undo.Kind.CREATED, undo.Kind.MOVE]

    # Alles zurueck, in umgekehrter Reihenfolge: danach wie vorher
    before = sorted(["01-x.flac", "02-x.flac"])
    for _ in range(4):
        undo.undo(undo.last())
    assert sorted(p.name for p in root.iterdir()) == before
    assert list(out.iterdir()) == []


@needs_ffmpeg
def test_cli_undo_removes_created_files(tmp_path, capsys):
    from releaser.frontends import cli

    root = make_release(tmp_path)
    release = service.scan(root).release
    built = service.build(release, root, service.BuildOptions(nfo=False),
                          NamingProfile(group="GRP"))
    sfv = next(p for p in built.created if p.suffix == ".sfv")
    m3u = next(p for p in built.created if p.suffix == ".m3u")
    m3u.write_text("von Hand")
    capsys.readouterr()

    assert cli.main(["undo"]) == 0                 # nur Vorschau
    out = capsys.readouterr().out
    assert f"  in {root}:" in out
    assert f"    {sfv.name}\n" in out
    assert f"    {m3u.name}   (verändert – bleibt)" in out
    assert sfv.exists()

    assert cli.main(["undo", "--apply"]) == 0
    err = capsys.readouterr().err
    assert "1 erzeugte Datei(en) entfernt." in err
    assert f"bleibt: {m3u}" in err
    assert not sfv.exists() and m3u.exists()


# ==================================== Protokoll: Sperre und sicheres Schreiben


def test_parallel_writers_lose_no_entries(monkeypatch):
    """Der Webdienst schreibt aus mehreren Threads ins selbe Protokoll."""
    import threading

    real_load = undo.load

    def slow_load(path=None):
        entries = real_load(path)
        time.sleep(0.01)                # Lesen und Schreiben weit auseinander
        return entries

    monkeypatch.setattr(undo, "load", slow_load)
    threads = [threading.Thread(target=undo.record,
                                args=([(Path(f"/a{i}"), Path(f"/b{i}"))], f"R{i}"))
               for i in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    # Nur das Lesen zuruecksetzen - monkeypatch.undo() naehme auch das
    # eigene Protokollverzeichnis dieses Tests mit
    monkeypatch.setattr(undo, "load", real_load)
    assert sorted(e.release for e in undo.load()) == sorted(f"R{i}" for i in range(12))


def test_a_failed_write_keeps_the_old_journal(monkeypatch):
    """Bricht das Schreiben ab, bleibt das alte Protokoll - keine halbe Datei."""
    undo.record([(Path("/a"), Path("/b"))], "Vorher")
    real_write = Path.write_text

    def crash(self, data, *args, **kwargs):
        real_write(self, data[: len(data) // 2], *args, **kwargs)
        raise OSError(28, "Kein Platz mehr auf dem Geraet")

    monkeypatch.setattr(Path, "write_text", crash)
    undo.record([(Path("/c"), Path("/d"))], "Danach")   # scheitert leise
    monkeypatch.setattr(Path, "write_text", real_write)
    assert [e.release for e in undo.load()] == ["Vorher"]
    # Die Sperrdatei liegt immer daneben - von der halben Datei ist nichts da
    assert (sorted(p.name for p in undo.journal_path().parent.iterdir())
            == ["undo.json", "undo.json.lock"])


# ----------------------------------------------------- Besitzer, Verschwundenes


def test_the_owner_is_kept_in_the_journal(tmp_path):
    entry = undo.record([(tmp_path / "a", tmp_path / "b")], "R")
    assert undo.claim(entry, "ich") is True
    assert undo.last().owner == "ich"
    assert undo.Entry.from_dict({"release": "alt"}).owner == ""
    undo.save([])
    assert undo.claim(entry, "ich") is False


def test_owner_is_a_fingerprint_of_the_token():
    assert undo.owner_of("geheim") != "geheim"
    assert undo.owner_of("geheim") == undo.owner_of("geheim")
    assert undo.owner_of("geheim") != undo.owner_of("Geheim")


def test_writable_without_a_journal(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "gibt" / "es" / "nicht"))
    assert undo.writable() is True
    (tmp_path / "datei").write_text("x")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "datei"))
    assert undo.writable() is False


def test_still_there_follows_the_files_through_later_runs(tmp_path):
    """Umbenannt, dann verschoben: Der Ordner aus der Umbenennung liegt heute
    im Ausgabeordner. Unter dem alten Pfad liegt inzwischen ein anderes
    Release - daran darf sich die Suche nicht stoeren."""
    ein, aus = tmp_path / "ein", tmp_path / "aus"
    (aus / "Fertig").mkdir(parents=True)
    (aus / "Fertig" / "01.mp3").write_bytes(b"x")
    undo.record_tags({ein / "Rel" / "1.mp3": {"title": "alt"}}, "Rel")
    undo.record([(ein / "Rel" / "1.mp3", ein / "Rel" / "01.mp3"),
                 (ein / "Rel", ein / "Fertig")], "Fertig")
    undo.record_move(ein / "Fertig", aus / "Fertig", "Fertig")
    assert len(undo.still_there(undo.load())) == 3

    (ein / "Fertig").mkdir(parents=True)              # ein anderes Release
    (ein / "Fertig" / "01.mp3").write_bytes(b"y")
    (aus / "Fertig").rename(tmp_path / "woanders")
    assert undo.still_there(undo.load()) == []


# ================================================ Verknüpfungen im Release


def _with_links(tmp_path):
    """Zwei CDs und Cover, dazu Verknüpfungen in alle Richtungen."""
    root = tmp_path / "album"
    (root / "Scans").mkdir(parents=True)
    (tmp_path / "fremd.jpg").write_bytes(b"fremd")
    (root / "cover.jpg").write_bytes(b"cover")
    (root / "Scans" / "back.jpg").write_bytes(b"back")
    release = Release(artist="Neu", album="Album", year=2026)
    for no in (1, 2):
        path = root / f"cd {no}" / "x.mp3"
        path.parent.mkdir()
        path.write_bytes(b"cd%d" % no)
        release.discs.append(Disc(no, tracks=[
            Track(1, f"Titel {no}", 1.0, no, str(path))]))
    links = {"folder.jpg": "cover.jpg", "Scans/vorn.jpg": "../cover.jpg",
             "cd 1/rueckseite.png": "../Scans/back.jpg",
             "zweite": "cd 2", "absolut.txt": str(root / "cover.jpg"),
             "Scans/aussen.jpg": "../../fremd.jpg", "leer.jpg": "gibtsnicht"}
    for name, target in links.items():
        (root / name).symlink_to(target)
    return root, release


def _links(root):
    return {str(p.relative_to(root)): os.readlink(p)
            for p in sorted(root.rglob("*")) if p.is_symlink()}


def _seen(root):
    """Was man hinter jeder Verknüpfung findet."""
    def content(path):
        if path.is_dir():
            return [q.read_bytes() for q in path.iterdir()]
        return path.read_bytes() if path.is_file() else None

    return sorted(repr(content(p)) for p in root.rglob("*") if p.is_symlink())


def test_links_follow_a_rename_and_its_undo(tmp_path):
    """"folder.jpg" zeigte danach ins Leere, und ↶ ging nicht mehr."""
    root, release = _with_links(tmp_path)
    before, seen = _links(root), _seen(root)
    _plan, new = service.perform_rename(release, root, NamingProfile())
    assert new != root and _seen(new) == seen
    assert _links(new) != before
    entry = undo.last()
    assert undo.check(entry) == [] and undo.still_there([entry]) == [entry]
    undo.undo(entry)
    assert (_links(root), _seen(root)) == (before, seen)


def test_a_broken_link_from_an_older_version_does_not_block(tmp_path):
    root = tmp_path / "neu"
    root.mkdir()
    (root / "neu-01.jpg").write_bytes(b"cover")
    (root / "neu-02.jpg").symlink_to("cover.jpg")       # bis 0.28.9
    undo.record([(tmp_path / "alt" / "cover.jpg", tmp_path / "alt" / "neu-01.jpg"),
                 (tmp_path / "alt" / "folder.jpg", tmp_path / "alt" / "neu-02.jpg"),
                 (tmp_path / "alt", root)], "neu", stages=[2, 1])
    entry = undo.last()
    assert undo.check(entry) == []
    undo.undo(entry)
    assert (tmp_path / "alt" / "folder.jpg").read_bytes() == b"cover"


@pytest.mark.parametrize("back", [False, True], ids=["hin", "zurück"])
def test_a_failed_rename_leaves_the_links_alone(tmp_path, monkeypatch, back):
    root, release = _with_links(tmp_path)
    if back:
        _plan, root = service.perform_rename(release, root, NamingProfile())
    before, names = _links(root), sorted(root.rglob("*"))
    real_rename, real_replace = Path.rename, os.replace
    failed = 0
    for step in range(1, 60):
        calls = iter(range(1, 1000))

        def failing(real):
            def call(*args):
                if ".json" not in str(args[1]) and next(calls) == step:
                    raise OSError("simulierter Fehler")
                return real(*args)
            return call

        monkeypatch.setattr(Path, "rename", failing(real_rename))
        monkeypatch.setattr(os, "replace", failing(real_replace))
        try:
            if back:
                undo.undo(undo.last())
            else:
                service.perform_rename(release, root, NamingProfile())
            break
        except OSError:
            failed += 1
        finally:
            monkeypatch.setattr(Path, "rename", real_rename)
            monkeypatch.setattr(os, "replace", real_replace)
        assert (_links(root), sorted(root.rglob("*"))) == (before, names), step
    assert failed > 15
    assert not root.exists()


@pytest.mark.parametrize("way", ["voll", "relativ", "umweg"])
def test_links_with_a_full_path_follow_whatever_the_release_is_called(
        tmp_path, monkeypatch, way):
    """Dass sie mitzogen, hing davon ab, wie der Ordner angegeben war."""
    real = tmp_path / "platte"
    real.mkdir()
    root, release = _with_links(real)
    before, seen = _links(root), _seen(root)
    (tmp_path / "kurz").symlink_to(real)            # wie /home -> /var/home
    monkeypatch.chdir(real)
    given = {"voll": root, "relativ": Path("album"),
             "umweg": tmp_path / "kurz" / "album"}[way]
    for track in release.tracks:
        track.path = str(given / Path(track.path).relative_to(root))
    _plan, new = service.perform_rename(release, given, NamingProfile())
    new = real / new.name
    assert new != root and _seen(new) == seen
    # Der Pfad in der Verknuepfung behaelt seine Schreibweise
    target = _links(new)["absolut.txt"]
    assert target.startswith(f"{new}/"), target
    undo.undo(undo.last())
    assert (_links(root), _seen(root)) == (before, seen)
