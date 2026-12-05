"""Fork: theme and season tags, Wikidata paintings and ready-made collections."""

from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest

from art_frames import collections, sources, themes, wikidata
from art_frames.config import Art
from art_frames.library import Library

# --- Tags -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("title, artist, expected", [
    ("Paysage d'hiver à Sion", "", {"landscape", "winter"}),
    ("Winterlandschaft mit Schlittschuhläufern", "", {"landscape", "winter"}),
    ("Still Life with Flowers", "", {"still_life", "flowers"}),
    ("The Great Wave off Kanagawa", "Katsushika Hokusai", {"japanese_prints"}),
    ("Le lac Léman", "Ferdinand Hodler", {"landscape", "swiss"}),
    ("The Adoration of the Magi", "", {"christmas"}),
    ("A Waterfall in a Rocky Landscape", "", {"landscape"}),  # "fall" alone would be autumn
    ("Portrait of a Lady", "", {"portrait"}),
    ("Harbour at Honfleur", "", {"seascape"}),
])
def test_tags_from_title_and_artist(title, artist, expected):
    assert themes.tags_for(title, artist) == expected


def test_tags_from_wikidata_genre_and_subjects():
    assert themes.tags_for("Untitled", "", ["Q191163", "Q1311", "Q5"]) == {"landscape", "winter"}


def test_seasons_and_christmas():
    assert themes.season(date(2026, 12, 5)) == {"winter", "christmas"}
    assert themes.season(date(2027, 1, 6)) == {"winter", "christmas"}
    assert themes.season(date(2027, 1, 7)) == {"winter"}
    assert themes.season(date(2027, 4, 1)) == {"spring"}
    assert themes.season(date(2027, 10, 1)) == {"autumn"}


def test_keep_rules():
    winter, nativity, plain = {"landscape", "winter"}, {"christmas"}, set()
    assert themes.keep(winter, themes=set(), current={"winter"})
    assert not themes.keep(winter, themes=set(), current={"summer"})
    assert not themes.keep(nativity, themes=set(), current={"winter"})
    assert themes.keep(plain, themes=set(), current={"summer"})
    assert themes.keep(winter, themes={"landscape"}, current=None)
    assert not themes.keep(winter, themes={"portrait"}, current=None)
    assert themes.keep(plain, themes={themes.OTHER}, current=None)
    assert not themes.keep({"portrait"}, themes={themes.OTHER}, current=None)


def test_art_settings_keep_known_themes_only():
    art = Art(themes=["landscape", "nope", "landscape", "other"], seasonal=True)
    assert art.themes == ["landscape", "other"]
    assert art.picks() == {"themes": ["landscape", "other"], "seasonal": True, "screen_only": False}


# --- Library --------------------------------------------------------------------------------------

def test_library_tags_new_works_and_keeps_the_users_choice(library, image_bytes):
    art_id = library.add(image_bytes, title="Snow in the Alps", tags="swiss")
    assert themes.parse(library.get(art_id)["tags"]) == {"landscape", "winter", "swiss"}
    library.set_tags(art_id, ["portrait", "bogus"])
    art = library.get(art_id)
    assert art["tags"] == "portrait" and art["tags_edited"] == 1
    again = Library(library.root)  # the rules run again at start, but leave the user's tags
    assert again.get(art_id)["tags"] == "portrait"
    library.add_tags(art_id, ["summer"])
    assert themes.parse(library.get(art_id)["tags"]) == {"portrait", "summer"}


def test_existing_works_get_tags_at_start(library, image_bytes):
    art_id = library.add(image_bytes, title="Still life")
    with library.connection() as db:
        db.execute("UPDATE artwork SET tags='' WHERE id=?", (art_id,))
    assert Library(library.root).get(art_id)["tags"] == "still_life"


def test_choice_keeps_to_themes(library, image_bytes):
    portrait = library.add(image_bytes, title="Portrait of a man")
    landscape = library.add(image_bytes, title="Mountain landscape")
    picks = {"themes": ["landscape"], "seasonal": False}
    assert {library.choose(f"2026-07-{day:02}", picks=picks)["id"] for day in range(1, 6)} == {landscape}
    assert portrait
    nothing = {"themes": ["maps"], "seasonal": False}  # no work fits: all works stay possible
    assert library.choose("2026-07-10", picks=nothing) is not None


def test_choice_follows_the_season(library, image_bytes):
    snow = library.add(image_bytes, title="Snow at Martigny")
    harvest = library.add(image_bytes, title="The Harvest")
    nativity = library.add(image_bytes, title="The Nativity")
    library.add(image_bytes, title="Untitled study")
    picks = {"themes": [], "seasonal": True}
    july = {library.choose(f"2026-07-{day:02}", picks=picks)["id"] for day in range(1, 29)}
    assert snow not in july and nativity not in july and harvest in july
    december = {library.choose(f"2026-12-{day:02}", picks=picks)["id"] for day in range(1, 29)}
    assert harvest not in december and {snow, nativity} <= december


# --- Wikidata -------------------------------------------------------------------------------------

def claim(value, kind="wikibase-entityid"):
    return {"mainsnak": {"snaktype": "value", "datavalue": {"value": value, "type": kind}}, "rank": "normal"}


def painting(qid, title, painter="Q1", image="Hodler Lac.jpg", year="+1906", genre=None):
    claims = {"P18": [claim(image, "string")], "P571": [claim({"time": f"{year}-00-00T00:00:00Z"}, "time")]}
    if painter:
        claims["P170"] = [claim({"id": painter})]
    if genre:
        claims["P136"] = [claim({"id": genre})]
    return {"id": qid, "labels": {"fr": {"value": title}}, "claims": claims}


PAINTER = {"id": "Q1", "labels": {"fr": {"value": "Ferdinand Hodler"}},
           "claims": {"P570": [claim({"time": "+1918-05-19T00:00:00Z"}, "time")]}}
ALIVE = {"id": "Q2", "labels": {"en": {"value": "A Living Painter"}}, "claims": {}}
FREE = {"License": {"value": "pd"}, "LicenseShortName": {"value": "Public domain"}}


class FakeWikimedia:
    """Answers the three Wikimedia calls from in-memory items."""

    def __init__(self, items, files, hits=None):
        self.items, self.files, self.hits, self.calls = items, files, hits or list(items), []

    def __call__(self, url, *, hosts):
        assert hosts == wikidata.HOSTS
        query = {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}
        self.calls.append(query)
        if query.get("list") == "search":
            assert "haswbstatement:P31=Q3305213" in query["srsearch"]
            return {"query": {"searchinfo": {"totalhits": 2500}, "search": [{"title": item} for item in self.hits]}}
        if query.get("action") == "wbgetentities":
            return {"entities": {key: self.items.get(key, {"id": key, "missing": ""}) for key in query["ids"].split("|")}}
        titles = query["titles"].split("|")
        return {"query": {"normalized": [{"from": t, "to": t.replace("_", " ")} for t in titles],
                          "pages": [{"title": t.replace("_", " "), "imageinfo": [self.files[t.removeprefix("File:")]]}
                                    for t in titles if t.removeprefix("File:") in self.files]}}


def image(width=5000, license=FREE, mime="image/jpeg"):
    return {"width": width, "mime": mime, "url": "https://upload.wikimedia.org/o.jpg",
            "thumburl": "https://upload.wikimedia.org/t.jpg", "extmetadata": license}


def test_wikidata_keeps_free_paintings_with_good_images(monkeypatch):
    items = {"Q10": painting("Q10", "Le lac de Thoune", genre="Q191163"), "Q1": PAINTER,
             "Q11": painting("Q11", "Recent", painter="Q2", image="b.jpg"), "Q2": ALIVE,
             "Q12": painting("Q12", "Small", image="c.jpg"),
             "Q13": painting("Q13", "Not free", image="d.jpg"),
             "Q14": painting("Q14", "Anonymous old", painter=None, image="e.jpg", year="+1650"),
             "Q15": painting("Q15", "Anonymous recent", painter=None, image="f.jpg", year="+1950")}
    files = {"Hodler Lac.jpg": image(), "b.jpg": image(), "c.jpg": image(width=800),
             "d.jpg": image(license={"License": {"value": "cc-by-sa-4.0"}, "Copyrighted": {"value": "True"}}),
             "e.jpg": image(), "f.jpg": image()}
    fake = FakeWikimedia(items, files, hits=["Q10", "Q11", "Q12", "Q13", "Q14", "Q15", "bad"])
    monkeypatch.setattr(wikidata, "get_json", fake)
    found, total = wikidata.search_page("Hodler")
    assert total == 2500
    assert [item["source_id"] for item in found] == ["Q10", "Q14"]
    first = found[0]
    assert first["title"] == "Le lac de Thoune" and first["artist"] == "Ferdinand Hodler" and first["year"] == "1906"
    assert themes.parse(first["tags"]) == {"landscape", "swiss"}
    assert "image" not in first and first["thumb"].startswith("https://upload.wikimedia.org/")
    assert first["source_url"] == "https://www.wikidata.org/wiki/Q10"
    assert found[1]["artist"] == "Unknown artist"


def test_wikidata_painter_rules():
    entity = painting("Q10", "x")
    assert wikidata.free_painting(entity, {"Q1": PAINTER}, date(2026, 12, 5))
    late = {"id": "Q1", "claims": {"P570": [claim({"time": "+1956-01-01T00:00:00Z"}, "time")]}}
    assert not wikidata.free_painting(entity, {"Q1": late}, date(2026, 12, 5))  # free from 2027
    assert wikidata.free_painting(entity, {"Q1": late}, date(2027, 1, 1))
    assert not wikidata.free_painting(entity, {"Q1": ALIVE}, date(2026, 12, 5))


def test_wikidata_import_goes_through_sources(monkeypatch, library, image_bytes):
    items = {"Q10": painting("Q10", "Paysage d'hiver"), "Q1": PAINTER}
    monkeypatch.setattr(wikidata, "get_json", FakeWikimedia(items, {"Hodler Lac.jpg": image()}))
    fetched = []
    monkeypatch.setattr(sources, "fetch", lambda url, hosts: fetched.append((url, hosts)) or image_bytes)
    art_id = sources.import_artwork(library, "wikidata", "Q10")
    art = library.get(art_id)
    assert fetched == [("https://upload.wikimedia.org/t.jpg", wikidata.HOSTS)]
    assert art["source"] == "wikidata" and art["source_id"] == "Q10"
    assert themes.parse(art["tags"]) == {"landscape", "winter", "swiss"}
    assert art["rights"] == wikidata.RIGHTS
    with pytest.raises(ValueError):
        sources.artwork("wikidata", "Q10|Q11")


# --- Collections ----------------------------------------------------------------------------------

class FakeSources:
    def __init__(self, pages):
        self.pages, self.searches, self.imported = pages, [], []

    def search(self, source, query, page, *, artist=False):
        self.searches.append((source, query, page))
        items = self.pages.get((source, query), [])
        return sources.SearchPage(items, has_more=False, total=len(items))

    def add(self, library, source, source_id):
        if source_id == "broken":
            raise ValueError("no image")
        self.imported.append(source_id)
        return library.add(self.image, title=f"Work {source_id}", source=source, source_id=source_id)


def test_a_collection_imports_new_works_with_its_tags(library, image_bytes):
    library.add(image_bytes, title="Already here", source="wikidata", source_id="Q1")
    rows = [{"source": "wikidata", "source_id": item} for item in ("Q1", "Q2", "broken", "Q3", "Q4")]
    fake = FakeSources({("wikidata", "Ferdinand Hodler"): rows})
    fake.image = image_bytes
    hub = collections.Collections(library, search=fake.search, add=fake.add, pick=lambda n: 0)
    hub.start("swiss", 6).join()
    status = hub.status()
    assert status["running"] is False and status["done"] == 3 and status["failed"] == 1
    assert sorted(fake.imported) == ["Q2", "Q3", "Q4"]
    tagged = [art for art in library.all() if art["source_id"] in {"Q2", "Q3"}]
    assert all("swiss" in themes.parse(art["tags"]) for art in tagged)
    with pytest.raises(ValueError):
        hub.start("nope", 6)


def test_a_collection_says_when_nothing_is_new(library):
    hub = collections.Collections(library, search=FakeSources({}).search, add=None, pick=lambda n: 0)
    hub.start("winter", 6).join()
    assert hub.status()["error"] == "No new work was found. Try another collection."


# --- Pages ----------------------------------------------------------------------------------------

def web(tmp_path):
    from test_web import PASSWORD, auth, csrf

    from art_frames.web import create_app
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    client = app.test_client()
    return app, client, auth(), csrf(client)


def test_the_collections_page_starts_an_import(tmp_path, monkeypatch):
    app, client, headers, token = web(tmp_path)
    started = []
    monkeypatch.setattr(app.extensions["collections"], "start", lambda key, count: started.append((key, count)))
    page = client.get("/collections", headers=headers).get_data(as_text=True)
    assert "Swiss painters" in page and "Japanese prints" in page
    done = client.post("/collections/import", headers=headers, data={"csrf": token, "key": "swiss", "count": "12"})
    assert done.status_code == 302 and started == [("swiss", 12)]


def test_tags_can_be_changed_and_settings_saved(tmp_path, image_bytes):
    app, client, headers, token = web(tmp_path)
    library = app.extensions["displays"].get("main").library
    art_id = library.add(image_bytes, title="Snowy mountains")
    gallery = client.get("/gallery", headers=headers).get_data(as_text=True)
    assert "Themes and season" in gallery and f'id="art-{art_id}"' in gallery
    client.post(f"/artwork/{art_id}/tags", headers=headers, data={"csrf": token, "tags": ["portrait", "summer"]})
    assert themes.parse(library.get(art_id)["tags"]) == {"portrait", "summer"}
    saved = client.post("/household/artwork", headers=headers, data={
        "csrf": token, "enabled": "on", "order": "shuffle", "change_at": "00:00", "sources": ["met", "wikidata"],
        "themes": ["landscape", "other"], "seasonal": "on"})
    assert saved.status_code in (200, 302)
    art = app.extensions["displays"].configs.load().art
    assert art.themes == ["landscape", "other"] and art.seasonal and "wikidata" in art.sources


# --- TV format ------------------------------------------------------------------------------------

def picture(width, height):
    import io

    from PIL import Image
    stream = io.BytesIO()
    Image.new("RGB", (width, height), "#668877").save(stream, "JPEG")
    return stream.getvalue()


def test_wide_works_fill_the_screen_and_others_keep_their_borders(library):
    wide = library.get(library.add(picture(1920, 1080), title="Wide"))
    square = library.get(library.add(picture(1000, 1000), title="Square"))
    assert wide["fit"] == "crop" and wide["ratio"] == pytest.approx(1.7778, abs=1e-3)
    assert square["fit"] == "contain" and square["ratio"] == 1


def test_existing_works_get_their_format_and_can_fill_the_screen(library):
    art_id = library.add(picture(1800, 1000), title="Older work")
    with library.connection() as db:
        db.execute("UPDATE artwork SET ratio=0, fit='contain', mat_width=0.05 WHERE id=?", (art_id,))
    library = Library(library.root)
    assert library.get(art_id)["ratio"] == pytest.approx(1.8)
    assert library.fill_screen() == 1
    art = library.get(art_id)
    assert art["fit"] == "crop" and art["mat_width"] == 0
    assert library.fill_screen() == 0


def test_rotation_can_keep_to_the_tv_format(library):
    wide = library.add(picture(1920, 1080), title="Wide")
    library.add(picture(800, 1200), title="Upright")
    picks = {"themes": [], "seasonal": False, "screen_only": True}
    assert {library.choose(f"2026-08-{day:02}", picks=picks)["id"] for day in range(1, 8)} == {wide}


def test_a_collection_keeps_to_the_tv_format(library):
    rows = [{"source": "wikidata", "source_id": "Q1", "ratio": 1.0}, {"source": "wikidata", "source_id": "Q2", "ratio": 1.78},
            {"source": "artic", "source_id": "3"}]
    images = {"Q2": picture(1920, 1080), "3": picture(700, 1000)}
    fake = FakeSources({("wikidata", "Ferdinand Hodler"): rows})

    def add(lib, source, source_id):
        fake.imported.append(source_id)
        return lib.add(images[source_id], title=source_id, source=source, source_id=source_id)
    hub = collections.Collections(library, search=fake.search, add=add, pick=lambda n: 0, screen_only=lambda: True)
    hub.start("swiss", 6).join()
    assert sorted(fake.imported) == ["3", "Q2"]  # Q1 is known to be square: not even downloaded
    assert hub.status()["done"] == 1
    upright = next(art for art in library.all() if art["source_id"] == "3")
    assert upright["selected"] == 0  # its format was only known after download: kept, but not shown


# --- Smart crop -----------------------------------------------------------------------------------

def scene(size, box, colour=(224, 172, 150)):
    """A plain dark background with one detailed, skin-coloured patch: the part that matters."""
    import io

    from PIL import Image, ImageDraw
    image = Image.new("RGB", size, (40, 52, 60))
    draw = ImageDraw.Draw(image)
    draw.ellipse(box, fill=colour)
    for offset in range(0, box[2] - box[0], 12):
        draw.line((box[0] + offset, box[1], box[0] + offset, box[3]), fill=(120, 60, 50), width=3)
    stream = io.BytesIO()
    image.save(stream, "JPEG")
    return stream.getvalue(), image


def test_smart_crop_finds_the_subject():
    from art_frames import smartcrop
    _, wide = scene((3000, 1000), (2300, 300, 2700, 700))  # 3:1, subject on the right
    x, y = smartcrop.focal(wide, (1777 / 3000, 1.0))
    left = x * (3000 - 1777)
    assert left <= 2300 and left + 1777 >= 2680 and y == 0.5  # the whole subject is in the picture
    _, tall = scene((1000, 1500), (350, 100, 650, 400))  # upright, a face near the top
    x, y = smartcrop.focal(tall, (1.0, 0.375))
    top = y * (1500 - 562)
    assert x == 0.5 and top <= 110 and top + 562 >= 390
    _, plain = scene((1600, 900), (700, 350, 900, 550))  # already 16:9: nothing to choose
    assert smartcrop.focal(plain, (1.0, 1.0)) == (0.5, 0.5)


def test_new_wide_works_are_framed_and_hand_set_points_stay(library):
    data, _ = scene((2000, 1000), (100, 300, 400, 700))  # 2:1, the subject on the left
    art_id = library.add(data, title="Subject on the left")
    art = library.get(art_id)
    assert art["fit"] == "crop" and art["focal_x"] * 222 <= 115 and art["focal_manual"] == 0
    library.update(art_id, selected=True, fit="crop", x=0.9, y=0.5, manual=True)
    assert library.get(art_id)["focal_manual"] == 1
    assert library.refocus() == 0  # a hand-set point is left alone
    assert library.get(art_id)["focal_x"] == 0.9
    library.autofocus(art_id)  # the button on the work replaces it
    art = library.get(art_id)
    assert art["focal_x"] * 222 <= 115 and art["focal_manual"] == 0
    assert library.refocus() == 1


# --- Remote, filters and bulk changes -------------------------------------------------------------

def test_remote_next_keep_and_never(library, image_bytes):
    ids = [library.add(image_bytes, title=f"Work {index}") for index in range(4)]
    today = library.choose("2026-12-05")["id"]
    nxt = library.next_artwork("2026-12-05")
    assert nxt["id"] != today and library.choose("2026-12-05")["id"] == nxt["id"]
    kept = library.keep_artwork("2026-12-05", 3)
    assert kept["id"] == nxt["id"]
    assert [library.choose(day)["id"] for day in ("2026-12-06", "2026-12-07")] == [nxt["id"]] * 2
    assert library.kept_until("2026-12-05") == "2026-12-07"
    gone, replacement = library.never_artwork("2026-12-05")
    assert gone["id"] == nxt["id"] and replacement["id"] != nxt["id"]
    assert library.get(nxt["id"])["selected"] == 0
    assert library.choose("2026-12-06")["id"] != nxt["id"]  # the kept days went with it
    assert set(ids) >= {replacement["id"]}


def test_remote_works_per_tv(library, image_bytes):
    for index in range(3):
        library.add(image_bytes, title=f"Work {index}")
    main = library.choose("2026-12-05")["id"]
    other = library.choose("2026-12-05", display_id="tv2")["id"]
    library.next_artwork("2026-12-05", display_id="tv2")
    assert library.choose("2026-12-05")["id"] == main
    assert library.choose("2026-12-05", display_id="tv2")["id"] != other


def test_gallery_filters_and_bulk_changes(tmp_path):
    app, client, headers, token = web(tmp_path)
    library = app.extensions["displays"].get("main").library
    wide = library.add(picture(1920, 1080), title="Winter in the Alps")
    tall = library.add(picture(700, 1000), title="Portrait of a Lady")
    page = client.get("/gallery?format=tv", headers=headers).get_data(as_text=True)
    assert f'id="art-{wide}"' in page and f'id="art-{tall}"' not in page and "1 of 2 works" in page
    page = client.get("/gallery?theme=portrait&q=lady", headers=headers).get_data(as_text=True)
    assert f'id="art-{tall}"' in page and f'id="art-{wide}"' not in page
    client.post("/gallery/bulk", headers=headers, data={"csrf": token, "action": "exclude", "ids": [wide, tall],
                                                        "back": "format=tv"})
    assert library.get(wide)["selected"] == 0 and library.get(tall)["selected"] == 0
    page = client.get("/gallery?state=out", headers=headers).get_data(as_text=True)
    assert f'id="art-{wide}"' in page
    done = client.post("/gallery/bulk", headers=headers, data={"csrf": token, "action": "tag", "tag": "christmas",
                                                               "ids": [wide], "back": "state=out"})
    assert "state=out" in done.headers["Location"]
    assert "christmas" in themes.parse(library.get(wide)["tags"]) and library.get(wide)["tags_edited"] == 1
    client.post("/gallery/bulk", headers=headers, data={"csrf": token, "action": "include", "ids": [wide, "nope"]})
    assert library.get(wide)["selected"] == 1


def test_home_shows_the_remote_and_keeps_a_work(tmp_path, image_bytes):
    app, client, headers, token = web(tmp_path)
    screen = app.extensions["displays"].get("main")
    raw = screen.configs.load()
    if not raw.art.enabled:
        import pytest as _pytest
        _pytest.skip("daily artwork is off by default here")
    screen.library.add(image_bytes, title="La moisson")
    page = client.get("/", headers=headers).get_data(as_text=True)
    assert "Today&#39;s artwork" in page or "Today's artwork" in page
    assert "La moisson" in page
    client.post("/home/artwork/keep?tv=main", headers=headers, data={"csrf": token, "days": "3"})
    assert "Kept until" in client.get("/", headers=headers).get_data(as_text=True)
