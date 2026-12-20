# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""The optional fonts and voices of languages.

Windows installs them with a language, so most PCs lack those of any given language.
Pages may only see them if the user speaks the language as far as the page can tell.
The checks need optional fonts and voices on this PC and are skipped without them.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from browser import ALL_OFF, STRONG
from checks import RUNS, Broken, Failed, Run, Skipped, control, expect_equal, protection
from leak_server import Log
from windows_fonts import ALWAYS, always_installed_fonts, optional_fonts

PAGE = "site-a.example/languages.html"
URLS = (f"https://{PAGE}",)
STRONG_SETTINGS = {"fingerprinting": {"level": STRONG}}

# The script that Windows sorts the optional fonts of a language under.
SCRIPTS = {"ja": "JAPANESE", "ko": "KOREAN", "he": "HEBREW", "am": "ETHIOPIC"}

RUNS.update({
    "languages-off": Run(URLS, ALL_OFF, languages=("en-US",)),
    "languages-en": Run(URLS, languages=("en-US",)),
    "languages-ja": Run(URLS, languages=("ja",)),
    "languages-several": Run(URLS, languages=("en-US", "he", "ko", "am")),
    "languages-en-strong": Run(URLS, languages=("en-US",), settings=STRONG_SETTINGS),
    "languages-ja-strong": Run(URLS, languages=("ja",), settings=STRONG_SETTINGS),
    "languages-fr-strong": Run(URLS, languages=("fr",), settings=STRONG_SETTINGS),
})


def probe(log: Log) -> dict[str, Any]:
    result = log.reports[PAGE]
    if "error" in result:
        raise Broken(f"the language probe failed: {result['error']}")
    return result


def visible_fonts(log: Log) -> dict[str, set[str]]:
    """The optional fonts that each way of looking for them finds."""
    return {way: set(found) for way, found in probe(log)["visible"].items()}


def fonts_of(*languages: str) -> set[str]:
    return {font for font, script in optional_fonts().items()
            if script in {SCRIPTS[language] for language in languages}}


def drawn(log: Log) -> Iterator[tuple[str, dict[str, Any]]]:
    for context, scripts in probe(log)["drawn"].items():
        for script, result in scripts.items():
            yield f"{script} text ({context})", result


def font_that_drew(look: str, unprotected: dict[str, Any]) -> str | None:
    """The always installed font with this look if there is one, or else an optional
    one. Without protection, pages can use all of them by name."""
    matches = [font for font, font_look in unprotected["fonts"].items()
               if font_look == look]
    return next((font for font in matches if font not in optional_fonts()),
                matches[0] if matches else None)


def require_fonts(off: Log, *languages: str) -> None:
    if not optional_fonts():
        raise Skipped("no optional fonts are installed here")
    for language in languages:
        if not fonts_of(language):
            raise Skipped(f"the optional fonts for {language!r} are not installed here")
    if not all(visible_fonts(off).values()):
        raise Broken("the probe finds no optional font")


def expect_hidden(off: Log, log: Log, *spoken: str) -> None:
    require_fonts(off)
    for way, found in visible_fonts(log).items():
        if unexpected := found - fonts_of(*spoken):
            raise Failed(f"{way} finds {len(unexpected)} optional fonts of other "
                         f"languages, such as {min(unexpected)}")


def expect_kept(off: Log, log: Log, *spoken: str) -> None:
    require_fonts(off)
    if not fonts_of(*spoken):
        raise Skipped(f"no optional fonts for {', '.join(spoken)} are installed here")
    for way, found in visible_fonts(off).items():
        if missing := (found & fonts_of(*spoken)) - visible_fonts(log)[way]:
            raise Failed(f"{way} doesn't find {len(missing)} fonts of the user's own "
                         f"languages, such as {min(missing)}")


# Fonts by name --------------------------------------------------------------------

@protection("languages/other-languages-fonts-hidden", "languages-off", "languages-en")
def fonts_hidden(off: Log, english: Log) -> None:
    expect_hidden(off, english)


@protection("languages/only-own-fonts-visible", "languages-off", "languages-ja",
            "languages-several")
def only_own_fonts(off: Log, japanese: Log, several: Log) -> None:
    expect_hidden(off, japanese, "ja")
    expect_hidden(off, several, "he", "ko", "am")


@control("languages/own-fonts-kept", "languages-off", "languages-ja")
def own_fonts_kept(off: Log, japanese: Log) -> None:
    expect_kept(off, japanese, "ja")


@control("languages/fonts-of-several-languages-kept", "languages-off",
         "languages-several")
def several_languages_fonts_kept(off: Log, several: Log) -> None:
    expect_kept(off, several, "he", "ko", "am")


# Fonts that the browser picks -----------------------------------------------------

@protection("languages/fallback-does-not-reveal-fonts", "languages-off",
            "languages-en")
def fallback_hides_fonts(off: Log, english: Log) -> None:
    require_fonts(off)
    unprotected = dict(drawn(off))
    if not any(font_that_drew(result["fallback"], result) in optional_fonts()
               for result in unprotected.values()):
        raise Skipped("the browser doesn't pick any of the optional fonts here")
    for what, result in drawn(english):
        font = font_that_drew(result["fallback"], unprotected[what])
        if font in optional_fonts():
            raise Failed(f"{what} is drawn with {font}")


@protection("languages/generic-families-do-not-reveal-fonts", "languages-off",
            "languages-en")
def generic_families_hide_fonts(off: Log, english: Log) -> None:
    require_fonts(off)
    used_optional_font = False
    for language, sizes in probe(off)["sizes"].items():
        always = {size for font, size in sizes.items() if font not in optional_fonts()}
        # Only sizes that no other font has tell anything.
        telling = {size: font for font, size in sizes.items()
                   if font in optional_fonts() and size not in always}
        used_optional_font |= any(
            size in telling for size in probe(off)["generic"][language].values())
        for family, size in probe(english)["generic"][language].items():
            if size in telling:
                raise Failed(f"{family} on a page in {language!r} is {telling[size]}")
    if not used_optional_font:
        raise Skipped("no generic family is an optional font here")


@control("languages/text-stays-readable", "languages-off", "languages-en",
         "languages-ja", "languages-several")
def text_is_readable(off: Log, *on: Log) -> None:
    for log in (off, *on):
        for what, result in drawn(log):
            if result["fallback"] in (result["blank"], result["missing"]):
                raise Failed(f"{what} is not drawn")


@control("languages/own-language-looks-the-same", "languages-off", "languages-ja")
def own_language_is_unchanged(off: Log, japanese: Log) -> None:
    require_fonts(off, "ja")
    unprotected = dict(drawn(off))
    for what, result in drawn(japanese):
        if what.startswith("Japanese"):
            expect_equal(font_that_drew(result["fallback"], unprotected[what]),
                         font_that_drew(unprotected[what]["fallback"],
                                        unprotected[what]), f"font for {what}")


# Voices ---------------------------------------------------------------------------

def voice_languages(log: Log) -> set[str]:
    """The languages of the voices from Windows."""
    return {voice["lang"] for voice in probe(log)["voices"] if voice["isLocal"]}


@protection("languages/other-languages-voices-hidden", "languages-off",
            "languages-en-strong", "languages-ja-strong", "languages-fr-strong")
def voices_hidden(off: Log, english: Log, japanese: Log, french: Log) -> None:
    installed = voice_languages(off)
    if len(installed) < 2:
        raise Skipped("there are no voices of several languages here")
    for log, language in ((english, "en-US"), (japanese, "ja-JP"), (french, "fr-FR")):
        if language in installed:
            expect_equal(voice_languages(log), {language},
                         f"languages of the voices for a user who speaks {language}")


@protection("languages/voices-of-chrome-are-listed", "languages-off", "languages-en",
            "languages-en-strong", "languages-ja-strong", "languages-fr-strong")
def chrome_voices_listed(*logs: Log) -> None:
    """They come after the voices of Windows, as in Chrome."""
    for log in logs:
        voices = probe(log)["voices"]
        remote = [voice["name"] for voice in voices if not voice["isLocal"]]
        expect_equal(len(remote), 19, "number of voices that come with Chrome")
        expect_equal([voice["name"] for voice in voices[-len(remote):]], remote,
                     "voices at the end of the list")


@control("languages/there-is-a-default-voice", "languages-off", "languages-en-strong",
         "languages-ja-strong", "languages-fr-strong")
def has_default_voice(off: Log, *on: Log) -> None:
    if not probe(off)["voices"]:
        raise Skipped("no voices are installed here")
    for log in on:
        defaults = [voice for voice in probe(log)["voices"] if voice["isDefault"]]
        expect_equal(len(defaults), 1, "number of default voices")


@control("languages/standard-keeps-all-voices", "languages-off", "languages-en")
def standard_keeps_voices(off: Log, english: Log) -> None:
    expect_equal(probe(english)["voices"], probe(off)["voices"], "voices")


@control("languages/lists-have-no-unknown-fonts", "languages-off")
def lists_are_consistent(off: Log) -> None:
    """The lists of the tests and of the browser must be about the same fonts."""
    if ALWAYS in optional_fonts().values() or not always_installed_fonts():
        raise Broken("the tests misread the list of Windows fonts")
