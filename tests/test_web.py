"""Tests der Weboberfläche.

Geprüft wird über den HTTP-Weg, nicht an der Dienstschicht vorbei - genau der
Weg, den ein Browser nimmt. Schwerpunkt neben dem Ablauf: dass die Fassung
wirklich nur die eingehängten Ordner zeigt und keine Wirtspfade herausgibt.
"""

import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from releaser.browse import Mount, MountedSource
from releaser.naming import NamingProfile
from releaser.tagwriter import TagProfile

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from releaser.frontends.web.app import SessionStore, create_app, state_json  # noqa: E402

HAS_FFMPEG = shutil.which("ffmpeg") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg nicht vorhanden")


def encode(target: Path, *args: str) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                    *args, str(target), "-y"], check=True)
    return target


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """Ein eingehängter Ordner - und einer daneben, der es nicht ist."""
    release = tmp_path / "eingang" / "Artist-Album-2026-GRP"
    for no in (1, 2):
        encode(release / f"0{no}-x.mp3", "-c:a", "libmp3lame",
               "-metadata", f"title=Titel {no}", "-metadata", "artist=Der Artist",
               "-metadata", "album=Das Album", "-metadata", f"track={no}/2",
               "-metadata", "date=2026", "-metadata", "genre=Electronic")
    (tmp_path / "geheim").mkdir()
    (tmp_path / "geheim" / "passwoerter.txt").write_text("geheim")

    templates = tmp_path / "vorlagen"
    templates.mkdir()
    (templates / "vorlage.skl").write_bytes(
        ("|#Release            |\n|#Artist             |\n"
         "|#Album              |\n|#N #Trk             |\n").encode("cp437"))
    return tmp_path


@pytest.fixture
def client(tree: Path) -> TestClient:
    from releaser.service import naming_from_config

    app = create_app(
        MountedSource([Mount("eingang", tree / "eingang")]),
        # dieselbe Voreinstellung wie beim echten Start
        naming=naming_from_config(group="GRP"),
        tags=TagProfile(),
        templates_dir=tree / "vorlagen",
    )
    return TestClient(app)


def load_release(client: TestClient) -> dict:
    client.post("/api/browse", json={"path": "eingang"})
    return client.post("/api/load",
                       json={"path": "eingang/Artist-Album-2026-GRP"}).json()


# ================================================================== Auskunft


def test_index_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "mp3releaser" in response.text


def test_index_is_revalidated_after_an_update(client):
    """Sonst zeigt der Browser nach einem Update noch die alte Seite."""
    assert client.get("/").headers["cache-control"] == "no-cache"


def test_info_names_the_scope(client):
    info = client.get("/api/info").json()
    assert info["mounts"]["scope"] == "nur was eingehängt wurde"
    assert [m["name"] for m in info["mounts"]["mounts"]] == ["eingang"]
    assert info["templates"] == ["vorlage.skl"]


def test_metrics_are_reachable_over_http(client):
    payload = client.get("/api/metrics").json()
    assert "variant" in payload and "total_bytes" in payload


# ================================================================== Auswahl


@needs_ffmpeg
def test_roots_show_only_the_mounts(client):
    state = client.get("/api/state").json()
    assert [e["name"] for e in state["entries"]] == ["eingang"]


@needs_ffmpeg
def test_browsing_returns_virtual_paths_only(client):
    state = client.post("/api/browse", json={"path": "eingang"}).json()
    paths = [e["path"] for e in state["entries"]]
    assert paths == ["eingang/Artist-Album-2026-GRP"]
    assert not any(p.startswith("/") for p in paths)


@needs_ffmpeg
def test_serialised_state_contains_no_host_paths(client, tree):
    state = load_release(client)
    text = str(state)
    assert str(tree) not in text
    assert "/tmp/" not in text.replace("/tmp/", "", 0) or str(tree) not in text


@pytest.mark.parametrize("attempt", [
    "eingang/../geheim", "../geheim", "/etc/passwd", "geheim",
])
def test_paths_outside_the_mount_are_refused(client, attempt):
    response = client.post("/api/browse", json={"path": attempt})
    state = response.json()
    assert state["entries"] == [] or state["current_path"] != attempt
    assert any(m["level"] == "error" for m in state["messages"])


def test_loading_outside_the_mount_is_refused(client):
    state = client.post("/api/load", json={"path": "../geheim"}).json()
    assert state["loaded"] is False
    assert any(m["level"] == "error" for m in state["messages"])


# ==================================================================== Ablauf


@needs_ffmpeg
def test_load_delivers_fields_with_width_and_origin(client):
    client.post("/api/template", json={"name": "vorlage.skl"})
    state = load_release(client)

    assert state["loaded"] is True
    fields = {f["name"]: f for group in state["groups"] for f in group["fields"]}
    assert fields["artist"]["value"] == "Der Artist"
    assert fields["artist"]["origin"] == "aus den Tags"
    assert fields["artist"]["width"] is not None
    assert [g["title"] for g in state["groups"]][-1] == "nicht verwendet"


@needs_ffmpeg
def test_release_date_is_today_in_the_web_form(client):
    from datetime import date

    state = load_release(client)
    fields = {f["name"]: f for group in state["groups"] for f in group["fields"]}
    assert fields["release_date"]["value"] == date.today().strftime("%Y-%m-%d")
    assert fields["release_date"]["origin"] == "aus der Systemzeit"


@needs_ffmpeg
def test_editing_a_field_reaches_the_model(client):
    load_release(client)
    state = client.post("/api/field",
                        json={"name": "artist", "value": "Von Hand"}).json()
    fields = {f["name"]: f for group in state["groups"] for f in group["fields"]}
    assert fields["artist"]["value"] == "Von Hand"
    assert fields["artist"]["origin"] == "von Hand"


@needs_ffmpeg
def test_invalid_number_is_reported_not_stored(client):
    load_release(client)
    state = client.post("/api/field",
                        json={"name": "year", "value": "zweitausend"}).json()
    fields = {f["name"]: f for group in state["groups"] for f in group["fields"]}
    assert fields["year"]["value"] == "2026"
    assert any(m["level"] == "error" for m in state["messages"])


@needs_ffmpeg
def test_rename_needs_a_preview_before_it_may_run(client, tree):
    load_release(client)
    state = client.get("/api/state").json()
    assert state["enabled"]["apply_rename"] is False

    plan = client.post("/api/plan/rename", json={}).json()
    assert plan["plan"]["changes"] > 0 and plan["plan"]["safe"] is True
    assert plan["enabled"]["apply_rename"] is True
    assert (tree / "eingang" / "Artist-Album-2026-GRP").is_dir()   # noch nichts

    after = client.post("/api/apply/rename", json={}).json()
    # Voreinstellung: Ordner kapitalisiert
    assert after["current_path"] == "eingang/Der_Artist-Das_Album-2026-GRP"
    assert (tree / "eingang" / "Der_Artist-Das_Album-2026-GRP").is_dir()


@needs_ffmpeg
def test_produce_makes_the_release_in_one_request(client, tree):
    """Der Knopf "Release erstellen": Tags, Umbenennen, Begleitdateien."""
    client.post("/api/template", json={"name": "vorlage.skl"})
    state = load_release(client)
    assert state["enabled"]["produce"] is True

    state = client.post("/api/produce", json={}).json()
    assert state["done"] and state["done"][-1].startswith("Erzeugt:")
    target = tree / "eingang" / "Der_Artist-Das_Album-2026-GRP"
    assert target.is_dir()
    assert sorted(p.suffix for p in target.iterdir()) == [
        ".m3u", ".mp3", ".mp3", ".nfo", ".sfv"]
    assert state["current_path"] == "eingang/Der_Artist-Das_Album-2026-GRP"


@needs_ffmpeg
def test_produce_undo_removes_the_created_files_too(client, tree, tmp_path,
                                                    monkeypatch):
    """Erst die erzeugten Dateien, dann Umbenennung und Tags - mit Pfaden,
    wie die Auswahl sie nennt, nicht wie sie auf dem Server liegen."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    client.post("/api/template", json={"name": "vorlage.skl"})
    load_release(client)
    state = client.post("/api/produce", json={}).json()
    assert state["undo_hint"] == ("erst die erzeugten Dateien, dann die "
                                  "Umbenennung, dann die Tags")

    entries = client.get("/api/undo").json()["entries"]
    assert [e["kind"] for e in entries] == ["tags", "rename", "created"]
    detail = entries[-1]["detail"].splitlines()
    assert detail[0] == "  in eingang/Der_Artist-Das_Album-2026-GRP:"
    assert sorted(line.strip().rsplit(".", 1)[1] for line in detail[1:]) == \
        ["m3u", "nfo", "sfv"]
    assert str(tree) not in entries[-1]["detail"]  # kein Serverpfad
    assert entries[0]["detail"] == ""              # nur der, der dran ist

    state = client.post("/api/undo", json={"force": False}).json()
    target = tree / "eingang" / "Der_Artist-Das_Album-2026-GRP"
    assert sorted(p.suffix for p in target.iterdir()) == [".mp3", ".mp3"]
    assert state["messages"][-1]["text"] == (
        "3 erzeugte Datei(en) entfernt aus eingang/Der_Artist-Das_Album-2026-GRP.")
    assert state["loaded"] is True
    assert state["selected_path"] == "eingang/Der_Artist-Das_Album-2026-GRP"

    client.post("/api/undo", json={"force": False})
    client.post("/api/undo", json={"force": False})
    original = tree / "eingang" / "Artist-Album-2026-GRP"
    assert sorted(p.name for p in original.iterdir()) == ["01-x.mp3", "02-x.mp3"]
    assert client.get("/api/undo").json()["entries"] == []


@needs_ffmpeg
def test_produce_reports_why_nothing_happened(client, tree):
    client.post("/api/template", json={"name": "vorlage.skl"})
    load_release(client)
    client.post("/api/pattern", json={"which": "file", "value": "#Album"})
    state = client.post("/api/produce", json={}).json()
    assert state["done"] is None
    assert any("Nichts geändert" in m["text"] for m in state["messages"])
    assert (tree / "eingang" / "Artist-Album-2026-GRP").is_dir()


@needs_ffmpeg
def test_tag_plan_and_apply(client):
    load_release(client)
    client.post("/api/field", json={"name": "genre", "value": "drum and bass"})

    plan = client.post("/api/plan/tags", json={}).json()
    assert plan["plan"]["changes"] > 0
    assert "genre" in plan["plan"]["text"]

    after = client.post("/api/apply/tags", json={}).json()
    assert after["enabled"]["apply_tags"] is False


@needs_ffmpeg
def test_build_needs_a_template(client):
    load_release(client)
    state = client.post("/api/build", json={}).json()
    assert state["created"] == []
    assert any(m["level"] == "error" for m in state["messages"])


@needs_ffmpeg
def test_build_creates_the_files(client, tree):
    client.post("/api/template", json={"name": "vorlage.skl"})
    load_release(client)

    state = client.post("/api/build", json={}).json()
    assert sorted(Path(n).suffix for n in state["created"]) == [
        ".m3u", ".nfo", ".sfv"]
    release = tree / "eingang" / "Artist-Album-2026-GRP"
    assert (release / "00-artist-album-2026-grp.sfv").is_file()


# ================================================================= Vorlagen


def test_template_names_may_not_contain_paths(client):
    for attempt in ("../geheim.skl", "/etc/passwd", ".versteckt"):
        response = client.post("/api/template", json={"name": attempt})
        assert response.status_code in (400, 404), attempt


def test_unknown_template_is_reported(client):
    assert client.post("/api/template",
                       json={"name": "gibtsnicht.skl"}).status_code == 404


# ================================================================ Sitzungen


@needs_ffmpeg
def test_two_clients_do_not_share_their_state(tree):
    app = create_app(MountedSource([Mount("eingang", tree / "eingang")]))
    first, second = TestClient(app), TestClient(app)

    load_release(first)
    first.post("/api/field", json={"name": "artist", "value": "Nur bei mir"})

    assert second.get("/api/state").json()["loaded"] is False
    assert app.state.store.__len__() == 2


def test_session_can_be_ended(client):
    client.get("/api/state")
    assert client.post("/api/session/end", json={}).json()["dropped"] is True


def test_sessions_expire(tree):
    store = SessionStore(MountedSource([Mount("eingang", tree / "eingang")]),
                         NamingProfile(), TagProfile(), ttl=0.0)
    key, _state = store.get(None)
    assert store.get(key)[0] != key          # abgelaufen, neue Sitzung


def test_session_count_is_capped(tree):
    store = SessionStore(MountedSource([Mount("eingang", tree / "eingang")]),
                         NamingProfile(), TagProfile(), limit=3)
    for _ in range(10):
        store.get(None)
    assert len(store) <= 3


# ============================================================== Meldungen


@needs_ffmpeg
def test_messages_are_delivered_once(client):
    load_release(client)
    first = client.get("/api/state").json()
    second = client.get("/api/state").json()
    assert second["messages"] == []
    assert isinstance(first["messages"], list)


def test_state_json_has_everything_the_page_draws(tree):
    from releaser.uistate import AppState

    state = AppState(source=MountedSource([Mount("eingang", tree / "eingang")]))
    state.show_roots()
    payload = state_json(state)
    for key in ("loaded", "entries", "groups", "status", "messages",
                "enabled", "overflows", "uncertain"):
        assert key in payload, key


# =================================================== Namen über die API


@needs_ffmpeg
def test_state_carries_the_name_preview(client):
    state = load_release(client)
    names = state["names"]

    assert names["directory"][0] == "Artist-Album-2026-GRP"
    assert names["directory"][1].startswith("Der_Artist")      # kapitalisiert
    assert len(names["files"]) == 2
    assert all(new.islower() for _old, new in names["files"])
    assert all(name.startswith("00-") for name in names["companions"])


@needs_ffmpeg
def test_patterns_can_be_changed_over_http(client):
    load_release(client)
    state = client.post("/api/pattern",
                        json={"which": "file", "value": "#N-#Trk"}).json()
    assert state["names"]["file_pattern"] == "#N-#Trk"
    assert state["names"]["files"][0][1].startswith("01-titel")


def test_info_offers_the_letter_cases(client):
    """Die Auswahl bekommt Werte für den Server und Namen für den Menschen."""
    cases = client.get("/api/info").json()["cases"]
    assert list(cases) == ["unchanged", "lower", "upper", "capitalize"]
    assert cases["unchanged"] == "wie eingegeben"


@needs_ffmpeg
def test_letter_case_can_be_chosen_over_http(client):
    """Bis 0.25.2 fehlte die Auswahl in der Weboberfläche - Verzeichnis und
    Dateien blieben bei der Voreinstellung."""
    state = load_release(client)
    assert state["names"]["case_dir"] == "capitalize"     # Voreinstellung
    assert state["names"]["case_file"] == "lower"

    state = client.post("/api/pattern",
                        json={"which": "case_dir", "value": "upper"}).json()
    assert state["names"]["case_dir"] == "upper"
    # Gruppe wie eingegeben, alles davor gross
    assert state["names"]["directory"][1] == "DER_ARTIST-DAS_ALBUM-2026-GRP"

    state = client.post("/api/pattern",
                        json={"which": "case_file", "value": "unchanged"}).json()
    assert state["names"]["case_file"] == "unchanged"
    assert state["names"]["files"][0][1] == "01-Der_Artist-Titel_1.mp3"

    state = client.post("/api/pattern",
                        json={"which": "case_dir", "value": "laut"}).json()
    assert state["names"]["case_dir"] == "upper"          # unverändert
    assert any(m["level"] == "error" for m in state["messages"])


@needs_ffmpeg
def test_companion_prefix_can_be_switched_over_http(client):
    load_release(client)
    state = client.post("/api/pattern",
                        json={"which": "companion_prefix", "value": ""}).json()
    assert state["names"]["companion_prefix"] == ""
    assert not any(n.startswith("00-") for n in state["names"]["companions"])
    state = client.post("/api/pattern",
                        json={"which": "companion_prefix", "value": "00-"}).json()
    assert all(n.startswith("00-") for n in state["names"]["companions"])


# ===================================================== Einstellungsdatei


def settings_client(tree: Path, target: Path, config=None) -> TestClient:
    from releaser.service import naming_from_config

    # wie beim echten Start: die Gruppe aus der Konfiguration, sonst GRP
    app = create_app(MountedSource([Mount("eingang", tree / "eingang")]),
                     naming=naming_from_config(
                         config, group=None if config else "GRP"),
                     templates_dir=tree / "vorlagen",
                     config=config, settings_file=target)
    return TestClient(app)


def test_saving_is_off_without_a_settings_file(client):
    assert client.get("/api/info").json()["settings"] == {
        "enabled": False, "exists": False, "writable": False}
    response = client.post("/api/settings", json={})
    assert response.status_code == 409
    assert "RELEASER_SETTINGS" in response.json()["detail"]


@needs_ffmpeg
def test_saved_settings_apply_to_every_new_session(tree, tmp_path):
    """„Als Standard“ schreibt in die eigene Datei; jede neue Sitzung bekommt
    die Werte, eine laufende behält ihren Stand."""
    from releaser.config import load

    target = tmp_path / "settings" / "settings.toml"
    target.parent.mkdir()
    first = settings_client(tree, target)
    other = TestClient(first.app)
    other.get("/api/state")                              # läuft schon
    info = first.get("/api/info").json()["settings"]
    assert info == {"enabled": True, "exists": False, "writable": True}

    load_release(first)
    first.post("/api/template", json={"name": "vorlage.skl"})
    first.post("/api/pattern", json={"which": "case_dir", "value": "upper"})
    first.post("/api/pattern", json={"which": "group", "value": "GrP"})
    first.post("/api/browse", json={"path": "eingang"})
    saved = first.post("/api/settings", json={}).json()
    assert "GROSS" in saved["summary"] and "eingang" in saved["summary"]
    # Wie überall: kein Pfad des Systems geht an den Browser
    assert str(tmp_path) not in str(saved)
    assert str(tmp_path) not in str(first.get("/api/info").json())

    config = load(target)
    assert config.naming["case_dir"] == "upper"
    assert config.naming["group"] == "GrP"
    assert config.build["template"] == "vorlage.skl"     # nur der Name
    assert config.web["start"] == "eingang"

    fresh = TestClient(first.app).get("/api/state").json()
    assert fresh["names"]["case_dir"] == "upper"
    assert fresh["names"]["group"] == "GrP"
    assert fresh["template"] == "vorlage.skl"
    assert fresh["current_path"] == "eingang"
    running = other.get("/api/state").json()
    assert running["names"]["case_dir"] == "capitalize"


@needs_ffmpeg
def test_saved_settings_survive_a_restart(tree, tmp_path, monkeypatch):
    """Nach einem Neustart liest der Dienst die Datei über der Konfiguration."""
    from releaser.config import load

    config_home = tmp_path / "config"
    (config_home / "mp3releaser").mkdir(parents=True)
    (config_home / "mp3releaser" / "config.toml").write_text(
        '[naming]\ngroup = "VOM_BETREIBER"\ncase_file = "upper"\n',
        encoding="utf-8")
    target = tmp_path / "settings.toml"
    target.write_text('[naming]\ncase_dir = "lower"\ngroup = "GrP"\n'
                      '[web]\nstart = "eingang"\n', encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    monkeypatch.setenv("RELEASER_SETTINGS", str(target))
    monkeypatch.chdir(tmp_path)

    config = load()
    client = settings_client(tree, target, config)
    state = client.get("/api/state").json()
    assert state["names"]["group"] == "GrP"              # Einstellung gewinnt
    assert state["names"]["case_dir"] == "lower"
    assert state["names"]["case_file"] == "upper"        # aus der Konfiguration
    assert state["current_path"] == "eingang"


def test_saving_keeps_what_else_is_in_the_settings_file(tree, tmp_path):
    from releaser.config import load

    target = tmp_path / "settings.toml"
    target.write_text('[tags]\ncase = "lower"\n', encoding="utf-8")
    client = settings_client(tree, target)
    client.get("/api/state")
    assert client.post("/api/settings", json={}).status_code == 200
    config = load(target)
    assert config.tags == {"case": "lower"}
    assert "start" not in config.web                     # an der Wurzel


def test_a_broken_settings_file_is_not_overwritten(tree, tmp_path):
    target = tmp_path / "settings.toml"
    target.write_text("[naming\n", encoding="utf-8")
    client = settings_client(tree, target)
    client.get("/api/state")
    response = client.post("/api/settings", json={})
    assert response.status_code == 409
    assert str(tmp_path) not in response.json()["detail"]
    assert target.read_text(encoding="utf-8") == "[naming\n"


def test_an_unwritable_settings_place_is_reported(tree, tmp_path):
    """Kann nicht geschrieben werden - etwa weil das Volume fehlt -, sagt die
    Oberfläche das, statt mit einem Serverfehler ohne Grund zu enden."""
    blocker = tmp_path / "kein-ordner"
    blocker.write_text("", encoding="utf-8")       # eine Datei, kein Ordner
    client = settings_client(tree, blocker / "settings.toml")
    assert client.get("/api/info").json()["settings"]["writable"] is False
    client.get("/api/state")
    response = client.post("/api/settings", json={})
    assert response.status_code == 500
    assert "Volume" in response.json()["detail"]
    assert str(tmp_path) not in response.json()["detail"]


@needs_ffmpeg
def test_directory_name_can_be_set_by_hand_over_http(client):
    load_release(client)
    state = client.post("/api/pattern",
                        json={"which": "dirname", "value": "Eigener Name"}).json()
    assert state["names"]["directory"][1] == "Eigener_Name"


@needs_ffmpeg
def test_a_hash_in_a_manual_name_is_refused_over_http(client):
    load_release(client)
    state = client.post("/api/pattern",
                        json={"which": "dirname", "value": "Mit #Artist"}).json()
    assert any(m["level"] == "error" for m in state["messages"])


@needs_ffmpeg
def test_state_carries_editable_file_rows(client):
    names = load_release(client)["names"]
    assert len(names["rows"]) == 2
    row = names["rows"][0]
    assert row["index"] == 0 and row["suffix"] == ".mp3"
    assert row["manual"] is False
    assert names["files"][0][1] == row["new"]


@needs_ffmpeg
def test_file_name_can_be_set_by_hand_over_http(client, tree):
    load_release(client)
    state = client.post("/api/filename",
                        json={"index": 0,
                              "value": "01-los_maranones_i_-_nattern_narren"}).json()
    row = state["names"]["rows"][0]
    assert row["stem"] == "01-los_maranones_i_-_nattern_narren"
    assert row["manual"] is True
    assert state["names"]["files"][0][1] == "01-los_maranones_i_-_nattern_narren.mp3"

    assert client.post("/api/plan/rename", json={}).json()["plan"]["safe"] is True
    client.post("/api/apply/rename", json={})
    renamed = [p.name for p in (tree / "eingang").rglob("*.mp3")]
    assert "01-los_maranones_i_-_nattern_narren.mp3" in renamed


@needs_ffmpeg
def test_empty_file_name_over_http_returns_to_the_pattern(client):
    load_release(client)
    client.post("/api/filename", json={"index": 1, "value": "Fest"})
    state = client.post("/api/filename", json={"index": 1, "value": ""}).json()
    row = state["names"]["rows"][1]
    assert row["manual"] is False and row["stem"] == row["pattern"]


@needs_ffmpeg
def test_file_name_for_an_unknown_position_over_http(client):
    load_release(client)
    response = client.post("/api/filename", json={"index": 7, "value": "x"})
    assert response.status_code == 200
    assert any(m["level"] == "error" for m in response.json()["messages"])


@needs_ffmpeg
def test_format_marker_appears_in_the_preview(client, tree):
    """FLAC-Release bekommt -flac- vor dem Jahr, MP3 nichts."""
    flac = tree / "eingang" / "Flac-Album-2026-GRP"
    encode(flac / "01-x.flac", "-c:a", "flac",
           "-metadata", "title=Titel", "-metadata", "artist=Der Artist",
           "-metadata", "album=Das Album", "-metadata", "DATE=2026")

    client.post("/api/browse", json={"path": "eingang"})
    state = client.post("/api/load",
                        json={"path": "eingang/Flac-Album-2026-GRP"}).json()
    assert "flac" in state["names"]["directory"][1].lower()

    mp3 = load_release(client)
    assert "-flac-" not in mp3["names"]["directory"][1].lower()


def test_unknown_pattern_over_http_is_reported(client):
    state = client.post("/api/pattern",
                        json={"which": "gibtsnicht", "value": "x"}).json()
    assert any(m["level"] == "error" for m in state["messages"])


@needs_ffmpeg
def test_overlong_path_becomes_a_message_not_a_server_error(client):
    """Ein unbehandelter Systemfehler waere im Betrieb ein 500 mit Traceback."""
    response = client.post("/api/browse",
                           json={"path": "eingang/" + "a" * 5000})
    assert response.status_code == 200
    assert any(m["level"] == "error" and "zu lang" in m["text"]
               for m in response.json()["messages"])


# ================================================== NFO-Vorschau


@needs_ffmpeg
def test_nfo_preview_over_http(client):
    client.post("/api/template", json={"name": "vorlage.skl"})
    load_release(client)

    data = client.get("/api/nfo").json()
    assert "Der Artist" in data["text"]
    assert data["lines"] > 1
    assert data["template"] == "vorlage.skl"
    assert data["overflows"] == []


@needs_ffmpeg
def test_nfo_preview_carries_the_shapes_for_the_grid(client, tree):
    """Block- und Rahmenzeichen kommen als Flaechen mit - die Seite malt
    damit dieselbe Geometrie wie der Desktop."""
    (tree / "vorlagen" / "block.skl").write_bytes(
        "\xdb\xdc\xdf\xb1 #Artist          \n\xc8\xcd\xbc\n".encode("latin-1"))
    client.post("/api/template", json={"name": "block.skl"})
    load_release(client)
    data = client.get("/api/nfo").json()
    assert data["cell"] == [8, 16]
    assert set(data["shapes"]) == {"█", "▄", "▀", "▒", "╚", "═", "╝"}
    assert data["shapes"]["█"] == [[0, 0, 8, 16, 1.0]]
    assert data["text"].startswith("█▄▀▒ Der Artist")


@needs_ffmpeg
def test_nfo_preview_follows_an_edit(client):
    client.post("/api/template", json={"name": "vorlage.skl"})
    load_release(client)
    client.post("/api/field", json={"name": "artist", "value": "Ganz Anders"})

    assert "Ganz Anders" in client.get("/api/nfo").json()["text"]


def test_nfo_preview_without_a_template_explains_itself(client):
    data = client.get("/api/nfo").json()
    assert "Keine Vorlage" in data["text"]
    assert data["template"] is None


@needs_ffmpeg
def test_nfo_preview_reports_overflow(client, tree):
    narrow = tree / "vorlagen" / "eng.skl"
    narrow.write_bytes("|#Artist   |\n".encode("cp437"))

    client.post("/api/template", json={"name": "eng.skl"})
    load_release(client)
    client.post("/api/field",
                json={"name": "artist", "value": "Ein viel zu langer Name"})

    assert client.get("/api/nfo").json()["overflows"]


# ======================================== Prüfen und Rückgängig über HTTP


@needs_ffmpeg
def test_check_release_over_http(client):
    load_release(client)
    data = client.get("/api/check?what=release").json()

    assert data["ok"] is True
    assert "Artist-Album-2026-GRP" in data["text"]
    assert any("vorhanden" in i["message"] for i in data["issues"])


def test_check_template_over_http(client):
    client.post("/api/template", json={"name": "vorlage.skl"})
    data = client.get("/api/check?what=template").json()

    assert "vorlage.skl" in data["text"]
    assert isinstance(data["issues"], list)


def test_check_without_anything_loaded_reports_back(client):
    data = client.get("/api/check?what=template").json()
    assert data["text"] == ""
    assert any("Vorlage" in m["text"] for m in data["messages"])


def test_undo_list_is_empty_without_a_journal(client, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert client.get("/api/undo").json()["entries"] == []


@needs_ffmpeg
def test_undo_over_http(client, tree, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    load_release(client)
    client.post("/api/plan/rename", json={})
    client.post("/api/apply/rename", json={})

    renamed = tree / "eingang" / "Der_Artist-Das_Album-2026-GRP"
    assert renamed.is_dir()

    entries = client.get("/api/undo").json()["entries"]
    assert len(entries) == 1

    state = client.post("/api/undo", json={"force": False}).json()
    assert (tree / "eingang" / "Artist-Album-2026-GRP").is_dir()
    assert not renamed.exists()
    # Die Auswahl folgt dem Release an seinen alten Namen - eingelesen
    assert state["loaded"] is True
    assert state["listed_path"] == "eingang"
    assert state["selected_path"] == "eingang/Artist-Album-2026-GRP"


# ============================= Rückgängig gehört der eigenen Sitzung


@needs_ffmpeg
def test_one_user_cannot_undo_another_users_rename(tree):
    """Das Protokoll liegt einmal auf dem Server - Rückgängig nur für das Eigene."""
    from releaser.service import naming_from_config

    app = create_app(MountedSource([Mount("eingang", tree / "eingang")]),
                     naming=naming_from_config(group="GRP"))
    anna, bernd = TestClient(app), TestClient(app)

    load_release(anna)
    anna.post("/api/plan/rename", json={})
    anna.post("/api/apply/rename", json={})
    renamed = tree / "eingang" / "Der_Artist-Das_Album-2026-GRP"
    assert renamed.is_dir()

    # Bernd sieht Annas Lauf nicht ...
    assert bernd.get("/api/undo").json()["entries"] == []
    # ... und kann ihn nicht zurücknehmen
    state = bernd.post("/api/undo", json={"force": False}).json()
    assert any("Nichts" in m["text"] for m in state["messages"])
    assert renamed.is_dir()

    # Anna kann es
    assert len(anna.get("/api/undo").json()["entries"]) == 1
    anna.post("/api/undo", json={"force": False})
    assert (tree / "eingang" / "Artist-Album-2026-GRP").is_dir()


@needs_ffmpeg
def test_one_user_cannot_see_another_users_tag_run(tree):
    from releaser.service import naming_from_config

    app = create_app(MountedSource([Mount("eingang", tree / "eingang")]),
                     naming=naming_from_config(group="GRP"))
    anna, bernd = TestClient(app), TestClient(app)

    load_release(anna)
    anna.post("/api/field", json={"name": "artist", "value": "Von Anna"})
    anna.post("/api/plan/tags", json={})
    anna.post("/api/apply/tags", json={})

    assert len(anna.get("/api/undo").json()["entries"]) == 1
    assert bernd.get("/api/undo").json()["entries"] == []


@needs_ffmpeg
def test_readonly_mount_is_respected_over_http(tree):
    """`:ro` in RELEASER_MOUNTS muss die Oberfläche selbst beachten."""
    app = create_app(MountedSource([Mount("archiv", tree / "eingang",
                                          writable=False)]))
    client = TestClient(app)
    client.post("/api/browse", json={"path": "archiv"})
    client.post("/api/load", json={"path": "archiv/Artist-Album-2026-GRP"})

    plan = client.post("/api/plan/rename", json={}).json()
    assert plan["plan"]["changes"] > 0                 # Vorschau geht
    assert plan["enabled"]["apply_rename"] is False    # Ausführen nicht

    client.post("/api/apply/rename", json={})
    assert (tree / "eingang" / "Artist-Album-2026-GRP").is_dir()
    assert "nur lesend" in client.get("/api/state").json()["status"]


# ------------------------------------------------ Korrekturen (Fehlerdurchsicht)


@needs_ffmpeg
def test_sessions_get_their_own_build_options(tree):
    """Das Laden einer Vorlage aendert die Optionen - geteilt haette eine
    Sitzung der anderen die Vorlage untergeschoben."""
    from releaser.service import BuildOptions

    store = SessionStore(MountedSource([Mount("eingang", tree / "eingang")]),
                         NamingProfile(), TagProfile(),
                         build_options=BuildOptions(audio_crc=True))
    _, first = store.get(None)
    _, second = store.get(None)
    assert first.build_options.audio_crc and second.build_options.audio_crc

    first.load_template(tree / "vorlagen" / "vorlage.skl")
    assert second.build_options.template is None
    assert store.build_options.template is None


@needs_ffmpeg
def test_template_name_with_nul_is_rejected(client):
    response = client.post("/api/template", json={"name": "a\x00b.skl"})
    assert response.status_code == 400


@needs_ffmpeg
def test_undo_list_names_the_kind_of_entry(client):
    load_release(client)
    client.post("/api/plan/tags", json={})
    client.post("/api/apply/tags", json={})
    entries = client.get("/api/undo").json()["entries"]
    assert entries[-1]["kind"] == "tags"
    assert entries[-1]["label"] == "getaggte Dateien"


def test_plan_dialog_shows_the_apply_button_again():
    """Nach "Pruefen" blieb der Ausfuehren-Knopf versteckt - kein Plan liess
    sich mehr ausfuehren, bis die Seite neu geladen wurde."""
    from releaser.frontends.web.app import STATIC

    page = (STATIC / "index.html").read_text(encoding="utf-8")
    show_plan = page.split("function showPlan", 1)[1].split("\n}\n", 1)[0]
    assert "showConfirm(" in show_plan
    assert "if (!payload) return;" in show_plan
    confirm = page.split("function showConfirm", 1)[1].split("\n}\n", 1)[0]
    assert 'style.display = ""' in confirm
    assert 'textContent = "Abbrechen"' in confirm


def test_result_dialog_offers_ok_instead_of_cancel():
    """Nach "Release erstellen" stand im Ergebnisfenster nur "Abbrechen" -
    obwohl nichts mehr abzubrechen war. Meldungen zeigen jetzt einen Knopf
    "OK", und jede Meldung geht ueber showInfo."""
    from releaser.frontends.web.app import STATIC

    page = (STATIC / "index.html").read_text(encoding="utf-8")
    info = page.split("function showInfo", 1)[1].split("\n}\n", 1)[0]
    assert 'textContent = "OK"' in info
    assert '.style.display = "none"' in info
    assert ".focus()" in info
    # Ausser in showInfo blendet niemand "Ausführen" aus und oeffnet selbst
    rest = page.replace(info, "")
    assert '"planApply").style.display = "none"' not in rest
    assert rest.count(".showModal()") == 1          # nur showConfirm
    for title in ("Release erstellt", "Release geprüft",
                  "Als Standard gespeichert"):
        assert title in page
    produce = page.split('getElementById("produce").onclick', 1)[1] \
        .split("\n});\n", 1)[0]
    assert "showInfo(" in produce


# ========================================================== Ausgabeordner


def output_client(tree: Path, target: "Path | None" = None,
                  config=None) -> TestClient:
    from releaser.service import naming_from_config

    (tree / "ausgang").mkdir(exist_ok=True)
    (tree / "archiv").mkdir(exist_ok=True)
    app = create_app(MountedSource([Mount("eingang", tree / "eingang"),
                                    Mount("ausgang", tree / "ausgang"),
                                    Mount("archiv", tree / "archiv", False)]),
                     naming=naming_from_config(group="GRP"),
                     templates_dir=tree / "vorlagen",
                     config=config, settings_file=target)
    return TestClient(app)


@needs_ffmpeg
def test_produce_moves_the_release_to_the_output_folder(tree):
    client = output_client(tree)
    client.post("/api/template", json={"name": "vorlage.skl"})
    state = client.post("/api/pattern",
                        json={"which": "output", "value": "ausgang"}).json()
    assert state["names"]["output"] == "ausgang"
    load_release(client)

    state = client.post("/api/produce", json={}).json()
    assert state["done"][-1] == \
        "Verschoben nach: ausgang/Der_Artist-Das_Album-2026-GRP"
    assert (tree / "ausgang" / "Der_Artist-Das_Album-2026-GRP").is_dir()
    assert list((tree / "eingang").iterdir()) == []
    # die Auswahl links zeigt den leeren Eingang, nicht das alte Release
    assert state["entries"] == []
    assert str(tree) not in str(state)


def test_output_folder_must_be_writable_and_mounted(tree):
    client = output_client(tree)
    for value in ("archiv", "geheim", "/etc", "eingang/../../geheim"):
        state = client.post("/api/pattern",
                            json={"which": "output", "value": value}).json()
        assert state["names"]["output"] == "", value
        assert any(m["level"] == "error" for m in state["messages"]), value


def test_output_here_takes_the_folder_shown_on_the_left(tree):
    client = output_client(tree)
    state = client.post("/api/pattern", json={"which": "output_here"}).json()
    assert state["names"]["output"] == ""                # an der Wurzel
    assert any("Erst links" in m["text"] for m in state["messages"])
    client.post("/api/browse", json={"path": "ausgang"})
    state = client.post("/api/pattern", json={"which": "output_here"}).json()
    assert state["names"]["output"] == "ausgang"


def test_saved_output_folder_is_the_real_path(tree, tmp_path):
    """Gespeichert wird der echte Pfad - die Kommandozeile im selben
    Container liest dieselbe Datei und kennt "ausgang" nicht. An den
    Browser geht er trotzdem nicht."""
    from releaser.config import load

    target = tmp_path / "settings.toml"
    client = output_client(tree, target)
    client.post("/api/pattern", json={"which": "output", "value": "ausgang"})
    saved = client.post("/api/settings", json={}).json()
    assert "Ausgabeordner        ausgang" in saved["summary"]
    assert str(tree) not in str(saved)
    config = load(target)
    assert config.build["output_dir"] == str((tree / "ausgang").resolve())

    # Neustart mit der gespeicherten Datei: jede Sitzung hat ihn gleich
    fresh = output_client(tree, target, load(target))
    assert fresh.get("/api/state").json()["names"]["output"] == "ausgang"


@needs_ffmpeg
def test_messages_never_carry_a_host_path(client, tree):
    """"Ziel existiert bereits: /data/eingang/…" und Systemfehler kannten nur
    echte Pfade und gingen so an den Browser. Jetzt maskiert der Dienst sie
    an der Ausgangstuer."""
    (tree / "eingang" / "Der_Artist-Das_Album-2026-GRP").mkdir()
    load_release(client)
    client.post("/api/template", json={"name": "vorlage.skl"})
    response = client.post("/api/produce", json={})
    assert str(tree) not in response.text
    texts = [m["text"] for m in response.json()["messages"]]
    assert any("Ziel existiert bereits: eingang/Der_Artist-Das_Album-2026-GRP"
               in t for t in texts), texts
    assert int(response.headers["content-length"]) == len(response.content)


def test_mask_only_replaces_whole_mount_paths(tmp_path):
    (tmp_path / "eingang").mkdir()
    (tmp_path / "eingang2").mkdir()
    source = MountedSource([Mount("eingang", tmp_path / "eingang")])
    real = str((tmp_path / "eingang").resolve())
    assert source.mask(f"x {real}/a.mp3 y") == "x eingang/a.mp3 y"
    assert source.mask(f"'{real}'") == "'eingang'"
    assert source.mask(f"{real}2/a") == f"{real}2/a"


@needs_ffmpeg
def test_reopening_the_page_follows_what_happened_on_disk(client, tree):
    """Die Sitzung ueberlebt das Schliessen der Seite. Beim Wiederoeffnen
    zeigte die Liste noch Ordner, die es nicht mehr gab, und die Wurzel war
    nicht mehr erreichbar."""
    client.post("/api/browse", json={"path": "eingang/Artist-Album-2026-GRP"})
    release = tree / "eingang" / "Artist-Album-2026-GRP"
    release.rename(tree / "eingang" / "Anders")

    state = client.get("/api/state").json()
    assert state["listed_path"] == "eingang"
    assert [e["name"] for e in state["entries"]] == ["Anders"]
    assert any("gibt es nicht mehr" in m["text"] for m in state["messages"])
    state = client.post("/api/browse", json={"path": None}).json()
    assert state["listed_path"] is None
    assert [e["name"] for e in state["entries"]] == ["eingang"]


def test_info_names_the_running_version(client):
    """Nach einem Neubau des Containers die erste Frage: welche Fassung
    laeuft? Die Seite zeigt sie in der Kopfzeile."""
    import releaser

    assert client.get("/api/info").json()["version"] == releaser.__version__


def test_page_has_a_root_button_and_refreshes_on_return():
    from releaser.frontends.web.app import STATIC

    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="root"' in page
    root = page.split('getElementById("root").onclick', 1)[1].split(";", 1)[0]
    assert '"/api/browse", { path: null }' in root
    assert '"visibilitychange"' in page and '"pageshow"' in page
    assert 'id="version"' in page


def test_a_rejected_value_does_not_stay_in_its_field():
    """"archiv" (nur lesend) wurde als Ausgabeordner abgelehnt, blieb aber
    im Feld stehen, als waere es eingestellt - render() laesst Felder mit
    Cursor in Ruhe, und nach Enter steht der Cursor noch darin."""
    from releaser.frontends.web.app import STATIC

    page = (STATIC / "index.html").read_text(encoding="utf-8")
    handler = page.split('document.getElementById(id).onchange', 1)[1] \
        .split("\n}\n", 1)[0]
    assert "event.target.value = ACCEPTED[id](state.names)" in handler
    for field in ("p-dir", "p-file", "p-group", "p-dirname", "p-case-dir",
                  "p-case-file", "p-output"):
        assert f'"{field}": names =>' in page, field


# ======================= Anfragen einer Sitzung nacheinander (Fund der Durchsicht)


def _overlap_probe(monkeypatch):
    """Ersetzt "Release erstellen" durch einen Lauf, der Überschneidungen zählt."""
    import threading

    from releaser.uistate import AppState

    seen = {"now": 0, "most": 0}
    lock = threading.Lock()

    def slow_produce(self):
        with lock:
            seen["now"] += 1
            seen["most"] = max(seen["most"], seen["now"])
        time.sleep(0.3)
        with lock:
            seen["now"] -= 1
        return ["fertig"]

    monkeypatch.setattr(AppState, "produce", slow_produce)
    return seen


def _at_once(*calls) -> None:
    import threading

    threads = [threading.Thread(target=call) for call in calls]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


def test_one_session_runs_one_request_at_a_time(client, monkeypatch):
    """Ein Doppelklick auf „Release erstellen“ startete zwei Läufe zugleich."""
    seen = _overlap_probe(monkeypatch)
    client.get("/api/state")                       # Sitzung anlegen
    produce = lambda: client.post("/api/produce", json={})  # noqa: E731
    _at_once(produce, produce)
    assert seen["most"] == 1


def test_different_sessions_still_run_side_by_side(tree, monkeypatch):
    from releaser.service import naming_from_config

    seen = _overlap_probe(monkeypatch)
    app = create_app(MountedSource([Mount("eingang", tree / "eingang")]),
                     naming=naming_from_config(group="GRP"))
    anna, bernd = TestClient(app), TestClient(app)
    anna.get("/api/state")
    bernd.get("/api/state")
    _at_once(lambda: anna.post("/api/produce", json={}),
             lambda: bernd.post("/api/produce", json={}))
    assert seen["most"] == 2


# ------------------------------------------------------- Sonderfaelle der Namen


def test_names_in_an_old_encoding_do_not_break_the_page(client, tree):
    """Ein Ordner mit einem Latin-1-Namen endete in "Internal Server Error"."""
    import os

    folder = os.fsencode(tree / "eingang") + b"/F\xfcr Elise"
    try:
        os.mkdir(folder)
    except OSError:
        pytest.skip("Dateisystem erlaubt nur UTF-8-Namen")
    source = encode(tree / "x.mp3", "-c:a", "libmp3lame")
    os.rename(source, folder + b"/01 - M\xfcller.mp3")

    data = client.post("/api/browse", json={"path": "eingang"}).json()
    entry = next(e for e in data["entries"] if e["name"] == "Für Elise")
    data = client.post("/api/browse", json={"path": entry["path"]}).json()
    assert data["listed_label"] == "eingang/Für Elise"
    assert [e["name"] for e in data["entries"]] == ["01 - Müller.mp3"]

    data = client.post("/api/load", json={"path": entry["path"]}).json()
    assert data["loaded"] is True
    assert data["names"]["rows"][0]["old"] == "01 - Müller.mp3"
    assert client.post("/api/plan/rename", json={}).status_code == 200


def test_fields_say_how_they_are_counted(client):
    client.post("/api/template", json={"name": "vorlage.skl"})
    fields = {f["name"]: f for g in load_release(client)["groups"]
              for f in g["fields"]}
    assert fields["artist"]["umlauts"] is True
    assert fields["url"]["umlauts"] is False
    assert fields["notes"]["wraps"] is True and fields["artist"]["wraps"] is False


# ------------------------------------ ↶ nach Pause, Neustart und Neubau


def _browser_cookie(client) -> dict:
    return {"releaser_browser": client.cookies["releaser_browser"]}


@needs_ffmpeg
def test_undo_survives_a_restart(tree):
    """Eine Sitzung lebt im Arbeitsspeicher. Nach einem Neustart hiess es
    "Nichts rueckgaengig zu machen", obwohl alles im Protokoll stand."""
    from releaser.service import naming_from_config

    def service():
        return create_app(MountedSource([Mount("eingang", tree / "eingang")]),
                          naming=naming_from_config(group="GRP"))

    before = sorted(p.name for p in (tree / "eingang").rglob("*"))
    anna = TestClient(service())
    load_release(anna)
    done = anna.post("/api/produce", json={}).json()["done"]
    assert done and sorted(
        p.name for p in (tree / "eingang").rglob("*")) != before

    restarted = service()
    bernd = TestClient(restarted)
    assert bernd.get("/").status_code == 200
    assert bernd.get("/api/undo").json()["entries"] == []

    again = TestClient(restarted, cookies=_browser_cookie(anna))
    entries = again.get("/api/undo").json()["entries"]
    assert entries
    for entry in reversed(entries):
        again.post("/api/undo", json={"entry": entry["id"]})
    assert again.get("/api/undo").json()["entries"] == []
    assert sorted(p.name for p in (tree / "eingang").rglob("*")) == before
    # Eingelesen war hier nichts, und dabei bleibt es: Nach dem letzten
    # Schritt stand der ganze Eingang als ein Release da
    state = again.get("/api/state").json()
    assert (state["loaded"], state["current_path"]) == (False, "eingang")


@needs_ffmpeg
def test_undo_survives_the_end_of_the_session(tree):
    from releaser.service import naming_from_config

    app = create_app(MountedSource([Mount("eingang", tree / "eingang")]),
                     naming=naming_from_config(group="GRP"))
    client = TestClient(app)
    load_release(client)
    client.post("/api/plan/rename", json={})
    client.post("/api/apply/rename", json={})
    app.state.store.ttl = -1.0                       # eine Stunde Pause
    assert client.get("/api/state").json()["loaded"] is False
    app.state.store.ttl = 3600.0
    assert len(client.get("/api/undo").json()["entries"]) == 1


def test_the_browser_cookie(client):
    """Schon mit der Seite selbst, langlebig, fuer Skripte unsichtbar - und
    im Protokoll steht nur der Fingerabdruck."""
    header = client.get("/").headers["set-cookie"]
    assert header.startswith("releaser_browser=")
    for part in ("HttpOnly", "SameSite=lax", "Max-Age=31536000", "Path=/"):
        assert part in header
    token = client.cookies["releaser_browser"]
    # danach nur noch beim Aufruf der Seite, mit derselben Kennung
    assert "releaser_browser" not in client.get(
        "/api/state").headers.get("set-cookie", "")
    client.get("/")
    assert client.cookies["releaser_browser"] == token


@pytest.mark.parametrize("value", ["", "kurz", "x" * 33, "a" * 31 + "!",
                                   '"' + "a" * 28 + '\\012"'])
def test_a_made_up_browser_cookie_is_replaced(tree, value):
    app = create_app(MountedSource([Mount("eingang", tree / "eingang")]))
    answer = TestClient(app).get(
        "/api/info", headers={"cookie": f"releaser_browser={value}"})
    assert answer.status_code == 200
    fresh = answer.headers["set-cookie"].split(";")[0].split("=", 1)[1]
    assert len(fresh) == 32 and fresh != value


@needs_ffmpeg
def test_the_journal_does_not_contain_the_token(client):
    from releaser import undo

    load_release(client)
    client.post("/api/plan/rename", json={})
    client.post("/api/apply/rename", json={})
    text = undo.journal_path().read_text(encoding="utf-8")
    assert client.cookies["releaser_browser"] not in text
    assert undo.owner_of(client.cookies["releaser_browser"]) in text


def test_foreign_cookies_do_not_hide_the_session():
    """Unter "localhost" teilen sich alle Dienste die Cookies. Eines, das
    Pythons SimpleCookie nicht mag, und die Sperre je Sitzung fiel aus."""
    from releaser.frontends.web.app import COOKIE, _cookie

    scope = {"headers": [(b"cookie",
                          b'{"a":1}=x; b[c]=2; releaser_session=abc')]}
    assert _cookie(scope, COOKIE) == "abc"
    assert _cookie({"headers": []}, COOKIE) is None


def test_ending_the_session_forgets_the_browser_too(client):
    client.get("/")
    client.get("/api/state")
    client.post("/api/session/end", json={})
    assert "releaser_browser" not in client.cookies
