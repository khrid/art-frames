"""Translations of the web interface (fork: French by default).

Art Frames writes its interface in English, in templates, Python messages and app.js. Rather than
wrap every upstream string, this module translates the finished page: each text node and each
human-readable attribute is looked up in a catalog (art_frames/locales/<lang>.json). A string that
is not in the catalog stays in English, so an upstream change never breaks a page; it only shows
some English until the catalog catches up. static/i18n.js applies the same catalog to the text
that app.js writes into the page later.

A catalog has three parts:

- "exact": {"English text": "texte français"}. Whitespace inside is collapsed before the lookup.
- "patterns": [["{name} is paired.", "{name} est appairée."], ...]. A {placeholder} matches any text;
  {placeholder:n} matches a number. Each placeholder's text is translated again on its own.
- "words": English words that are translated only as a whole text, never inside a pattern value.

Times such as "7:00 AM", "7 PM" or "7:00 to 10:00 AM" become 24-hour times in every language but
English.

The language comes from the af_lang cookie (the switch in the sidebar), then ART_FRAMES_LANGUAGE,
then French.
"""

from __future__ import annotations

import contextvars
import html
import json
import re
import threading
from functools import cache
from pathlib import Path

from .env import env

LOCALES = Path(__file__).with_name("locales")
LANGUAGES = {"fr": "Français", "en": "English"}
DEFAULT_LANGUAGE = "fr"
COOKIE = "af_lang"

# Attributes that hold words for people. A value attribute is translated only on buttons.
TEXT_ATTRIBUTES = ("title", "placeholder", "aria-label", "alt", "data-countdown-text", "data-countdown-done",
                   "data-preview-label-text", "data-confirm", "data-step-text", "data-drag-hint")
SKIP_ELEMENTS = ("script", "style", "textarea", "pre", "code")

_TOKENS = re.compile(r"(<!--.*?-->|<(script|style|textarea|pre|code)\b[^>]*>.*?</\2\s*>|<[^>]+>)",
                     re.DOTALL | re.IGNORECASE)
_ATTRIBUTE = re.compile(r'(\s)([a-zA-Z-]+)="([^"]*)"')
_PLACEHOLDER = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?::(n))?\}")
_SPACE = re.compile(r"\s+")

# Times. Upstream prints 12-hour times; the 24-hour forms are the same in every language but English.
_RANGE = re.compile(r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))? to (1[0-2]|0?[1-9])(?::([0-5]\d))? ?(AM|PM)\b")
_TIME = re.compile(r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))? ?(AM|PM)\b")


_current = contextvars.ContextVar("art_frames_language", default=None)
MONTHS_FR = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")


def current():
    """The language of this request (set by web.py), else the server's."""
    return _current.get() or default_language()


def set_current(lang):
    _current.set(lang)


def twelve_hour():
    """English keeps upstream's 7:00 AM; every other language uses 24-hour times."""
    return current() == "en"


def time_of_day(hour, minute):
    """7:05 as "7:05 AM" in English, "07:05" otherwise."""
    if twelve_hour():
        return f"{hour % 12 or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}"
    return f"{hour:02d}:{minute:02d}"


def short_day(value):
    """A date as "Oct 30" in English, "30 oct." otherwise."""
    if twelve_hour():
        return f"{value:%b} {value.day}"
    return f"{value.day} {MONTHS_FR[value.month - 1]}"


def language_names():
    return LANGUAGES


def default_language():
    value = (env("LANGUAGE") or DEFAULT_LANGUAGE).strip().lower()[:2]
    return value if value in LANGUAGES else DEFAULT_LANGUAGE


def pick(cookie_value):
    """The language for a request: the browser's choice, else the server's."""
    value = (cookie_value or "").strip().lower()
    return value if value in LANGUAGES else default_language()


def _hour24(hour, period):
    hour = int(hour) % 12
    return hour + 12 if period == "PM" else hour


def clock24(text):
    """12-hour times in a text as 24-hour times: "7:00 to 10:00 AM" -> "07:00 à 10:00"."""
    def one_range(match):
        h1, m1, h2, m2, period = match.groups()
        end = _hour24(h2, period)
        start = _hour24(h1, period)
        if start > end:  # "11 to 1 PM" means 11 AM to 1 PM
            start = _hour24(h1, "AM" if period == "PM" else "PM")
        return f"{start:02d}:{m1 or '00'} à {end:02d}:{m2 or '00'}"

    text = _RANGE.sub(one_range, text)
    return _TIME.sub(lambda m: f"{_hour24(m.group(1), m.group(3)):02d}:{m.group(2) or '00'}", text)


def _name_like(raw, translated):
    """A value a short pattern may take: a number, a known word, or a name such as "Den" or "Living room"."""
    if re.search(r"\d", raw) or translated != raw:
        return True
    words = raw.split()
    return not raw.rstrip().endswith((".", "!", "?", ",")) and sum(word[:1].islower() for word in words) <= 1


def _sentences(text):
    return [part for part in re.split(r"(?<=[.!?])\s+(?=[A-Z«“\"ÀÉÈ])", text.strip()) if part]


class Catalog:
    def __init__(self, data):
        self.exact = {_SPACE.sub(" ", key).strip(): value for key, value in data.get("exact", {}).items()}
        # A text with several sentences also gives each sentence, when both sides have the same count:
        # pages often show the first sentence of a description apart from the rest.
        for key, value in list(self.exact.items()):
            ours, theirs = _sentences(key), _sentences(value)
            if len(ours) > 1 and len(ours) == len(theirs):
                for index, sentence in enumerate(ours):
                    self.exact.setdefault(sentence, theirs[index])
                    self.exact.setdefault(" ".join(ours[index:]), " ".join(theirs[index:]))
        self.patterns = []
        for source, target in data.get("patterns", []):
            names, parts, last = [], [], 0
            for match in _PLACEHOLDER.finditer(source):
                parts.append(re.escape(source[last:match.start()]))
                names.append(match.group(1))
                parts.append(rf"(?P<{match.group(1)}>-?\d+(?:[.,]\d+)?)" if match.group(2) else
                             rf"(?P<{match.group(1)}>.+?)")
                last = match.end()
            parts.append(re.escape(source[last:]))
            # A pattern with little fixed text ("{a} at {b}") would match whole English sentences, so its
            # values must be short words, not sentences.
            loose = len(re.sub(r"\s", "", _PLACEHOLDER.sub("", source))) < 8
            self.patterns.append((re.compile("".join(parts), re.DOTALL), target, loose))
        self.missing = set()
        self.lock = threading.Lock()

    def lookup(self, text, depth=0):
        """The translation of a whole text, or None."""
        key = _SPACE.sub(" ", text).strip()
        if not key:
            return None
        if key in self.exact:
            return self.exact[key]
        if depth > 3:
            return None
        for pattern, target, loose in self.patterns:
            match = pattern.fullmatch(key)
            if match and loose and any(len(value) > 30 or len(value.split()) > 3 or ". " in value
                                     for value in match.groupdict().values()):
                continue
            if match:
                values = {name: (self.lookup(value, depth + 1) or value)
                          for name, value in match.groupdict().items()}
                # Little fixed text matches any sentence ("Downloads run in the background."): use it only
                # when a value is a number or a known word.
                if loose and not all(_name_like(raw, values[name]) for name, raw in match.groupdict().items()):
                    continue
                return target.format(**values)
        return None

    def text(self, text, timefix=True):
        """A text node in this language, keeping its leading and trailing space."""
        if not text or not text.strip():
            return text
        start = text[:len(text) - len(text.lstrip())]
        end = text[len(text.rstrip()):]
        core = text.strip()
        fixed = clock24(core) if timefix else core
        found = self.lookup(fixed)
        if found is None and len(_sentences(fixed)) > 1:
            parts = [self.lookup(part) for part in _sentences(fixed)]
            if any(parts):
                found = " ".join(part or original for part, original in zip(parts, _sentences(fixed), strict=True))
        if found is None:
            # "Not paired · not checked yet", "Show the artwork: Turn this off…": each part on its own.
            for separator in (" · ", ": "):
                if separator in fixed:
                    parts = fixed.split(separator)
                    done = [self.lookup(part) for part in parts]
                    if any(done):
                        found = separator.replace(": ", " : ").join(
                            part if new is None else new for part, new in zip(parts, done, strict=True))
                        break
        if found is None and fixed != core:
            found = fixed
        if found is None:
            if re.search(r"[A-Za-z]{3,}", core) and len(self.missing) < 5000:
                with self.lock:
                    self.missing.add(_SPACE.sub(" ", core))
            return text
        return start + found + end


@cache
def data(lang):
    """locales/<lang>.json and every locales/<lang>/*.json, merged (later files win)."""
    if lang == "en":
        return {}
    merged = {"exact": {}, "patterns": []}
    files = [LOCALES / f"{lang}.json", *sorted((LOCALES / lang).glob("*.json"))]
    for path in files:
        if path.exists():
            part = json.loads(path.read_text(encoding="utf-8"))
            merged["exact"].update(part.get("exact", {}))
            merged["patterns"].extend(part.get("patterns", []))
    # Longer patterns first, so "{a} is paired." never wins over "{a} is paired with {b}.".
    merged["patterns"].sort(key=lambda item: -len(_PLACEHOLDER.sub("", item[0])))
    return merged


@cache
def catalog(lang):
    found = data(lang)
    return Catalog(found) if found.get("exact") or found.get("patterns") else None


def text(value, lang):
    """One plain text (a flash message, a JSON note) in `lang`."""
    found = catalog(lang)
    return found.text(value) if found and isinstance(value, str) else value


def _attributes(tag, found):
    def one(match):
        space, name, value = match.groups()
        lower = name.lower()
        is_button_value = lower == "value" and re.search(r'type="(submit|button)"', tag, re.IGNORECASE)
        if lower in TEXT_ATTRIBUTES or is_button_value:
            plain = html.unescape(value)
            translated = found.text(plain)
            if translated != plain:
                return f'{space}{name}="{html.escape(translated, quote=True)}"'
        return match.group(0)
    return _ATTRIBUTE.sub(one, tag)


def page(markup, lang):
    """A whole HTML page in `lang`: text nodes and human attributes, never scripts or user text areas."""
    found = catalog(lang)
    if not found:
        return markup
    out, last = [], 0
    for match in _TOKENS.finditer(markup):
        between = markup[last:match.start()]
        if between:
            out.append(_text_node(between, found))
        token = match.group(0)
        if match.group(2):  # script, style, textarea, pre, code: keep the content, translate the open tag
            open_end = token.index(">") + 1
            token = _attributes(token[:open_end], found) + token[open_end:]
        elif not token.startswith("<!--") and not token.startswith("</"):
            token = _attributes(token, found)
            if token[:6].lower() == "<html " or token[:6].lower() == "<html>":
                token = re.sub(r'lang="[^"]*"', f'lang="{lang}"', token)
        out.append(token)
        last = match.end()
    if last < len(markup):
        out.append(_text_node(markup[last:], found))
    return "".join(out)


def _text_node(raw, found):
    plain = html.unescape(raw)
    translated = found.text(plain)
    return raw if translated == plain else html.escape(translated, quote=False)


def missing(lang):
    found = catalog(lang)
    return sorted(found.missing) if found else []


def client_catalog(lang):
    """The catalog for static/i18n.js."""
    return data(lang)
