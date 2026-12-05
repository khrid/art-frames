"""Fork: paintings from Wikidata, with their images on Wikimedia Commons.

Wikidata describes millions of paintings; Commons keeps their photos. Art Frames offers a painting only
when it is in the public domain in Switzerland: every known painter died more than 70 years ago (or,
with no painter on record, the painting is from 1900 or earlier), and Commons marks the file public domain.

Calls (no key; Wikimedia asks for a User-Agent with a contact, see network.py):
- search:     www.wikidata.org/w/api.php?action=query&list=search  (paintings with an image)
- items:      www.wikidata.org/w/api.php?action=wbgetentities
- images:     commons.wikimedia.org/w/api.php?action=query&prop=imageinfo
"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import quote, urlencode

from . import themes
from .network import get_json

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
HOSTS = {"www.wikidata.org", "commons.wikimedia.org", "upload.wikimedia.org"}
PAINTING = "Q3305213"
PER_PAGE = 20
MIN_WIDTH = 1200  # smaller scans look soft on a 4K frame
LANGUAGES = ("fr", "en", "de", "it")
RIGHTS = "Public domain · Wikimedia Commons (Wikidata)"
_QID = re.compile(r"^Q[1-9][0-9]{0,11}$")


def qid(value) -> str:
    value = str(value or "").strip()
    if not _QID.match(value):
        raise ValueError("Invalid Wikidata item")
    return value


def _get(url, params):
    return get_json(f"{url}?{urlencode({**params, 'format': 'json'})}", hosts=HOSTS)


def _label(entity):
    labels = entity.get("labels") or {}
    for language in LANGUAGES:
        if language in labels:
            return labels[language].get("value", "")
    return next((item.get("value", "") for item in labels.values()), "")


def _values(entity, prop):
    found = []
    for claim in (entity.get("claims") or {}).get(prop, []):
        snak = claim.get("mainsnak") or {}
        if claim.get("rank") == "deprecated":
            continue
        if snak.get("snaktype") != "value":
            found.append(None)  # "unknown value": an anonymous painter
            continue
        found.append((snak.get("datavalue") or {}).get("value"))
    return found


def _year(value):
    match = re.match(r"^([+-])(\d{1,11})-", (value or {}).get("time", "") if isinstance(value, dict) else "")
    if not match:
        return None
    year = int(match.group(2))
    return -year if match.group(1) == "-" else year


def entities(ids):
    """{QID: entity} for up to 50 items: labels and statements."""
    ids = [qid(item) for item in dict.fromkeys(ids)][:50]
    if not ids:
        return {}
    data = _get(WIKIDATA_API, {"action": "wbgetentities", "ids": "|".join(ids), "props": "labels|claims",
                               "languages": "|".join(LANGUAGES), "languagefallback": "1"})
    return {key: value for key, value in (data.get("entities") or {}).items() if "missing" not in value}


def images(files, width):
    """{file name: imageinfo} from Commons, with a JPEG at most `width` pixels wide."""
    files = list(dict.fromkeys(files))[:50]
    if not files:
        return {}
    data = _get(COMMONS_API, {"action": "query", "prop": "imageinfo", "titles": "|".join("File:" + item for item in files),
                              "iiprop": "url|size|mime|extmetadata", "iiurlwidth": str(width),
                              "iiextmetadatafilter": "License|LicenseShortName|Copyrighted", "formatversion": "2"})
    query = data.get("query") or {}
    renamed = {item.get("to"): item.get("from") for item in query.get("normalized") or []}
    found = {}
    for page in query.get("pages") or []:
        info = (page.get("imageinfo") or [None])[0]
        if not info or page.get("missing"):
            continue
        title = renamed.get(page.get("title"), page.get("title", ""))
        found[title.removeprefix("File:")] = info
    return found


def free_file(info) -> bool:
    meta = info.get("extmetadata") or {}

    def value(key):
        return str((meta.get(key) or {}).get("value", "")).strip().lower()

    return (value("License").startswith("pd") or value("License") == "cc0"
            or "public domain" in value("LicenseShortName") or value("Copyrighted") == "false")


def free_painting(entity, painters, today=None) -> bool:
    """Public domain in Switzerland: 70 years after the end of the painter's death year."""
    limit = (today or date.today()).year - 71
    creators = _values(entity, "P170")
    known = [item.get("id") for item in creators if isinstance(item, dict) and item.get("id")]
    if not known:
        made = [year for year in map(_year, _values(entity, "P571")) if year is not None]
        return bool(made) and min(made) <= 1900
    deaths = []
    for item in known:
        died = [year for year in map(_year, _values(painters.get(item, {}), "P570")) if year is not None]
        if not died:
            return False  # a painter without a death date may be alive
        deaths.append(max(died))
    return max(deaths) <= limit


def record(entity, painters, info, *, today=None):
    """The library record of one painting, or None when it is not free or has no good image."""
    files = [item for item in _values(entity, "P18") if isinstance(item, str)]
    if not files or not info or not free_file(info) or not free_painting(entity, painters, today):
        return None
    width, mime = int(info.get("width") or 0), info.get("mime")
    if width < MIN_WIDTH or mime not in {"image/jpeg", "image/png", "image/webp", "image/tiff"}:
        return None
    if mime == "image/tiff" and width <= 3840:
        return None  # Commons sends a JPEG copy of a TIFF only when it is scaled down
    title = _label(entity) or "Untitled"
    names = [_label(painters.get(item.get("id"), {})) for item in _values(entity, "P170") if isinstance(item, dict)]
    years = [year for year in map(_year, _values(entity, "P571")) if year is not None]
    subjects = [item.get("id") for prop in ("P136", "P180") for item in _values(entity, prop) if isinstance(item, dict)]
    item_id = entity["id"]
    return {
        "source": "wikidata",
        "source_id": item_id,
        "title": title[:300],
        "artist": ", ".join(name for name in names if name)[:300] or "Unknown artist",
        "year": str(min(years)) if years else "",
        "image": info.get("thumburl") or info.get("url"),
        "thumb": info.get("thumburl") or info.get("url"),
        "source_url": f"https://www.wikidata.org/wiki/{quote(item_id)}",
        "rights": RIGHTS,
        "tags": themes.text(themes.tags_for(title, ", ".join(names), subjects)),
        "ratio": round(width / int(info["height"]), 4) if info.get("height") else None,
    }


def _records(ids, width, today=None):
    found = entities(ids)
    painters = entities({item.get("id") for entity in found.values() for item in _values(entity, "P170")
                         if isinstance(item, dict) and item.get("id")})
    files = {key: next((item for item in _values(entity, "P18") if isinstance(item, str)), None)
             for key, entity in found.items()}
    infos = images([item for item in files.values() if item], width)
    results = []
    for key in ids:
        entity = found.get(key)
        if entity and files.get(key):
            item = record(entity, painters, infos.get(files[key]), today=today)
            if item:
                results.append(item)
    return results


def search_page(query: str, page: int = 1):
    """(free paintings of one page, total hits). Plain words, or Wikidata search keywords such as
    haswbstatement:P136=Q191163."""
    params = {"action": "query", "list": "search", "srnamespace": "0", "srlimit": str(PER_PAGE),
              "sroffset": str((page - 1) * PER_PAGE),
              "srsearch": f"haswbstatement:P31={PAINTING} haswbstatement:P18 {query.strip()}"[:300]}
    data = _get(WIKIDATA_API, params)
    found = data.get("query") or {}
    ids = [row.get("title", "") for row in found.get("search") or []]
    total = int((found.get("searchinfo") or {}).get("totalhits") or 0)
    items = _records([item for item in ids if _QID.match(item)], 640)
    for item in items:
        item.pop("image", None)  # the import asks Commons again for the large image
    return items, total


def artwork(item_id, today=None):
    """One painting, checked again, with its large image (3840 pixels wide at most)."""
    found = _records([qid(item_id)], 3840, today)
    if not found:
        raise ValueError("This artwork has no public-domain image available")
    return found[0]
