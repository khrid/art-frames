"""Fork: the French interface (art_frames/i18n.py, locales/fr)."""

import base64
import json
import re

import pytest

from art_frames import i18n
from art_frames.web import create_app

PASSWORD = "a-long-test-password-not-a-real-secret"


def auth():
    return {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}


def test_every_catalog_file_is_valid_and_each_pattern_compiles():
    for path in sorted((i18n.LOCALES / "fr").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for source, target in data.get("patterns", []):
            names = re.findall(r"\{([a-z]+)(?::n)?\}", source)
            assert len(names) == len(set(names)), (path.name, source)
            assert set(re.findall(r"\{([a-z]+)\}", target)) <= set(names), (path.name, source)
    assert i18n.catalog("fr") is not None


def test_text_nodes_patterns_and_times_are_translated():
    page = i18n.page('<html lang="en"><title>Health · Den · Art Frames</title>'
                     '<p title="Close">Save</p><p>Den is paired.</p><p>7:00 to 10:00 AM</p>'
                     '<textarea>Save</textarea><script>const a = "Save";</script></html>', "fr")
    assert '<html lang="fr">' in page
    assert "Santé · Den · Art Frames" in page
    assert 'title="Fermer"' in page and "<p" in page and ">Enregistrer</p>" in page
    assert "Den est appairée." in page
    assert "07:00 à 10:00" in page
    assert "<textarea>Save</textarea>" in page and 'const a = "Save";' in page


def test_a_short_pattern_never_rewrites_a_whole_sentence():
    found = i18n.catalog("fr")
    sentence = "Art Frames turns Den on later in the evening at some point"
    assert found.text(sentence) == sentence


def test_clock24_handles_ranges_across_noon():
    assert i18n.clock24("11 to 1 PM") == "11:00 à 13:00"
    assert i18n.clock24("12:30 AM") == "00:30"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("ART_FRAMES_LANGUAGE", "fr")
    return create_app(tmp_path, password=PASSWORD, testing=True).test_client()


def test_pages_are_french_by_default_and_english_on_request(client):
    page = client.get("/", headers=auth()).get_data(as_text=True)
    assert 'lang="fr"' in page and "Accueil" in page and "i18n.js" in page
    switched = client.get("/language/en?next=/", headers=auth())
    assert switched.status_code == 302 and switched.headers["Location"].endswith("/")
    page = client.get("/", headers=auth()).get_data(as_text=True)
    assert 'lang="en"' in page and "i18n.js" not in page


def test_the_language_switch_never_redirects_off_site(client):
    assert client.get("/language/fr?next=//evil.example").headers["Location"] == "/"
    assert client.get("/language/xx").status_code == 404


def test_the_catalog_is_served_for_the_browser(client):
    data = client.get("/i18n/fr.json").get_json()
    assert data["exact"]["Save"] == "Enregistrer"


def test_short_patterns_skip_english_sentences_and_sentences_are_split():
    found = i18n.catalog("fr")
    assert found.text("Uploads run in the background.") == "Uploads run in the background."
    assert found.text("Pair Den") == "Appairer Den"
    assert found.text("Each private iCal link is stored securely with this layout. Remove a calendar to stop "
                      "including it.").startswith("Chaque lien iCal privé")
