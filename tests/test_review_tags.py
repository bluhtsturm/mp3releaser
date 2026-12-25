"""Tags schreiben und zurücknehmen, geprüft an der fertigen Datei (M09–M14).

Die ``M``-Nummern stammen aus der externen Durchsicht von 0.28.7; ihre
Prüffälle stehen hier unverändert, danach die weiteren.
"""

import shutil
import subprocess

import pytest
from mutagen.apev2 import APEv2
from mutagen.flac import FLAC
from mutagen.id3 import APIC, COMM, ID3, TDRC, TIT2, TPE1, TXXX

from releaser import lyrics3, service, tagstate, tagwriter as tw, undo
from releaser.checksums import audio_bounds, audio_fingerprint
from releaser.frontends.cli import main


def _ton(tmp_path, ext="mp3"):
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg nicht installiert")
    p = tmp_path / ("01-test." + ext)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=1", "-metadata", "title=Test",
                    "-metadata", "artist=Alt", "-metadata", "track=1/12",
                    "-metadata", "date=2020-03-14", str(p)], check=True)
    return p


def _schreibe(release, profil):
    plan = tw.plan_tags(release, profil)
    tw.apply_tags(plan, profil)
    return plan


@pytest.mark.parametrize("feld", ["date", "artist"])
def test_m09_undo_erhaelt_urspruengliche_metadaten(tmp_path, feld):
    p = _ton(tmp_path, "flac")
    audio = FLAC(p)
    audio["artist"] = ["Alt", "Gast"]
    audio.save()
    vorher = list(audio[feld])
    release = service.scan(tmp_path).release
    release.artist, release.year = "Neu", 2024
    profil = tw.TagProfile(fields=frozenset({feld}))
    plan = _schreibe(release, profil)
    assert FLAC(p)[feld] != vorher
    undo.undo(plan.journal)
    assert FLAC(p)[feld] == vorher


@pytest.mark.parametrize("ext", ["mp3", "flac"])
def test_m10_no_totals_entfernt_vorhandene_gesamtzahl(tmp_path, ext):
    p = _ton(tmp_path, ext)
    assert main(["tag", str(tmp_path), "--fields", "tracknumber",
                 "--no-totals", "--apply"]) == 0
    info = tw.read_file(p)
    assert (info.track_no, info.total_tracks) == (1, None)


def test_m11_bei_gleichem_titel_ist_neuer_tagblock_rueckgaengig(tmp_path):
    p = _ton(tmp_path)
    vorher = tw.trailing_containers(p)
    assert "apev2" not in vorher
    profil = tw.TagProfile(fields=frozenset({"title"}), write_apev2=True, write_id3v1=False)
    plan = _schreibe(service.scan(tmp_path).release, profil)
    assert "apev2" in tw.trailing_containers(p)
    assert undo.last() is not None, (plan.changes, vorher, tw.trailing_containers(p))
    undo.undo(undo.last())
    assert tw.trailing_containers(p) == vorher


def test_m12_titelaenderung_bewahrt_lyrics3_inhalt(tmp_path):
    p = _ton(tmp_path)
    lyrics3.write(p, {"title": "Test", "lyrics": "Messwert 123", "artist": "Alt"})
    assert lyrics3.read(p)["lyrics"] == "Messwert 123"
    release = service.scan(tmp_path).release
    release.tracks[0].title = "Neu"
    profil = tw.TagProfile(fields=frozenset({"title"}), write_lyrics3=True, write_id3v1=False)
    _schreibe(release, profil)
    tags = lyrics3.read(p)
    assert tags["title"] == "Neu"
    assert (tags.get("lyrics"), tags.get("artist")) == ("Messwert 123", "Alt"), tags


def test_m13_undo_setzt_auch_vorhandenes_apev2_zurueck(tmp_path):
    p = _ton(tmp_path)
    ape = APEv2()
    ape["Title"] = "Eigener APE-Titel"
    ape.save(p)
    release = service.scan(tmp_path).release
    release.tracks[0].title = "Neu"
    profil = tw.TagProfile(fields=frozenset({"title"}), write_apev2=True, write_id3v1=False)
    plan = _schreibe(release, profil)
    assert str(APEv2(p)["Title"]) == "Neu"
    undo.undo(plan.journal)
    assert str(ID3(p)["TIT2"]) == "Test"
    assert str(APEv2(p)["Title"]) == "Eigener APE-Titel"


def test_m14_flac_beschreibung_wird_nicht_endlos_zum_loeschen_angeboten(tmp_path):
    p = _ton(tmp_path, "flac")
    audio = FLAC(p)
    audio["description"] = "Notiz"
    audio.save()
    profil = tw.TagProfile(fields=frozenset({"comment"}), comment="")
    release = service.scan(tmp_path).release
    plan = _schreibe(release, profil)
    wieder = tw.plan_tags(release, profil)
    assert not wieder.changes, (plan.changes, wieder.changes)


# ============================================== alle Formate, alle Zustände


def _reich_id3(p, fassung):
    """Eine MP3 mit allem, was dazugehört: Cover, Zusatzfelder, drei
    Zusatztags - und je eigene Werte darin."""
    tags = ID3()
    for frame in (TIT2(encoding=3, text="Test"), TDRC(encoding=3, text="2020-03-14"),
                  TPE1(encoding=3, text=["Alt", "Gast"]),
                  COMM(encoding=3, lang="deu", desc="", text="Notiz"),
                  COMM(encoding=3, lang="eng", desc="iTunNORM", text="0001"),
                  TXXX(encoding=3, desc="X", text="y"),
                  APIC(encoding=0, mime="image/png", type=3, desc="", data=b"PNG")):
        tags.add(frame)
    tagstate.save_id3(tags, p, fassung, v1=2)
    v1 = p.read_bytes()[-128:]
    p.write_bytes(p.read_bytes()[:-128])
    lyrics3.replace(p, lyrics3.build(
        {"lyrics": "La la", "title": "Test", "comment": "Info"},
        existing=[(b"IND", b"01"), (b"XYZ", b"eins"), (b"XYZ", b"zwei")]))
    ape = APEv2()
    ape["Title"], ape["Artist"] = "Eigen", ["Alt", "Gast"]
    ape["Year"], ape["Replaygain"] = "2020-03-14", "-3 dB"
    ape.save(p)
    p.write_bytes(p.read_bytes() + v1)


def _reich_vorbis(p, _fassung):
    audio = tagstate.open_vorbis(p)
    audio.delete()
    audio = tagstate.open_vorbis(p)
    if audio.tags is None:
        audio.add_tags()
    for paar in (("TITLE", "Test"), ("ARTIST", "Alt"), ("Artist", "Gast"),
                 ("DATE", "2020-03-14"), ("YEAR", "2020"), ("LABEL", "L"),
                 ("TRACKNUMBER", "1"), ("TOTALTRACKS", "12"),
                 ("DISCNUMBER", "1"), ("TOTALDISCS", "2"),
                 ("DESCRIPTION", "Notiz")):
        audio.tags.append(paar)
    audio.save()


def _reich_mp4(p, _fassung):
    from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm

    audio = MP4(p)
    audio["\xa9nam"], audio["\xa9ART"] = ["Test"], ["Alt", "Gast"]
    audio["\xa9day"], audio["trkn"] = ["2020-03-14T00:00:00Z"], [(1, 12)]
    audio["covr"] = [MP4Cover(b"PNG", MP4Cover.FORMAT_PNG)]
    audio["cpil"], audio["tmpo"] = True, [120]
    audio["----:com.apple.iTunes:LABEL"] = [MP4FreeForm(b"Label")]
    audio.save()


def _in_der_datei(p):
    """Alle Tags, wie sie dastehen - je Block getrennt."""
    if p.suffix == ".mp3":
        v2 = ID3(p, load_v1=False, translate=False)
        try:
            ape = sorted((k, str(v)) for k, v in APEv2(p).items())
        except Exception:                       # noqa: BLE001 - kein Block
            ape = None
        # Die Zeichenkodierung wechselt mit der Fassung, der Inhalt nicht
        return (v2.version, sorted((k, getattr(f, "text", None) or f.data)
                                   for k, f in v2.items()),
                ape, lyrics3.block(p), tagstate.id3v1_block(p))
    if p.suffix == ".m4a":
        from mutagen.mp4 import MP4

        return sorted((k, repr(v)) for k, v in MP4(p).tags.items())
    return sorted(tagstate.open_vorbis(p).tags)


REICH = {"mp3": _reich_id3, "flac": _reich_vorbis, "ogg": _reich_vorbis,
         "opus": _reich_vorbis, "m4a": _reich_mp4}


@pytest.mark.parametrize("strip", [False, True], ids=["ergänzen", "restlos"])
@pytest.mark.parametrize("ext,fassung", [("mp3", 4), ("mp3", 3), ("flac", 4),
                                         ("ogg", 4), ("opus", 4), ("m4a", 4)])
def test_undo_legt_jedes_feld_so_zurueck_wie_es_war(tmp_path, ext, fassung, strip):
    p = _ton(tmp_path, ext)
    REICH[ext](p, fassung)
    vorher, aufnahme = _in_der_datei(p), audio_fingerprint(p)
    release = service.scan(tmp_path).release
    release.artist, release.year, release.album = "Neu", 2024, "Album"
    release.tracks[0].title, release.tracks[0].artist = "Neü", "Neu"

    # id3v2_version=4 schreibt die v2.3-Datei um - auch das kommt zurück
    profil = tw.TagProfile(strip_existing=strip, write_apev2=True,
                           write_lyrics3=True, comment="K")
    _schreibe(release, profil)
    assert _in_der_datei(p) != vorher
    assert audio_fingerprint(p) == aufnahme         # die Aufnahme ist dieselbe
    assert tw.plan_tags(release, profil).changes == []       # nichts mehr offen

    entry = undo.last()
    assert undo.check(entry) == []
    undo.undo(entry)
    assert _in_der_datei(p) == vorher
    assert audio_fingerprint(p) == aufnahme


def test_datei_ganz_ohne_tags_ist_danach_wieder_ohne(tmp_path):
    from mutagen.id3 import ID3NoHeaderError, delete

    p = _ton(tmp_path)
    delete(p)
    roh = p.read_bytes()
    _schreibe(service.scan(tmp_path).release,
              tw.TagProfile(write_apev2=True, write_lyrics3=True))
    assert p.read_bytes() != roh
    undo.undo(undo.last())
    with pytest.raises(ID3NoHeaderError):
        ID3(p)
    assert p.read_bytes() == roh


def test_grosses_cover_wird_vor_dem_entfernen_angekuendigt(tmp_path):
    """Es stünde sonst je Track im Protokoll - also vorher Bescheid sagen."""
    p = _ton(tmp_path)
    tags = ID3(p)
    tags.add(APIC(encoding=0, mime="image/png", type=3, desc="",
                  data=b"x" * (tagstate.LARGEST + 1)))
    tags.save(p)
    profil = tw.TagProfile(strip_existing=True)
    plan = tw.plan_tags(service.scan(tmp_path).release, profil)
    assert any("APIC" in w and "kommt mit der Rücknahme nicht" in w
               for w in plan.warnings), plan.warnings
    assert tw.OTHER in {c.field for c in plan.changes}
    tw.apply_tags(plan, profil)
    assert undo.journal_path().stat().st_size < tagstate.LARGEST


def test_altes_protokoll_ohne_gesicherten_zustand_geht_weiter(tmp_path):
    p = _ton(tmp_path, "flac")
    undo.record_tags({str(p): {"title": "Früher"}}, "X")
    assert undo.check(undo.last()) == []
    undo.undo(undo.last())
    assert FLAC(p)["title"] == ["Früher"]


# ============================================================ Einzelheiten


def test_m10_ersatzschluessel_und_disc_gesamtzahl(tmp_path):
    p = _ton(tmp_path, "flac")
    audio = FLAC(p)
    audio["totaltracks"], audio["discnumber"], audio["totaldiscs"] = "12", "1", "2"
    audio.save()
    release = service.scan(tmp_path).release
    profil = tw.TagProfile(write_totals=False, write_disc_for_single=True)
    _schreibe(release, profil)
    info = tw.read_file(p)
    assert (info.track_no, info.total_tracks) == (1, None)
    assert (info.disc_no, info.total_discs) == (1, None)
    assert tw.plan_tags(release, profil).changes == []


def test_m11_vorschau_nennt_die_zusatztags(tmp_path):
    _ton(tmp_path)
    profil = tw.TagProfile(fields=frozenset({"title"}), write_apev2=True,
                           write_lyrics3=True)
    plan = tw.plan_tags(service.scan(tmp_path).release, profil)
    assert [(c.field, c.old, c.new) for c in plan.changes] == [
        ("ID3v1", "", "neu"), ("APEv2", "", "neu"), ("Lyrics3", "", "neu")]
    assert "APEv2" in tw.format_plan(plan, tmp_path)


def test_ohne_aenderung_wird_keine_datei_geschrieben(tmp_path):
    p = _ton(tmp_path)
    release = service.scan(tmp_path).release
    _schreibe(release, tw.TagProfile())
    vorher, zeit = p.read_bytes(), p.stat().st_mtime_ns
    assert tw.apply_tags(tw.plan_tags(release, tw.TagProfile())) == []
    assert (p.read_bytes(), p.stat().st_mtime_ns) == (vorher, zeit)


def test_m12_beschaedigter_lyrics3_block_bleibt_wie_er_ist(tmp_path):
    p = _ton(tmp_path)
    koerper = lyrics3.BEGIN + b"IND0000200" + b"ETT99999zu kurz"
    kaputt = koerper + f"{len(koerper):06d}".encode() + lyrics3.END
    lyrics3.replace(p, kaputt)
    assert lyrics3.block(p) == kaputt
    with pytest.raises(lyrics3.Lyrics3Error):
        lyrics3.write(p, {"title": "Neu"})
    release = service.scan(tmp_path).release
    release.tracks[0].title = "Neu"
    plan = _schreibe(release, tw.TagProfile(write_lyrics3=True))
    assert any("Lyrics3-Block bleibt" in w for w in plan.warnings)
    assert lyrics3.block(p) == kaputt
    assert str(ID3(p)["TIT2"]) == "Neu"


def test_m14_kommentar_wird_neben_der_beschreibung_gesetzt(tmp_path):
    p = _ton(tmp_path, "flac")
    audio = FLAC(p)
    audio["description"] = "Notiz"
    audio.save()
    assert tw.read_file(p).comment == "Notiz"       # zum Anzeigen reicht sie
    release = service.scan(tmp_path).release
    _schreibe(release, tw.TagProfile(comment="Neu"))
    assert (FLAC(p)["comment"], FLAC(p)["description"]) == (["Neu"], ["Notiz"])


def test_id3v23_schreibt_das_jahr_in_sein_eigenes_feld(tmp_path):
    """``TDRC`` gibt es erst seit v2.4 - ältere Abspieler zeigten kein Jahr."""
    p = _ton(tmp_path)
    release = service.scan(tmp_path).release
    release.year = 2024
    profil = tw.TagProfile(id3v2_version=3)
    _schreibe(release, profil)
    tags = ID3(p, translate=False, load_v1=False)
    assert tags.version[:2] == (2, 3)
    assert str(tags["TYER"]) == "2024" and "TDRC" not in tags
    assert tw.plan_tags(release, profil).changes == []


def test_apev2_block_von_131_bytes_ist_kein_id3v1(tmp_path):
    """Dann steht das "TAG" aus "APETAGEX" genau da, wo ID3v1 anfinge."""
    p = _ton(tmp_path)
    roh = p.read_bytes()
    ape = APEv2()
    ape["Title"] = ""
    laenge = 0
    while laenge != 131:
        ape["Title"] = str(ape["Title"]) + "x"
        ape.save(p)
        laenge = len(p.read_bytes()) - len(roh)
        assert laenge <= 131
    assert tw.trailing_containers(p) == {"apev2"}
    assert tagstate.id3v1_block(p) == b""
    assert audio_bounds(p).end == len(roh)
    lyrics3.write(p, {"title": "T"})
    assert lyrics3.read(p)["title"] == "T"
    assert str(APEv2(p)["Title"]) == str(ape["Title"])


def test_musepack_ersatzschluessel_und_ruecknahme(tmp_path):
    """Ohne Encoder: ein SV7-Kopf mit Rauschen dahinter genügt zum Taggen."""
    p = tmp_path / "01-test.mpc"
    p.write_bytes(b"MP+\x17" + (100).to_bytes(4, "little") + bytes(24)
                  + bytes(range(256)) * 20)
    ape = APEv2()
    for key, value in (("Title", "Test"), ("Artist", ["Alt", "Gast"]),
                       ("Date", "2020-03-14"), ("Track", "1/12"),
                       ("Tracktotal", "12"), ("Label", "L")):
        ape[key] = value
    ape.save(p)
    vorher = sorted((k, str(v)) for k, v in APEv2(p).items())
    release = service.scan(tmp_path).release
    release.artist, release.year = "Neu", 2024
    release.tracks[0].artist = "Neu"
    profil = tw.TagProfile(write_totals=False)
    _schreibe(release, profil)
    assert "Tracktotal" not in APEv2(p) and str(APEv2(p)["Track"]) == "1"
    assert tw.plan_tags(release, profil).changes == []
    undo.undo(undo.last())
    assert sorted((k, str(v)) for k, v in APEv2(p).items()) == vorher
