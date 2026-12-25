"""Umlaute in der .nfo: ä, ö, ü und ß stehen dort ausgeschrieben.

Zwei Zeichen statt einem - deshalb geht es hier vor allem um Breiten: Umbruch,
Spalten, Rahmen und die Zähler der Oberflächen müssen mit der Länge rechnen,
die der Wert in der .nfo hat.
"""

import sys
import unicodedata
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from releaser.fields import BY_NAME, build_views, nfo_form
from releaser.model import Disc, Release, Track
from releaser.service import BuildOptions, build
from releaser.skl import Template
from releaser.tags import Settings
from releaser.text import expand_umlauts, nfo_text, to_ascii
from releaser.uistate import AppState

ROOT = Path(__file__).resolve().parents[1]
STANDARD = ROOT / "templates" / "standard.skl"


@pytest.mark.parametrize("value,expected", [
    ("Für Übermorgen", "Fuer Uebermorgen"),
    ("Öl, Ärger, Süße", "Oel, Aerger, Suesse"),
    ("ÜBER ALLES", "UEBER ALLES"),
    ("STRAßE", "STRASSE"),
    ("GROẞ", "GROSS"),
    ("TÜV", "TUEV"),
    ("Ä-Team", "Ae-Team"),
    ("Ü", "Ue"),
    (unicodedata.normalize("NFD", "Für Übermorgen"), "Fuer Uebermorgen"),
    ("Motörhead", "Motoerhead"),
    # kein deutsches Zeichen - bleibt, CP437 kennt es
    ("Café Señor", "Café Señor"),
    ("ganz normal", "ganz normal"),
    ("", ""),
])
def test_expand_umlauts(value, expected):
    assert expand_umlauts(value) == expected


def test_other_characters_still_follow_the_codepage():
    assert nfo_text("Müll™") == "MuellTM"


def test_decomposed_umlauts_in_names_too():
    """Aus macOS kommen Umlaute zerlegt - aus "Für" wurde "Fur"."""
    assert to_ascii(unicodedata.normalize("NFD", "Für Übermorgen")) \
        == "Fuer Uebermorgen"


def release(**values) -> Release:
    values.setdefault("artist", "Die Ärzte")
    values.setdefault("album", "Geräusch für Übermorgen")
    return Release(year=2026, discs=[Disc(1, tracks=[
        Track(1, "Schöne Grüße aus München", 60.0),
        Track(2, "Süße " * 20, 61.0)])], **values)


def test_no_umlaut_survives_and_the_frame_stays_straight():
    text = Template.from_file(STANDARD).render(
        release(notes=["Größe und Übermut " * 12], group_news=["Neuigkeiten für euch"],
                genre="Hörspiel", company="Müller"),
        trim_trailing=False)
    assert not set("äöüÄÖÜß") & set(text)
    assert {len(line) for line in text.split("\n") if line} == {78}
    for expected in ("Die Aerzte", "Geraeusch fuer Uebermorgen",
                     "Schoene Gruesse aus Muenchen", "Neuigkeiten fuer euch",
                     "Hoerspiel", "Mueller"):
        assert expected in text, expected


def test_wrapping_counts_the_written_out_length():
    """Kein Zeichen eines langen Titels geht verloren."""
    text = Template.from_file(STANDARD).render(release(), trim_trailing=False)
    assert text.count("Suesse") == 20


def test_addresses_and_the_template_itself_stay():
    """"mueller.de" wäre eine andere Adresse, und die Zeichen der Vorlage
    stehen in festen Spalten."""
    template = Template.parse("|für dich: #Url                    |\n"
                              "|#Artist              |")
    text = template.render(release(url="https://müller.de"), trim_trailing=False)
    assert text.split("\n")[0].startswith("|für dich: https://müller.de")
    assert text.split("\n")[1] == "|Die Aerzte           |"


def test_preview_and_file_are_the_same(tmp_path):
    root = tmp_path / "Rel"
    root.mkdir()
    state = AppState(release=release(), root=root)
    state.load_template(STANDARD)
    outcome = build(state.release, root,
                    BuildOptions(template=STANDARD, sfv=False, m3u=False))
    written = outcome.created[0].read_bytes().decode("cp437")
    assert written.replace("\r\n", "\n").rstrip("\n") \
        == state.nfo_preview().rstrip("\n")
    assert "Fuer" in written or "fuer" in written


def test_the_model_keeps_its_umlauts():
    """Nur die .nfo schreibt sie aus - Tags und Felder nicht."""
    from releaser.tagwriter import TagProfile, desired_tags

    rel = release()
    Template.from_file(STANDARD).render(rel)
    values = desired_tags(rel, rel.discs[0], rel.tracks[0], TagProfile())
    assert values["title"] == "Schöne Grüße aus München"
    assert values["artist"] == "Die Ärzte"


# ------------------------------------------------------------------- Zähler


def test_overflow_counts_what_ends_up_in_the_nfo():
    """"Für Ümit" hat acht Zeichen, in der .nfo aber zehn."""
    template = Template.parse("|#Artist |")          # acht Zeichen Platz
    width = template.field_widths()["Artist"]
    assert width == 8
    view = {v.spec.name: v for v in build_views(
        Release(artist="Für Ümit"), template=template)}["artist"]
    assert len(view.value) == 8 and view.nfo_value == "Fuer Uemit"
    assert view.overflows
    assert view.truncated == "Fuer Uem"


def test_addresses_are_counted_as_typed():
    assert nfo_form(BY_NAME["url"], "https://müller.de") == "https://müller.de"
    assert nfo_form(BY_NAME["artist"], "Müller") == "Mueller"


def test_wrapped_text_is_never_reported_as_cut():
    """Notizen brechen um. Gemeldet wurde "abgeschnitten", sobald alle Zeilen
    zusammen länger waren als eine."""
    state = AppState(release=release(notes=["Ein Satz. " * 5, "Noch einer. " * 5]))
    state.load_template(STANDARD)
    assert not [w for w in state.overflows() if w.startswith("Notizen")]


def test_truncated_tracks_use_the_written_out_title():
    state = AppState(release=Release(artist="A", discs=[Disc(1, tracks=[
        Track(1, "Grüße", 10.0), Track(2, "Hallo", 10.0)])]))
    state.template = Template.parse("|#N #Trk |")
    width = state.template.track_layout()[0]
    assert width == 5
    assert state.truncated_tracks() == ["Gruesse"]


def test_line_breaks_in_a_tag_separate_words():
    text = Template.parse("|#Album               |").render(
        Release(album="Teil 1\nTeil 2"), Settings())
    assert "Teil 1 Teil 2" in text
