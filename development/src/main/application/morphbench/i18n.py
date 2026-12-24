"""Named message keys with English fallback and named %(value)s substitutions.

Copy a language folder under locale/ and translate the values. Unknown keys
remain visible so a missing translation cannot interrupt the current action.
"""
from __future__ import annotations

import json
import locale as _locale
import os as _os
import sys as _sys
import threading
from pathlib import Path

#: The language every other one falls back to. Its file must hold every key in use.
BASE = "en"
#: Overrides the setting. For runs that must not depend on the machine - the tests, and
#: anyone driving the tool from a script who wants one language whatever the box says.
ENV = "MORPHBENCH_LANG"
_FOLDER = Path(__file__).resolve().parent.parent / "locale"


def system_language() -> str:
    """Two-letter code of the operating system language; `en` when it cannot be told.

    Windows is asked first and by number: `locale.getlocale()` there answers with an English
    name of the language (`Russian_Russia`), not a code, and cutting that at the underscore
    yields `russian` - a language nobody has a file for.
    """
    if _sys.platform == "win32":
        try:
            import ctypes
            lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            name = _locale.windows_locale.get(lcid, "")
            if name:
                return str(name).split("_")[0].strip().lower()
        except (AttributeError, OSError, ValueError):
            pass
    try:
        name = _locale.getlocale()[0] or ""
    except (ValueError, TypeError):
        name = ""
    code = str(name).replace("-", "_").split("_")[0].strip().lower()
    # An English language name instead of a code: keep only what can be a code.
    return code if len(code) == 2 else BASE


class Catalogue:
    """Texts of one language plus the base language behind it.

    Reading a locale file must never be able to silence the program: a file that is missing
    or malformed leaves the catalogue empty, and every lookup then falls through to the base
    language, and finally to the key itself.
    """

    def __init__(self, language: str = "auto", folder=None):
        self.folder = Path(folder) if folder is not None else _FOLDER
        self.language = BASE
        self.texts: dict[str, str] = {}
        self.base: dict[str, str] = {}
        self.problem: str | None = None
        self._lock = threading.Lock()
        self.use(language)

    # ---- languages --------------------------------------------------------------------
    def available(self) -> list[str]:
        """Languages on offer: a folder per language, plus a single file for anyone who
        prefers one."""
        try:
            names = {p.name for p in self.folder.iterdir() if p.is_dir()}
            names |= {p.stem for p in self.folder.glob("*.json")}
        except OSError:
            return []
        return sorted(names)

    def _read(self, language: str) -> dict[str, str]:
        """Merge the optional flat file and sorted sections, reporting duplicate keys."""
        texts: dict[str, str] = {}
        owner: dict[str, str] = {}
        clashes = []
        flat = self.folder / ("%s.json" % language)
        paths = [flat] if flat.is_file() else []
        paths.extend(sorted((self.folder / language).glob("*.json")))
        for path in paths:
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError) as e:
                self.problem = "%s: %s" % (path.name, e)
                continue
            for key, value in data.items():
                if key.startswith("#"):          # a note to the translator, not a text
                    continue
                if key in texts:
                    # Plain English on purpose: a catalogue cannot report its own failure
                    # through itself, and this is read by whoever laid the files out.
                    clashes.append("%s: %s and %s" % (key, owner[key], path.name))
                    continue
                texts[key] = str(value)
                owner[key] = path.name
        if clashes:
            self.problem = "; ".join(clashes[:5])
        return texts

    def use(self, language: str = "auto") -> str:
        """Switch the language. An unknown one is not an error - the base language stays."""
        wanted = str(language or "auto").strip().lower()
        if wanted == "auto":
            wanted = system_language()
        with self._lock:
            self.problem = None
            self.base = self._read(BASE)
            self.texts = {} if wanted == BASE else self._read(wanted)
            self.language = wanted if self.texts else BASE
        return self.language

    # ---- lookup -----------------------------------------------------------------------
    def text(self, key: str) -> str:
        return self.texts.get(key) or self.base.get(key) or key

    def __call__(self, key: str, **values) -> str:
        """The text for a key with named values put in.

        A substitution that does not fit the text is the translator's slip, not a reason
        to fail: the unfilled text is returned, and the values are appended so nothing
        the caller meant to say is lost.
        """
        text = self.text(key)
        if not values:
            return text
        try:
            return text % values
        except (KeyError, ValueError, TypeError):
            return "%s [%s]" % (text, ", ".join("%s=%s" % kv for kv in sorted(values.items())))

    def section(self, prefix: str) -> dict[str, str]:
        """Every text whose key starts with `prefix`, keyed by what follows it.

        A browser page cannot call `t()` - it runs on the other side of the wire - so its
        whole section travels with the payload as one object, already in the language of
        this run. The base language fills what the chosen one does not have.
        """
        cut = len(prefix)
        out = {k[cut:]: v for k, v in self.base.items() if k.startswith(prefix)}
        out.update({k[cut:]: v for k, v in self.texts.items() if k.startswith(prefix)})
        return out

    def missing(self, keys) -> list[str]:
        """Keys the current language has no text for - a check for translators."""
        return sorted(k for k in keys if k not in self.texts and k not in self.base)


#: The catalogue everything uses. One per process: the language is a property of the run.
#:
#: The environment variable is read here, at the first import, and not only when somebody
#: calls `use()`. It has to be: until a setting is read the catalogue already answers
#: questions, and whether it answers them in the right language must not depend on which
#: module happened to be imported first. That dependency was real - the tests pinned the
#: language through the variable and got it only because building a `Config` calls `use()`
#: on the way past.
CATALOGUE = Catalogue(_os.environ.get(ENV) or "auto")


def use(language: str = "auto") -> str:
    """Switch the shared catalogue the way a setting would.

    The environment variable wins over what is passed in - this is the door for a run that
    must not depend on the machine or on the settings file. A caller that means one exact
    language regardless (a test of the catalogue itself) builds its own `Catalogue`.
    """
    return CATALOGUE.use(_os.environ.get(ENV) or language)


def t(key: str, **values) -> str:
    return CATALOGUE(key, **values)


def section(prefix: str) -> dict[str, str]:
    return CATALOGUE.section(prefix)


def language() -> str:
    """The language this run speaks. The page declares it in `<html lang>`, which is what
    tells a browser how to hyphenate, which font to reach for and how to read the text
    aloud."""
    return CATALOGUE.language
