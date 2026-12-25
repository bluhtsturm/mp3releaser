"""Oberfläche und Rücknahme über mehrere Arbeitsschritte (M21–M25).

Die ``M``-Nummern stammen aus der externen Durchsicht von 0.28.7.
"""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from mutagen.flac import FLAC

from releaser import naming, service, tagwriter as tw, undo
from releaser.browse import Mount, MountedSource
from releaser.uistate import AppState


def _ton(p, artist):
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg nicht installiert")
    p.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=1", "-metadata", f"artist={artist}",
                    "-metadata", "title=Test", "-metadata", "album=Testalbum",
                    str(p)], check=True)
    return p


# ================================= M21: zwei Fenster, eine Sitzung
#
# Mit einem echten Browser ist der Fall in beiden Fassungen durchgespielt; hier
# steht er auf der Ebene der Schnittstelle, damit ihn jeder Testlauf prüft.


@pytest.fixture
def fenster(tmp_path):
    """Zwei Releases im Eingang und der Dienst dazu, wie ihn zwei Fenster
    desselben Browsers sehen: ein Cookie, eine Sitzung."""
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from releaser.frontends.web.app import create_app

    _ton(tmp_path / "alpha" / "a.flac", "Artist A")
    _ton(tmp_path / "beta" / "b.flac", "Artist B")
    client = TestClient(create_app(
        MountedSource([Mount("in", tmp_path)]),
        tags=tw.TagProfile(fields=frozenset({"artist"})),
        build_options=service.BuildOptions(nfo=False)))

    def laden(ordner, artist):
        client.post("/api/load", json={"path": f"in/{ordner}"})
        return client.post("/api/field",
                           json={"name": "artist", "value": artist}).json()

    return client, laden


def _stand(tmp_path):
    return {str(p.relative_to(tmp_path)): p.read_bytes()
            for p in sorted(tmp_path.rglob("*")) if p.is_file()}


@pytest.mark.parametrize("was", ["tags", "rename"])
def test_m21_bestaetigung_gilt_nur_dem_gezeigten_plan(tmp_path, fenster, was):
    client, laden = fenster
    laden("alpha", "NeuA")
    plan_a = client.post(f"/api/plan/{was}", json={}).json()["plan"]
    laden("beta", "NeuB")
    plan_b = client.post(f"/api/plan/{was}", json={}).json()["plan"]
    assert plan_a["id"] != plan_b["id"]
    vorher = _stand(tmp_path)

    antwort = client.post(f"/api/apply/{was}", json={"plan": plan_a["id"]}).json()
    assert _stand(tmp_path) == vorher
    assert any("Inzwischen hat sich etwas geändert" in m["text"]
               for m in antwort["messages"])
    # Der andere Dialog steht noch offen und gilt
    client.post(f"/api/apply/{was}", json={"plan": plan_b["id"]})
    nachher = _stand(tmp_path)
    assert nachher != vorher and nachher["alpha/a.flac"] == vorher["alpha/a.flac"]


@pytest.mark.parametrize("was", ["tags", "rename"])
def test_m21_geaenderte_eingabe_macht_den_plan_ungueltig(tmp_path, fenster, was):
    client, laden = fenster
    laden("alpha", "NeuA")
    plan = client.post(f"/api/plan/{was}", json={}).json()["plan"]
    client.post("/api/field", json={"name": "artist", "value": "Noch neuer"})
    vorher = _stand(tmp_path)
    client.post(f"/api/apply/{was}", json={"plan": plan["id"]})
    client.post(f"/api/apply/{was}", json={})           # auch ohne Kennung
    assert _stand(tmp_path) == vorher


@pytest.mark.parametrize("url,body", [
    ("/api/produce", {}), ("/api/build", {}),
    ("/api/field", {"name": "album", "value": "Falsch"}),
    ("/api/filename", {"index": 0, "value": "falsch"})])
def test_m21_klick_im_anderen_fenster_trifft_nicht_das_neue_release(
        tmp_path, fenster, url, body):
    client, laden = fenster
    alt = {"X-Release": laden("alpha", "NeuA")["release_id"]}
    neu = {"X-Release": laden("beta", "NeuB")["release_id"]}
    stand = client.get("/api/state").json()
    vorher = _stand(tmp_path)

    antwort = client.post(url, json=body, headers=alt).json()
    assert _stand(tmp_path) == vorher
    assert "in einem anderen fenster" in antwort["messages"][-1]["text"].lower()
    assert antwort["groups"] == stand["groups"]
    assert antwort["names"] == stand["names"]
    assert antwort["release_id"] == neu["X-Release"]

    antwort = client.post(url, json=body, headers=neu).json()
    assert not any("anderen Fenster" in m["text"] for m in antwort["messages"])


def test_m21_die_seite_schickt_beide_kennungen_mit():
    from releaser.frontends.web import app

    seite = (app.STATIC / "index.html").read_text(encoding="utf-8")
    assert 'options.headers["X-Release"] = current.release_id' in seite
    assert "{ plan: pendingId }" in seite


def test_m22_produce_beruecksichtigt_expliziten_ape_wunsch(tmp_path):
    p = _ton(tmp_path / "album" / "test.mp3", "Artist")
    tags = tw.TagProfile(fields=frozenset({"title"}), write_apev2=True, write_id3v1=False)
    state = AppState(source=MountedSource([Mount("in", tmp_path)]), tags=tags,
                     naming=naming.NamingProfile(dir_pattern="album", file_pattern="test"),
                     build_options=service.BuildOptions(nfo=False))
    assert state.load("in/album")
    assert "apev2" not in tw.trailing_containers(p)
    done = state.produce()
    assert done is not None
    assert "apev2" in tw.trailing_containers(p), done


def test_m23_release_und_cd_ordner_duerfen_gleich_heissen(tmp_path):
    root = tmp_path / "alt"
    for nr in (1, 2):
        _ton(root / f"cd{nr}" / "test.flac", "Artist")
    release = service.scan(root).release
    assert release.multi_disc
    profil = naming.NamingProfile(dir_pattern="cd1", file_pattern="test")
    plan, ziel = service.perform_rename(release, root, profil)
    assert plan.is_safe
    assert ziel == tmp_path / "cd1"
    assert all(Path(t.path).is_relative_to(ziel) for t in release.tracks)


def test_m24_zwei_prozesse_verlieren_keinen_undo_eintrag(tmp_path):
    # Der erste Prozess pausiert kurz vor dem atomaren Austausch des Journals.
    # Eine prozessübergreifende Sperre darf den zweiten bis dahin warten lassen.
    assert Path(os.environ["XDG_STATE_HOME"]) != Path.home() / ".local/state"
    skript = """
import os, sys, time
from pathlib import Path
from releaser import undo
base, wer = Path(sys.argv[1]), sys.argv[2]
original = os.replace
def austausch(src, dst, *args, **kwargs):
    if wer == 'A' and Path(dst) == undo.journal_path():
        (base / 'bereit').touch()
        grenze = time.monotonic() + 2.0
        while not (base / 'fertig').exists() and time.monotonic() < grenze:
            time.sleep(0.01)
    return original(src, dst, *args, **kwargs)
os.replace = austausch
undo.record([(base / (wer+'-alt'), base / (wer+'-neu'))], wer)
if wer == 'B':
    (base / 'fertig').touch()
"""
    cmd = [sys.executable, "-c", skript, str(tmp_path)]
    with subprocess.Popen([*cmd, "A"]) as proc:
        for _ in range(250):
            if (tmp_path / "bereit").exists() or proc.poll() is not None:
                break
            time.sleep(0.02)
        subprocess.run([*cmd, "B"], check=True, timeout=15)
        assert proc.wait(timeout=15) == 0
    assert sorted(e.release for e in undo.load()) == ["A", "B"]


def test_m25_undo_verwechselt_ersetzte_datei_nicht_mit_original(tmp_path):
    p = _ton(tmp_path / "album" / "track.flac", "Alt")
    release = service.scan(p.parent).release
    release.artist = "Neu"
    profil = tw.TagProfile(fields=frozenset({"artist"}))
    plan = tw.plan_tags(release, profil)
    tw.apply_tags(plan, profil)
    assert FLAC(p)["artist"] == ["Neu"]
    p.rename(tmp_path / "archiv.flac")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=900:duration=2", "-metadata", "artist=Andere Aufnahme",
                    str(p)], check=True)
    try:
        undo.undo(plan.journal)
    except undo.UndoError:
        pass
    assert FLAC(p)["artist"] == ["Andere Aufnahme"]


# =============================================================== weitere Fälle


def test_m22_zweiter_lauf_findet_nichts_mehr_zu_tun(tmp_path):
    p = _ton(tmp_path / "album" / "test.mp3", "Artist")
    state = AppState(source=MountedSource([Mount("in", tmp_path)]),
                     tags=tw.TagProfile(write_apev2=True, write_lyrics3=True),
                     build_options=service.BuildOptions(nfo=False))
    assert state.load("in/album")
    assert state.produce() is not None
    datei, = state.root.glob("*.mp3")
    vorher = datei.read_bytes()
    done = state.produce()
    assert "Tags: waren schon so, wie sie sein sollen" in done
    assert datei.read_bytes() == vorher
    while state.undo_candidate():
        assert state.undo_last(), [m.text for m in state.messages][-3:]
    assert tw.trailing_containers(p) == set()


@pytest.mark.parametrize("stufen", [True, False], ids=["neu", "vor 0.28.8"])
def test_m23_undo_kennt_den_releaseordner(tmp_path, stufen):
    root = tmp_path / "alt"
    for nr in (1, 2):
        _ton(root / f"cd{nr}" / "test.flac", "Artist")
    release = service.scan(root).release
    service.perform_rename(release, root,
                           naming.NamingProfile(dir_pattern="cd1", file_pattern="x"))
    entry = undo.last()
    if not stufen:
        entry.stages = []
    assert undo.release_place(entry) == (root, tmp_path / "cd1")
    undo.undo(entry)
    assert sorted(p.name for p in root.iterdir()) == ["cd1", "cd2"]


def test_m24_viele_schreiber_verlieren_nichts(tmp_path):
    skript = ("import sys; from releaser import undo\n"
              "for i in range(5): undo.record([(f'/{sys.argv[1]}{i}', '/z')], sys.argv[1])")
    laeufe = [subprocess.Popen([sys.executable, "-c", skript, wer],
                               cwd=Path(undo.__file__).parent.parent)
              for wer in "ABCD"]
    assert [lauf.wait(30) for lauf in laeufe] == [0] * 4
    assert sorted(e.release for e in undo.load()) == sorted("ABCD" * 5)


def test_m24_ohne_sperre_geht_es_trotzdem_weiter(monkeypatch):
    """Manches Netzlaufwerk kennt keine Sperren - dann eben wie früher."""
    def nein(*_args):
        raise OSError("Operation not supported")

    monkeypatch.setattr(undo.fcntl, "flock", nein)
    undo.record([(Path("/a"), Path("/b"))], "X")
    assert undo.last().release == "X"


@pytest.mark.parametrize("ext", ["mp3", "flac", "ogg", "opus", "m4a"])
def test_m25_neu_getaggt_ist_noch_dieselbe_aufnahme(tmp_path, ext):
    """Wer seitdem mit einem anderen Programm nachgetaggt hat, darf zurück."""
    import mutagen

    p = _ton(tmp_path / f"a.{ext}", "Alt")
    release = service.scan(tmp_path).release
    release.artist = release.tracks[0].artist = "Neu"
    tw.apply_tags(tw.plan_tags(release))
    audio = mutagen.File(p, easy=True)
    audio["album"] = "Lang " * 2000             # verschiebt alles dahinter
    audio.save()
    entry = undo.last()
    assert undo.replaced_files(entry) == [] and undo.check(entry) == []
    undo.undo(entry)
    assert tw.read_file(p).artist == "Alt"


def test_m25_force_laesst_die_ersetzte_datei_in_ruhe(tmp_path):
    a = _ton(tmp_path / "01-a.flac", "Alt")
    b = _ton(tmp_path / "02-b.flac", "Alt")
    release = service.scan(tmp_path).release
    release.artist = "Neu"
    for track in release.tracks:
        track.artist = "Neu"
    tw.apply_tags(tw.plan_tags(release))
    b.unlink()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=880:duration=1", "-metadata", "artist=Fremd",
                    str(b)], check=True)
    fremd = b.read_bytes()
    problem, = undo.check(undo.last())
    assert "andere Audiodaten" in problem and "02-b.flac" in problem
    assert undo.undo(undo.last(), force=True) == [(a, a)]
    assert (FLAC(a)["artist"], b.read_bytes()) == (["Alt"], fremd)
