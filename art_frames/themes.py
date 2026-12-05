"""Fork: themes and seasons for the daily artwork.

Each artwork carries tags. Art Frames finds them in the title and artist (English, French, German,
Italian, Dutch, Danish), and in the Wikidata genre and subjects of works imported from Wikidata.
The user can change them in Artwork. The daily choice can keep to chosen themes, and favour the season.
"""

from __future__ import annotations

import re
from datetime import date

THEMES = {
    "landscape": "Landscapes",
    "seascape": "Seascapes",
    "city": "Cities",
    "still_life": "Still lifes",
    "flowers": "Flowers",
    "animals": "Animals",
    "portrait": "Portraits",
    "japanese_prints": "Japanese prints",
    "maps": "Maps",
    "swiss": "Swiss painters",
}
SEASONS = {
    "winter": "Winter",
    "spring": "Spring",
    "summer": "Summer",
    "autumn": "Autumn",
    "christmas": "Christmas",
}
LABELS = {**THEMES, **SEASONS}
OTHER = "other"  # in a theme filter: works with no theme tag

_WORDS = {
    "landscape": r"landscape|paysage|landschaft|paesaggio|landschap|landskab|\bvue d[eu]s?\b|\bview of|ansicht|\bvalley|vallée|"
                 r"\bmountains?|montagnes?|gebirge|\balpes?\b|\balps\b|\balpine|\bglacier|gletscher|\blake\b|\blac\b|\bforest|forêt|"
                 r"\bwald|\bwoods\b|\briver|rivière|\bfluss\b|waterfall|cascade|countryside|\bcampagne",
    "seascape": r"seascape|marine\b|harbou?r|\bport\b|hafen|\bships?\b|navires?|bateaux?|boats?\b|\bsea\b|\bmer\b|"
                r"\bmeer\b|beach|plage|strand\b|coast|côte|küste|shipwreck|naufrage",
    "city": r"\bcity\b|\bville\b|\bstadt\b|street|\brue\b|strasse|straße|venice|venise|venezia|paris\b|london|"
            r"amsterdam|canal\b|piazza|place de|bridge|\bpont\b|brücke",
    "still_life": r"still[- ]life|nature morte|stillleben|natura morta|stilleven|opstilling|vanitas",
    "flowers": r"flowers?|\bfleurs?\b|blumen?|fiori|bloemen|bouquet|\broses?\b|tulips?|tulipes?|\biris\b|lilies|\blys\b|"
               r"peonies|pivoines|chrysanthem|sunflowers?|tournesols?|poppies|coquelicots",
    "animals": r"horses?|chevaux|cheval|pferde?|\bcows?\b|vaches?|kühe|\bdogs?\b|chiens?|\bhunde?\b|\bcats?\b|"
               r"\bchats?\b|katzen?|\bbirds?\b|oiseaux?|vögel|\bvogel|sheep|moutons?|\bschafe?\b|\bdeer\b|\bcerfs?\b|hirsch|"
               r"\blions?\b|tigers?|tigres?|cattle|bétail|goats?|chèvres?",
    "portrait": r"portrait|bildnis|ritratto|portret|selbstbildnis|autoportrait|self-portrait",
    "maps": r"\bmap\b|\bmaps\b|\bcarte\b|\bkarte\b|mappa|atlas\b|plan de la ville",
}
_SEASON_WORDS = {
    "winter": r"winter|hiver|hivernal|inverno|vinter|\bsnow|neige|enneigé|schnee|verschneit|\bneve\b|sneeuw|"
              r"\bice\b|glace\b|frost|givre|skat|patin|schlitt|sledg|traîneau|luge",
    "spring": r"\bspring\b|printemps|frühling|primavera|\blente\b|forår|blossom|en fleurs|blüte|in bloom|cerisiers?|"
              r"cherry trees?|apple trees? in|pommiers? en",
    "summer": r"summer|\bété\b|sommer|\bestate\b|zomer|harvest|moisson|ernte|haymaking|fenaison|foins|bathers|"
              r"baigneu|wheat ?fields?|champs? de blé|kornfeld",
    "autumn": r"autumn|\bfall\b|automne|automnal|herbst|autunno|herfst|efterår|vendanges?|grape harvest|weinlese",
    "christmas": r"christmas|noël|\bnoel\b|weihnacht|natale|kerst|nativity|nativité|natività|geburt christi|"
                 r"adoration (?:of|des) (?:the )?(?:magi|shepherds|mages|bergers)|anbetung der|crèche|"
                 r"three kings|rois mages|epiphany|épiphanie",
}
# Artists whose name settles a tag. Lower case, without accents mattering (both spellings listed).
_ARTISTS = {
    "japanese_prints": ("hokusai", "hiroshige", "utamaro", "kuniyoshi", "kunisada", "hokkei", "keisai eisen",
                        "harunobu", "kiyonaga", "sharaku", "yoshitoshi", "toyokuni", "koryusai", "shunsho",
                        "kiyonobu", "shigenobu", "hiroshige ii", "yoshida hiroshi", "hasui"),
    "swiss": ("ferdinand hodler", "albert anker", "félix vallotton", "felix vallotton", "giovanni segantini",
              "alexandre calame", "arnold böcklin", "arnold bocklin", "giovanni giacometti", "raphael ritz",
              "raphaël ritz", "ernest biéler", "ernest bieler", "caspar wolf", "robert zünd", "robert zund",
              "françois diday", "francois diday", "jean-étienne liotard", "jean-etienne liotard", "rudolf koller",
              "frank buchser", "barthélemy menn", "barthelemy menn", "paul klee", "johann heinrich füssli",
              "henry fuseli", "alexandre perrier", "edouard vallet", "édouard vallet", "albert gos",
              "charles giron", "max buri", "hans sandreuter", "ernst stückelberg", "ernst stuckelberg",
              "auguste baud-bovy", "francois bocion", "françois bocion", "albert de meuron", "gustave castan"),
}
# Wikidata genre (P136) and subject (P180) items. Checked against wikidata.org.
WIKIDATA = {
    "Q191163": "landscape", "Q107425": "landscape",
    "Q158607": "seascape", "Q11766734": "seascape",
    "Q1935974": "city", "Q29969011": "city",
    "Q170571": "still_life",
    "Q2302151": "animals", "Q16875712": "animals",
    "Q134307": "portrait", "Q1400853": "portrait",
    "Q1311": "winter", "Q1314": "autumn", "Q3517772": "christmas",
}
_PATTERNS = {key: re.compile(rf"(?:{words})", re.I) for key, words in {**_WORDS, **_SEASON_WORDS}.items()}


def tags_for(title: str, artist: str = "", wikidata=()) -> set[str]:
    """The tags Art Frames finds by itself for one artwork."""
    found = {key for key, pattern in _PATTERNS.items() if pattern.search(title or "")}
    name = (artist or "").lower()
    found |= {key for key, names in _ARTISTS.items() if any(item in name for item in names)}
    found |= {WIKIDATA[item] for item in wikidata if item in WIKIDATA}
    return found


def parse(value) -> set[str]:
    """Tags saved as text ("landscape winter"), or a list of keys from a form, kept to known keys."""
    items = value.split() if isinstance(value, str) else (value or [])
    return {item for item in items if item in LABELS}


def text(tags) -> str:
    return " ".join(key for key in LABELS if key in set(tags))


def christmas(day: date) -> bool:
    """Advent to Epiphany."""
    return (day.month == 12) or (day.month == 1 and day.day <= 6)


def season(day: date) -> set[str]:
    """The season tags of one day, meteorological seasons in the northern hemisphere."""
    current = {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
               6: "summer", 7: "summer", 8: "summer"}.get(day.month, "autumn")
    return {current, "christmas"} if christmas(day) else {current}


def keep(tags: set[str], *, themes: set[str], current: set[str] | None) -> bool:
    """Whether a work may be picked. `themes` empty keeps all; `current` None turns seasons off."""
    if themes:
        own = tags & set(THEMES)
        if not (own & themes or (OTHER in themes and not own)):
            return False
    if current is not None:
        seasons = tags & set(SEASONS)
        if seasons and not seasons & current:
            return False  # a snowy scene waits for winter, a Nativity for Christmas
    return True
