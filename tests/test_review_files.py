"""Umbenennen, Verschieben, Begleitdateien und ihre Rücknahme (M01–M08).

Die ``M``-Nummern stammen aus der externen Durchsicht von 0.28.7; ihre
Prüffälle stehen hier unverändert, danach je Fund die weiteren Fälle.
"""

import errno
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from releaser import Disc, Release, Track, naming, output, service, undo
from releaser.frontends.cli import main


def _tausch(tmp_path, ziel):
    root = tmp_path / "album"
    root.mkdir()
    a, b = root / "a.mp3", root / "b.mp3"
    a.write_bytes(b"eins")
    b.write_bytes(b"zwei")
    release = Release(dirname=root.name, discs=[Disc(tracks=[
        Track(1, "b", path=str(a)), Track(2, "a", path=str(b))])])
    profil = naming.NamingProfile(dir_pattern=ziel, file_pattern="#Trk")
    return root, a, b, release, profil


def _daten(*paths):
    return [p.read_bytes() if p.exists() else None for p in paths]


def _flac(p):
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg nicht installiert")
    p.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=1", "-metadata", "artist=Test",
                    "-metadata", "album=Album", str(p)], check=True)


def test_m01_abbruch_nach_namenstausch_erhaelt_beide_dateien(tmp_path, monkeypatch):
    root, a, b, release, profil = _tausch(tmp_path, "neu")
    plan = naming.plan_rename(release, root, profil)
    assert plan.is_safe
    rename = Path.rename

    def stoerung(p, dst):
        if Path(dst) == tmp_path / "neu":
            raise OSError("simulierter Fehler beim letzten Ordnerschritt")
        return rename(p, dst)

    monkeypatch.setattr(Path, "rename", stoerung)
    with pytest.raises(OSError):
        naming.apply_plan(plan, release)
    assert _daten(a, b) == [b"eins", b"zwei"]
    assert not list(tmp_path.rglob(".mp3releaser-*"))


def test_m02_namenstausch_ist_rueckgaengig(tmp_path):
    root, a, b, release, profil = _tausch(tmp_path, "album")
    plan, _ = service.perform_rename(release, root, profil)
    assert plan.is_safe and _daten(a, b) == [b"zwei", b"eins"]
    undo.undo(undo.last())
    assert _daten(a, b) == [b"eins", b"zwei"]


def test_m03_undo_bei_belegtem_ursprung_ist_atomisch(tmp_path):
    a, b, c, d = (tmp_path / n for n in ("alt1", "neu1", "alt2", "neu2"))
    b.write_bytes(b"eins")
    d.write_bytes(b"zwei")
    eintrag = undo.record([(a, b), (c, d)], "album")
    a.write_bytes(b"neu hinzugekommen")
    vorher = _daten(a, b, c, d)
    with pytest.raises((undo.UndoError, OSError)):
        undo.undo(eintrag)
    assert _daten(a, b, c, d) == vorher
    assert undo.last() and undo.check(eintrag)


def test_m04_cli_undo_nach_wechsel_des_arbeitsordners(tmp_path, monkeypatch):
    a, b = tmp_path / "eins", tmp_path / "zwei"
    _flac(a / "album" / "alt.flac")
    monkeypatch.chdir(a)
    assert main(["rename", "album", "--dir-pattern", "album",
                 "--file-pattern", "neu", "--case-dir", "lower", "--apply"]) == 0
    assert (a / "album" / "neu.flac").is_file()
    fremd = b / "album" / "neu.flac"
    fremd.parent.mkdir(parents=True)
    fremd.write_bytes(b"anderes Album")
    monkeypatch.chdir(b)
    rc = main(["undo", "--apply"])
    assert fremd.exists() and fremd.read_bytes() == b"anderes Album"
    assert not (a / "album" / "neu.flac").exists()
    assert rc == 0 and (a / "album" / "alt.flac").is_file()


def test_m05_kopierfehler_loescht_keinen_fremden_zielordner(tmp_path, monkeypatch):
    src, dst = tmp_path / "quelle", tmp_path / "ziel"
    src.mkdir()
    (src / "original").write_bytes(b"eigene Daten")
    rename = Path.rename

    def laufwerksgrenze(p, ziel):
        if p == src and Path(ziel) == dst:
            # Zwischen der Prüfung und dem Kopierversuch belegt ein zweiter
            # Export den Zielordner. Es werden nur Testdaten angelegt.
            dst.mkdir()
            (dst / "bestehend").write_bytes(b"zweiter Export")
            raise OSError(errno.EXDEV, "simulierte Laufwerksgrenze")
        return rename(p, ziel)

    monkeypatch.setattr(Path, "rename", laufwerksgrenze)
    with pytest.raises(OSError):
        output.move_path(src, dst)
    assert _daten(src / "original", dst / "bestehend") == [b"eigene Daten", b"zweiter Export"]


def test_m06_undo_loeschfehler_bleibt_wiederholbar(tmp_path, monkeypatch):
    p = tmp_path / "album.nfo"
    p.write_bytes(b"test")
    eintrag = undo.record_created([p], "album")
    unlink = Path.unlink

    def gesperrt(datei, *args, **kwargs):
        if datei == p:
            raise PermissionError("Testdatei gesperrt")
        return unlink(datei, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(Path, "unlink", gesperrt)
        try:
            undo.undo(eintrag)
        except (undo.UndoError, OSError):
            pass
    assert p.exists() and undo.last() is not None
    undo.undo(undo.last())
    assert not p.exists()


def test_m07_fehlende_vorlage_stoppt_vor_clean_und_umbenennen(tmp_path):
    root = tmp_path / "album"
    _flac(root / "alt.flac")
    nfo = root / "manuell.nfo"
    nfo.write_bytes(b"handgeschrieben")
    rc = main(["build", str(root), str(tmp_path / "fehlt.skl"),
               "--clean", "--rename", "--dir-pattern", "neu"])
    assert rc != 0
    assert [str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*.nfo")] == ["album/manuell.nfo"]
    assert nfo.read_bytes() == b"handgeschrieben" and (root / "alt.flac").exists()


def test_m08_teilweise_erzeugte_dateien_bei_fehler(tmp_path, monkeypatch):
    root = tmp_path / "album"
    _flac(root / "a.flac")
    release = service.scan(root).release

    def fehler(*args, **kwargs):
        raise OSError("simulierter Schreibfehler der Playlist")

    monkeypatch.setattr(service, "write_release_m3us", fehler)
    with pytest.raises(OSError):
        service.build(release, root, service.BuildOptions(nfo=False))
    rest = list(root.glob("*.sfv"))
    if rest:
        eintrag = undo.last()
        assert eintrag is not None, rest
        undo.undo(eintrag)
    assert not list(root.glob("*.sfv"))


# ============================================== M01–M03: tauschen und zurück


def _kreis(tmp_path, namen):
    """Dateien, die ihre Namen reihum weitergeben - samt zwei CD-Ordnern."""
    root = tmp_path / "album"
    ops = []
    for cd in ("cd1", "cd2"):
        ordner = root / cd
        ordner.mkdir(parents=True)
        for alt, neu in zip(namen, namen[1:] + namen[:1]):
            (ordner / alt).write_text(f"{cd}/{alt}")
            ops.append(naming.RenameOp(ordner / alt, ordner / neu, "file"))
    ops += [naming.RenameOp(root / "cd1", root / "cd2", "disc"),
            naming.RenameOp(root / "cd2", root / "cd1", "disc"),
            naming.RenameOp(root, tmp_path / "neu", "root")]
    return naming.RenamePlan(ops=ops)


def _inhalt(basis):
    return {str(p.relative_to(basis)): p.read_text()
            for p in sorted(basis.rglob("*")) if p.is_file()}


def _protokolliere(ausgefuehrt, mit_stufen=True):
    stufen = [sum(op.kind == art for op in ausgefuehrt)
              for art in ("file", "disc", "root")]
    return undo.record(((op.src, op.dst) for op in ausgefuehrt), "X",
                       stages=stufen if mit_stufen else ())


@pytest.mark.parametrize("mit_stufen", [True, False],
                         ids=["neu", "Protokoll vor 0.28.8"])
def test_dreierkreis_ueber_zwei_cds_kommt_zurueck(tmp_path, mit_stufen):
    plan = _kreis(tmp_path, ["a", "b", "c"])
    vorher = _inhalt(tmp_path)
    _protokolliere(naming.apply_plan(plan), mit_stufen)
    assert _inhalt(tmp_path) != vorher

    entry = undo.load()[0]                          # so, wie es im JSON steht
    assert undo.still_there([entry]) == [entry]
    assert undo.check(entry) == []
    undo.undo(entry)
    assert _inhalt(tmp_path) == vorher
    assert undo.load() == []


@pytest.mark.parametrize("rueckwaerts", [False, True], ids=["hin", "zurück"])
def test_abbruch_an_jeder_stelle_aendert_nichts(tmp_path, monkeypatch, rueckwaerts):
    """Egal, der wievielte Schritt scheitert: Danach liegt alles, wo es lag."""
    plan = _kreis(tmp_path, ["a", "b", "c"])
    entry = None
    if rueckwaerts:
        entry = _protokolliere(naming.apply_plan(plan))
    vorher = _inhalt(tmp_path)
    echt = Path.rename

    for stelle in range(1, 100):
        zaehler = iter(range(1, 1000))

        def stoerung(p, dst):
            if next(zaehler) == stelle:
                raise OSError("simulierter Fehler")
            return echt(p, dst)

        monkeypatch.setattr(Path, "rename", stoerung)
        try:
            undo.undo(entry) if rueckwaerts else naming.apply_plan(plan)
            break
        except OSError:
            pass
        finally:
            monkeypatch.setattr(Path, "rename", echt)
        assert _inhalt(tmp_path) == vorher, stelle
        assert not list(tmp_path.rglob(".mp3releaser-*"))
        assert len(undo.load()) == rueckwaerts
    assert stelle > 10
    assert _inhalt(tmp_path) != vorher


def test_misslungener_rueckweg_wird_genannt(tmp_path, monkeypatch):
    """Geht auch das Zurückrollen nicht, steht da, was wo liegt."""
    plan = _kreis(tmp_path, ["a", "b"])
    echt = Path.rename

    def stoerung(p, dst):
        if Path(dst) == tmp_path / "neu" or Path(dst) == tmp_path / "album":
            raise OSError("Datenträger klemmt")
        return echt(p, dst)

    monkeypatch.setattr(Path, "rename", stoerung)
    with pytest.raises(OSError) as fehler:
        naming.apply_plan(plan)
    assert str(tmp_path / "album") + " liegt jetzt unter" in str(fehler.value)


def test_force_ueberschreibt_beim_zuruecknehmen_nichts(tmp_path):
    root, a, b, release, profil = _tausch(tmp_path, "neu")
    service.perform_rename(release, root, profil)
    root.mkdir()
    (root / "fremd.txt").write_text("nicht anfassen")
    entry = undo.last()
    assert any("Ursprung ist belegt" in p for p in undo.check(entry))
    with pytest.raises(undo.UndoError):
        undo.undo(entry, force=True)
    assert (root / "fremd.txt").read_text() == "nicht anfassen"
    assert undo.last().timestamp == entry.timestamp


# ================================================== M04: relative alte Pfade


def test_alter_eintrag_mit_relativem_pfad_trifft_keinen_fremden_ordner(
        tmp_path, monkeypatch):
    """Bis 0.28.7 stand "album" im Protokoll - ohne zu sagen, welches."""
    fremd = tmp_path / "woanders"
    fremd.mkdir()
    (fremd / "neu.txt").write_text("fremd")
    monkeypatch.chdir(fremd)
    undo.save([undo.Entry(timestamp=1.0, release="X",
                          moves=[("alt.txt", "neu.txt")])])
    entry = undo.last()
    assert undo.still_there([entry]) == []
    assert "ohne vollständigen Pfad" in undo.check(entry)[0]
    with pytest.raises(undo.UndoError):
        undo.undo(entry)
    assert (fremd / "neu.txt").read_text() == "fremd"


# ======================================= M05: zwischen zwei Dateisystemen


@pytest.fixture
def zwei_dateisysteme(monkeypatch):
    """``rename`` zwischen Ordnern scheitert wie zwischen zwei Volumes."""
    echt = Path.rename

    def rename(p, dst):
        if p.parent != Path(dst).parent:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        return echt(p, dst)

    monkeypatch.setattr(Path, "rename", rename)


@pytest.mark.parametrize("art", ["ordner", "datei"])
def test_inzwischen_belegter_zielname_bleibt_unberuehrt(tmp_path, monkeypatch,
                                                        zwei_dateisysteme, art):
    """Ein zweiter Lauf legt sein Release ab, während wir noch kopieren."""
    (tmp_path / "ein").mkdir()
    (tmp_path / "aus").mkdir()
    quelle, ziel = tmp_path / "ein" / "x", tmp_path / "aus" / "x"
    kopiere = "copytree" if art == "ordner" else "copy2"
    echt = getattr(shutil, kopiere)
    if art == "ordner":
        quelle.mkdir()
        (quelle / "a").write_text("unser")
    else:
        quelle.write_text("unser")

    def waehrenddessen(src, dst, *args, **kwargs):
        ergebnis = echt(src, dst, *args, **kwargs)
        if art == "ordner" and Path(src) == quelle:
            ziel.mkdir()
        elif art == "datei":
            ziel.write_text("fremd")
        return ergebnis

    monkeypatch.setattr(shutil, kopiere, waehrenddessen)
    with pytest.raises(OSError):
        output.move_path(quelle, ziel)
    assert quelle.exists()
    if art == "datei":
        assert ziel.read_text() == "fremd"
    else:
        assert ziel.is_dir() and not list(ziel.iterdir())
    assert [p.name for p in (tmp_path / "aus").iterdir()] == ["x"]


def test_volles_ziel_nennt_grund_und_datei(tmp_path, monkeypatch,
                                           zwei_dateisysteme):
    """``copytree`` meldet eine Python-Liste mit den Namen aller Dateien."""
    quelle = tmp_path / "ein" / "x"
    quelle.mkdir(parents=True)
    (tmp_path / "aus").mkdir()
    for name in "abc":
        (quelle / name).write_text(name)

    def voll(src, dst, **_kwargs):
        raise OSError(errno.ENOSPC, "No space left on device", str(src),
                      None, str(dst))

    monkeypatch.setattr(shutil.copytree, "__defaults__",
                        tuple(voll if d is shutil.copy2 else d
                              for d in shutil.copytree.__defaults__))
    with pytest.raises(OSError) as fehler:
        output.move_path(quelle, tmp_path / "aus" / "x")
    text = str(fehler.value)
    assert text.startswith(f"No space left on device: {quelle}/")
    assert text.endswith("(und 2 weitere)")
    assert len(list(quelle.iterdir())) == 3
    assert not list((tmp_path / "aus").iterdir())


def test_original_laesst_sich_nicht_loeschen(tmp_path, monkeypatch,
                                             zwei_dateisysteme):
    quelle, ziel = tmp_path / "ein" / "x", tmp_path / "aus" / "x"
    quelle.mkdir(parents=True)
    ziel.parent.mkdir()
    (quelle / "a").write_text("a")
    echt = shutil.rmtree

    def gesperrt(pfad, *args, **kwargs):
        if Path(pfad) == quelle:
            raise PermissionError(errno.EACCES, "Permission denied", str(pfad))
        return echt(pfad, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", gesperrt)
    with pytest.raises(OSError, match="Kopie liegt vollständig unter"):
        output.move_path(quelle, ziel)
    assert (ziel / "a").read_text() == (quelle / "a").read_text() == "a"


# ===================================================== M07/M08: erzeugen


def test_gescheiterter_lauf_stellt_ueberschriebenes_und_aufgeraeumtes_her(
        tmp_path, monkeypatch):
    root = tmp_path / "album"
    _flac(root / "01-x.flac")
    release = service.scan(root).release
    service.build(release, root, service.BuildOptions(nfo=False))
    (root / "alt.nfo").write_bytes(b"von Hand")
    vorher = {p.name: p.read_bytes() for p in root.iterdir()}

    def voll(*_args, **_kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(service, "write_release_m3us", voll)
    release.album = "Anderes Album"
    with pytest.raises(OSError):
        service.build(release, root, service.BuildOptions(nfo=False, clean=True))
    assert {p.name: p.read_bytes() for p in root.iterdir()} == vorher


def test_release_erstellen_prueft_die_vorlage_zuerst(tmp_path):
    from releaser.browse import Mount, MountedSource
    from releaser.uistate import AppState, Level

    _flac(tmp_path / "album" / "x.flac")
    vorher = (tmp_path / "album" / "x.flac").read_bytes()
    vorlage = tmp_path / "v.skl"
    vorlage.write_bytes(b"|#Release   |")
    state = AppState(source=MountedSource([Mount("in", tmp_path)]))
    assert state.load("in/album") and state.load_template(str(vorlage))
    state.set_field("artist", "Neu")
    vorlage.unlink()
    assert state.produce() is None
    assert any("Vorlage" in m.text for m in state.messages
               if m.level is Level.ERROR)
    assert (tmp_path / "album" / "x.flac").read_bytes() == vorher
    assert undo.load() == []


# ==================================================== Protokoll im Ganzen


def test_eintrag_uebersteht_json_vollstaendig():
    entry = undo.Entry(timestamp=2.0, release="R", moves=[("/a", "/b")],
                       stages=[1], states={"/x.flac": {"vorbis": [["a", "b"]]}},
                       owner="wer")
    assert undo.Entry.from_dict(json.loads(json.dumps(entry.as_dict()))) == entry
