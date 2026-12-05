"""Fork: ready-made collections. One click imports a dozen public-domain works on a theme.

Each collection is a few searches in the museum sources. The import picks random result pages, skips
works already in the library, and runs in the background: one collection at a time.
"""

from __future__ import annotations

import logging
import secrets
import threading

from . import sources, themes
from .library import screen_format

log = logging.getLogger(__name__)

SWISS = ("Ferdinand Hodler", "Albert Anker", "Félix Vallotton", "Giovanni Segantini", "Alexandre Calame",
         "Arnold Böcklin", "Giovanni Giacometti", "Raphael Ritz", "Ernest Biéler", "Caspar Wolf", "Robert Zünd",
         "François Diday", "Jean-Étienne Liotard", "Rudolf Koller", "Frank Buchser", "Barthélemy Menn",
         "Édouard Vallet", "François Bocion")

# key: (name, description, tags added to every work, [(source, query, artist only)])
COLLECTIONS = {
    "swiss": ("Swiss painters", "Hodler, Anker, Vallotton, Segantini, Calame, Ritz… Alps, lakes and Valais.",
              ["swiss"], [("wikidata", name, True) for name in SWISS]),
    "landscape": ("Landscapes", "Landscape paintings from many museums.", ["landscape"],
                  [("wikidata", "haswbstatement:P136=Q191163", False)]),
    "seascape": ("Seascapes", "Seas, harbours and ships.", ["seascape"],
                 [("wikidata", "haswbstatement:P136=Q158607", False)]),
    "still_life": ("Still lifes", "Fruit, flowers and tables.", ["still_life"],
                   [("wikidata", "haswbstatement:P136=Q170571", False)]),
    "japanese_prints": ("Japanese prints", "Hokusai, Hiroshige, Utamaro and others, from the Art Institute of Chicago.",
                        ["japanese_prints"], [("artic", name, True) for name in ("Hiroshige", "Hokusai", "Utamaro", "Kuniyoshi")]),
    "winter": ("Winter", "Snow, ice and skaters.", ["winter"],
               [("wikidata", "haswbstatement:P180=Q1311", False), ("wikidata", "winter landscape", False),
                ("wikidata", "snow", False)]),
    "christmas": ("Christmas", "Nativities and the Magi, for December.", ["christmas"],
                  [("wikidata", "Nativity", False), ("wikidata", "Adoration of the Magi", False),
                   ("wikidata", "Adoration of the Shepherds", False)]),
    "spring": ("Spring", "Blossom and orchards.", ["spring"],
               [("wikidata", "spring landscape", False), ("wikidata", "orchard blossom", False)]),
    "summer": ("Summer", "Harvests, fields and bathers.", ["summer"],
               [("wikidata", "summer landscape", False), ("wikidata", "harvest", False)]),
    "autumn": ("Autumn", "Autumn woods and grape harvests.", ["autumn"],
               [("wikidata", "haswbstatement:P180=Q1314", False), ("wikidata", "autumn landscape", False)]),
}
COUNTS = (6, 12, 24)
SEARCHES = 14  # search calls per import at most


class Collections:
    def __init__(self, library, *, search=sources.search, add=sources.import_artwork, pick=secrets.randbelow,
                 screen_only=lambda: False):
        self.library, self.search, self.add, self.pick = library, search, add, pick
        self.screen_only = screen_only  # only works of the TV's format, from the Daily artwork settings
        self.lock = threading.Lock()
        self.state = {}

    def view(self):
        return [{"key": key, "name": name, "description": text, "tags": tags}
                for key, (name, text, tags, _) in COLLECTIONS.items()]

    def status(self):
        with self.lock:
            return dict(self.state)

    def start(self, key, count):
        if key not in COLLECTIONS or count not in COUNTS:
            raise ValueError("Choose a collection and a number of works")
        with self.lock:
            if self.state.get("running"):
                raise ValueError("An import is already running. Wait until it ends.")
            self.state = {"key": key, "name": COLLECTIONS[key][0], "count": count, "done": 0, "running": True,
                          "failed": 0, "error": ""}
        thread = threading.Thread(target=self.run, args=(key, count), name="collection-import", daemon=True)
        thread.start()
        return thread

    def _update(self, **changes):
        with self.lock:
            self.state.update(changes)

    def run(self, key, count):
        _, _, tags, searches = COLLECTIONS[key]
        owned = {(art["source"], art["source_id"]) for art in self.library.all()}
        pages = {}  # (source, query, artist) -> last page, or None when it has no more
        wide = self.screen_only()
        done = failed = 0
        try:
            for _turn in range(SEARCHES):
                if done >= count:
                    break
                open_searches = [item for item in searches if pages.get(item, 0) is not None]
                if not open_searches:
                    break
                chosen = open_searches[self.pick(len(open_searches))]
                source, query, artist = chosen
                known = pages.get(chosen, 0)
                # The first page of a search tells how many there are; later pages are picked at random.
                page = 1 if known == 0 else known + 1
                found = self.search(source, query, page, artist=artist)
                if page == 1 and found.total and found.total > 40 and source == "wikidata":
                    page = 1 + self.pick(min(found.total // 20, 50))
                    if page > 1:
                        found = self.search(source, query, page, artist=artist)
                pages[chosen] = page if found.has_more else None
                items = [item for item in found.items if (item["source"], item["source_id"]) not in owned
                         and not (wide and item.get("ratio") and not screen_format(item["ratio"]))]
                for item in sorted(items, key=lambda _: self.pick(1000)):
                    if done >= count:
                        break
                    try:
                        art_id = self.add(self.library, item["source"], item["source_id"])
                    except Exception as error:  # one missing image does not stop the collection
                        failed += 1
                        log.info("Collection %s: %s skipped (%s)", key, item["source_id"], type(error).__name__)
                        continue
                    owned.add((item["source"], item["source_id"]))
                    art = self.library.get(art_id)
                    if wide and not screen_format(art.get("ratio")):  # its format was not known before
                        self.library.update(art_id, selected=False, fit=art["fit"], x=art["focal_x"], y=art["focal_y"])
                        failed += 1
                        continue
                    if not art.get("tags_edited"):
                        self.library.add_tags(art_id, tags)
                    done += 1
                    self._update(done=done, failed=failed)
            self._update(running=False, done=done, failed=failed,
                         error="" if done else "No new work was found. Try another collection.")
        except Exception as error:
            log.warning("Collection %s failed: %s", key, type(error).__name__)
            self._update(running=False, done=done, failed=failed,
                         error="The source could not be reached. Try again later." if not done else "")


def theme_choices():
    return [{"key": key, "label": label} for key, label in themes.THEMES.items()] + [
        {"key": themes.OTHER, "label": "Other works"}]
