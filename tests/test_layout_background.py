"""Fork: a fixed artwork behind one layout on one TV, and photos imported from the TV."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path

from test_app_schedule import three_apps  # noqa: F401  (a fixture)
from test_apps_page import site  # noqa: F401  (a fixture)

from art_frames import site as host_site
from art_frames.apps import App
from art_frames.controller import Controller
from art_frames.layouts import Manifest


def layout(tmp_path):
    manifest = Manifest.model_validate({"id": "morning", "name": "Morning", "artwork": True})
    return App("morning", "morning", tmp_path / "layout.json", None, manifest, artwork=True)


def two_artworks(library, image_bytes):
    first = library.add(image_bytes, title="Daily one")
    second = library.add(image_bytes, title="Fixed one", source="upload", source_id="fixed")
    return first, second


def art_title(configs, library, app):
    cfg = configs.load()
    extras = host_site.snapshot(cfg, library, datetime(2026, 12, 4, 8, tzinfo=UTC), app=app)
    return json.loads(extras[host_site.SNAPSHOT_PATH][1]).get("art", {}).get("title")


def test_a_fixed_artwork_replaces_the_daily_one_for_that_layout_only(tmp_path, configs, library, image_bytes):
    app = layout(tmp_path)
    _, fixed = two_artworks(library, image_bytes)
    configs.mutate(lambda raw: raw["site"].update(providers=["art"]))
    library.update(fixed, selected=False, fit="contain", x=.5, y=.5)
    assert art_title(configs, library, app) == "Daily one"
    configs.mutate(lambda raw: raw.update(app_settings={"morning": {"art_id": fixed}}))
    assert art_title(configs, library, app) == "Fixed one"
    cfg = configs.load()
    other = host_site.revision(cfg, library, datetime(2026, 12, 4, 8, tzinfo=UTC), app)
    assert other  # the revision follows the fixed artwork without errors


def test_a_removed_fixed_artwork_falls_back_to_the_daily_one(tmp_path, configs, library, image_bytes):
    app = layout(tmp_path)
    _, fixed = two_artworks(library, image_bytes)
    library.update(fixed, selected=False, fit="contain", x=.5, y=.5)
    configs.mutate(lambda raw: (raw["site"].update(providers=["art"]),
                                raw.update(app_settings={"morning": {"art_id": "00000000-0000-0000-0000-000000000000"}})))
    assert art_title(configs, library, app) == "Daily one"


class PhotoTV:
    def __init__(self, image):
        self.image = image

    def status(self):
        return {"awake": True, "playing": False, "paired": True, "known": True}

    def my_photos(self):
        return ["MY_F0001", "MY_F0002", "OURS"]

    def photo(self, content_id):
        if content_id == "MY_F0002":
            raise ValueError("broken")
        return self.image


def test_tv_photos_skip_our_uploads_and_broken_photos(configs, library, image_bytes):
    controller = Controller(configs, library, tv_factory=lambda _: PhotoTV(image_bytes))
    device = configs.load().tv.identity
    library.set_state("owned_images:" + device, ["OURS"])
    assert controller.tv_photos() == "read"
    photos = library.state("tv_photos")["photos"]
    assert [item["content_id"] for item in photos] == ["MY_F0001"]
    assert (Path(configs.root) / "tv-photos" / f"{photos[0]['file']}.jpg").read_bytes() == image_bytes


def test_the_layout_page_picks_a_background_per_tv(site, image_bytes):  # noqa: F811
    from test_web import auth, csrf

    app, client, _ = site
    library = app.extensions["displays"].get("main").library if "displays" in app.extensions else None
    if library is None:
        from art_frames.library import Library
        library = Library(app.extensions["configs"].root)
    art_id = library.add(image_bytes, title="Cervin au coucher")
    page = client.get("/layouts/morning", headers=auth()).text
    assert 'name="tv.main.art_id"' in page and "Cervin au coucher" in page
    token = re.search(r'name="options" value="([^"]+)"', page).group(1)
    response = client.post("/site/tv-settings", headers=auth(), data={
        "csrf": csrf(client), "manifest": "morning", "options": token, "tvs": ["main"],
        "tv.main.show_calendar": "on", "tv.main.art_id": art_id})
    assert response.status_code == 302
    scope = next(iter(app.extensions["configs"].load().app_settings))
    assert app.extensions["configs"].load().app_settings[scope]["art_id"] == art_id
    assert f'value="{art_id}" selected' in client.get("/layouts/morning", headers=auth()).text


def test_the_connection_test_button_shows_each_result(site, monkeypatch):  # noqa: F811
    from test_web import auth, csrf

    from art_frames import site_service

    app, client, _ = site
    manifest = app.extensions["configs"].root.parent / "sites" / "installed" / "layout.json"
    if not manifest.exists():
        manifest = next((app.extensions["configs"].root.parent / "sites").rglob("layout.json"))
    data = json.loads(manifest.read_text())
    data["check"] = True
    manifest.write_text(json.dumps(data))
    calls = []

    def answer(endpoint, path, context=None):
        calls.append(path)
        return "application/json", json.dumps({"results": [{"name": "Sonarr", "ok": True, "detail": "connected, v4.0"},
                                                            {"name": "Radarr", "ok": False, "detail": "API key refused"}]}).encode()

    monkeypatch.setattr(site_service, "request", answer)
    page = client.get(f"/layouts/{data['id']}", headers=auth()).text
    assert "Test the connections" in page
    done = client.post(f"/layouts/{data['id']}/check", headers=auth(), data={"csrf": csrf(client)}, follow_redirects=True)
    assert calls == ["/__check"]
    assert "Sonarr: connected, v4.0" in done.text and "Radarr: API key refused" in done.text
