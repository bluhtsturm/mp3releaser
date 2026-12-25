"""SFV, CUE, Playlist, EC-3 und Dupe-Prüfung an ihren Rändern
(M15–M20, M26, M27).

Die ``M``-Nummern stammen aus der externen Durchsicht von 0.28.7; ihre
Prüffälle stehen hier unverändert, danach die weiteren.
"""

import shutil
import subprocess

import pytest

from releaser import naming, playlist, service, sfv
from releaser.frontends.cli import main


def _ff(*args):
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg nicht installiert")
    return subprocess.run(["ffmpeg", "-v", "error", *map(str, args)],
                          check=True, capture_output=True).stdout


def _image(root):
    p = root / "image.flac"
    _ff("-f", "lavfi", "-i", "sine=frequency=440:duration=2",
        "-metadata", "title=Original", p)
    return p


@pytest.mark.parametrize("fall", ["leer", "unlesbar", "teilweise"])
def test_m15_ungueltige_sfv_kann_nicht_erfolgreich_sein(tmp_path, fall):
    p = tmp_path / "test.sfv"
    text = ""
    if fall == "teilweise":
        audio = _image(tmp_path)
        text = sfv.build_sfv([audio]).render()
    if fall != "leer":
        text += "fehlt.mp3 01234\r\n"  # abgeschnittene Prüfsummenzeile
    p.write_bytes(text.encode("ascii"))
    assert main(["verify", str(p)]) != 0


def test_m16_fragmentiertes_m4a_aenderung_im_zweiten_teil(tmp_path):
    p = tmp_path / "audio.m4a"
    liste = tmp_path / "test.sfv"

    def erzeugen(hz):
        _ff("-y", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1.5",
            "-f", "lavfi", "-i", f"sine=frequency={hz}:sample_rate=48000:duration=0.5",
            "-filter_complex", "[0:a][1:a]concat=n=2:v=0:a=1[a]", "-map", "[a]",
            "-c:a", "aac", "-movflags", "+empty_moov+default_base_moof",
            "-frag_duration", "500000", "-f", "mp4", p)
        assert p.read_bytes().count(b"mdat") >= 2
        return _ff("-i", p, "-map", "0:a", "-f", "s16le", "-")

    vorher = erzeugen(550)
    sfv.write_sfv(liste, sfv.build_sfv([p], with_audio_crc=True))
    assert sfv.verify_sfv(liste).ok == [p.name]
    nachher = erzeugen(880)
    assert vorher[:96000] == nachher[:96000] and vorher[-40000:] != nachher[-40000:]
    ergebnis = sfv.verify_sfv(liste)
    assert not ergebnis.success and not ergebnis.retagged, ergebnis


def test_m17_cue_endung_gross_und_klein(tmp_path):
    _image(tmp_path)
    cue = tmp_path / "mix.cue"
    cue.write_text('FILE "image.flac" WAVE\n  TRACK 01 AUDIO\n    INDEX 01 00:00:00\n'
                   '  TRACK 02 AUDIO\n    INDEX 01 00:01:00\n')
    assert len(service.scan(tmp_path).release.tracks) == 2
    cue.rename(tmp_path / "mix.CUE")
    assert len(service.scan(tmp_path).release.tracks) == 2


def test_m18_cue_ohne_tracks_darf_audio_nicht_entfernen(tmp_path):
    image = _image(tmp_path)
    (tmp_path / "mix.cue").write_text('FILE "image.flac" WAVE\n')
    scan = service.scan(tmp_path)
    assert [t.path for t in scan.release.tracks] == [str(image)], scan.warnings


def test_m19_einzeltrack_cue_bleibt_gueltig(tmp_path):
    root = tmp_path / "album"
    root.mkdir()
    image = _image(root)
    (root / "mix.cue").write_text('FILE "image.flac" WAVE\n  TRACK 01 AUDIO\n'
                                  '    TITLE "Kapitel"\n    INDEX 01 00:00:00\n')
    release = service.scan(root).release
    assert release.tracks[0].title == "Kapitel"
    profil = naming.NamingProfile(dir_pattern="album", file_pattern="#N-#Trk")
    plan, ziel = service.perform_rename(release, root, profil)
    assert plan.is_safe
    nochmal = service.scan(ziel)
    assert nochmal.release.tracks[0].title == "Kapitel", (image.exists(), nochmal.warnings)


def test_m20_playlist_hat_einen_abspielbaren_pfad(tmp_path):
    p = tmp_path / "#01.flac"
    _image(tmp_path).rename(p)
    release = service.scan(tmp_path).release
    liste, = playlist.write_release_m3us(release, tmp_path)
    pfade = [s for s in liste.read_text(encoding="cp437").splitlines()
             if s.strip() and not s.startswith("#")]
    assert [liste.parent / s for s in pfade] == [p], liste.read_bytes()


def test_m26_dupecheck_nichtlateinischer_name():
    from releaser.dupecheck import DupeIndex

    name = "東京-夜明け-GRP"
    index = DupeIndex()
    index.add(name)
    treffer = index.check(name)
    assert any(t.exact and t.name == name for t in treffer), (len(index), treffer)


def test_m27_abgeschnittener_ec3_frame_zaehlt_nicht():
    from releaser.audio.eac3 import analyse_stream, parse_syncframe

    data = _ff("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1",
               "-c:a", "eac3", "-b:a", "192k", "-f", "eac3", "-")
    frame = parse_syncframe(data, 0).frame_bytes
    assert frame > 118 and len(data) % frame == 0
    voll = analyse_stream(data)
    defekt = analyse_stream(data[:-frame + 118])
    assert (defekt.frame_count, defekt.samples) == (voll.frame_count - 1, voll.samples - 1536), (
        voll.frame_count, defekt.frame_count, defekt.warnings)
    assert defekt.warnings


# =============================================================== weitere Fälle


def test_m15_kommentare_und_leerzeilen_stoeren_nicht(tmp_path, capsys):
    (tmp_path / "a.mp3").write_bytes(b"eins")
    p = tmp_path / "test.sfv"
    zeilen = sfv.build_sfv([tmp_path / "a.mp3"]).render()
    p.write_text("; ein Kommentar\r\n\r\n" + zeilen + "\r\n")
    assert main(["verify", str(p)]) == 0
    p.write_text("; ein Kommentar\r\n" + zeilen + "b.mp3 0123\r\n")
    capsys.readouterr()
    assert main(["verify", str(p)]) == 1
    ausgabe = capsys.readouterr()
    assert "1 ok, 1 Zeile(n) unlesbar" in ausgabe.out
    assert "Zeile 3 unlesbar: b.mp3 0123" in ausgabe.err


def test_m15_releasepruefung_meldet_leeres_sfv(tmp_path):
    from releaser.checks import check_release

    _image(tmp_path)
    (tmp_path / "x.sfv").write_text("; nur ein Kommentar\r\n")
    bericht = check_release(service.scan(tmp_path).release, tmp_path).render()
    assert "SFV enthält keine Prüfsummen" in bericht


@pytest.mark.parametrize("fragmentiert", [False, True])
def test_m16_umgetaggtes_m4a_bleibt_umgetaggt(tmp_path, fragmentiert):
    """Die Gegenprobe: Ändern sich nur die Tags, ist nichts beschädigt."""
    from mutagen.mp4 import MP4

    p, liste = tmp_path / "audio.m4a", tmp_path / "test.sfv"
    wie = (["-movflags", "+empty_moov+default_base_moof",
            "-frag_duration", "500000"] if fragmentiert else [])
    _ff("-f", "lavfi", "-i", "sine=duration=2", "-c:a", "aac", *wie, "-f", "mp4", p)
    sfv.write_sfv(liste, sfv.build_sfv([p], with_audio_crc=True))
    audio = MP4(p)
    audio["\xa9nam"] = "Ein neuer Titel"
    audio.save()
    ergebnis = sfv.verify_sfv(liste)
    assert ergebnis.success and ergebnis.retagged == [p.name]


def test_m19_ein_track_image_ist_ueberall_ein_image(tmp_path):
    from releaser.browse import Mount, MountedSource
    from releaser.tagwriter import FIELDS, plan_tags
    from releaser.uistate import AppState

    root = tmp_path / "album"
    root.mkdir()
    _image(root)
    (root / "mix.cue").write_text(
        'TITLE "Album"\nFILE "image.flac" WAVE\n  TRACK 01 AUDIO\n'
        '    TITLE "Kapitel"\n    INDEX 01 00:00:00\n')
    release = service.scan(root).release
    assert release.images == {str(root / "image.flac")}
    ziele, = plan_tags(release).targets.values()
    assert set(FIELDS) - set(ziele) == {"title", "tracknumber"}

    state = AppState(source=MountedSource([Mount("in", tmp_path)]))
    assert state.load("in/album")
    zeile, = state.preview_names()["rows"]
    assert zeile["locked"] and zeile["new"] == "image.flac"
    assert state.set_file_name(0, "anders") is False


@pytest.mark.parametrize("windows,pfad", [(False, "./#CD/#01.flac"),
                                          (True, ".\\#CD\\#01.flac")])
def test_m20_raute_im_pfad_auch_mit_umlaut_und_windows_pfaden(windows, pfad):
    eintraege = [playlist.M3uEntry("#CD/#01.flac", 1, "A - #1"),
                 playlist.M3uEntry("02-ü.flac", 1, "B")]
    zeilen = playlist.render_m3u(eintraege, windows_paths=windows).split("\r\n")
    assert zeilen[2] == pfad and zeilen[4] == "02-ü.flac"


def test_m26_verschiedene_namen_bleiben_verschieden():
    from releaser.dupecheck import DupeIndex, normalise

    index = DupeIndex()
    index.extend(["東京-夜明け-GRP", "大阪-夕焼け-GRP", "Für_Elise-Klavier-GRP", "!!!"])
    assert len(index) == 4
    assert [t.name for t in index.check("大阪-夕焼け-WEB-2026-ANDERE")] == [
        "大阪-夕焼け-GRP"]
    assert normalise("ＡＢＣ_für-X-GRP") == normalise("abc.fu\u0308r-x-ANDERE")
    assert index.check("京都-朝-GRP") == []


@pytest.mark.parametrize("rest", [3, 8])
def test_m27_angefangener_frame_am_ende_wird_gemeldet(rest):
    from releaser.audio.eac3 import analyse_stream, parse_syncframe

    data = _ff("-f", "lavfi", "-i", "sine=sample_rate=48000:duration=1",
               "-c:a", "eac3", "-b:a", "192k", "-f", "eac3", "-")
    frame = parse_syncframe(data, 0).frame_bytes
    ganz = analyse_stream(data)
    assert ganz.warnings == []
    kurz = analyse_stream(data[:-frame + rest])
    assert kurz.frame_count == ganz.frame_count - 1
    assert kurz.warnings and str(len(data) - frame) in kurz.warnings[0]
