"""Which characters the brand fonts can show, and which backup font to use for the rest.

Backup fonts are applied through character styles from the template (never as direct
formatting), and only to the exact characters the brand fonts lack. The wording is
never changed.
"""
import unicodedata
from functools import lru_cache

from fontTools.ttLib import TTFont

from .tokens import BRAND, tokens


@lru_cache
def _cmap(filename: str) -> frozenset:
    return frozenset(TTFont(BRAND / "fonts" / filename, lazy=True).getBestCmap())


def brand_cmap(heading: bool) -> frozenset:
    files = tokens()["font_files"]
    fam = tokens()["fonts"]["heading" if heading else "body"]
    faces = files[fam]
    return _cmap(faces.get("regular") or faces.get("bold"))


def fallbacks():
    return [(f["style"], f["family"], _cmap(f["files"]["regular"])) for f in tokens()["fallback_fonts"]]


def _always_ok(ch: str) -> bool:
    return ch in "\t\n\r" or unicodedata.category(ch) in ("Zs", "Cc", "Cf")


def style_for(ch: str, heading: bool):
    """None = brand font is fine; a style name = use that backup; '' = nothing covers it."""
    cp = ord(ch)
    if _always_ok(ch) or cp in brand_cmap(heading):
        return None
    for style, _fam, cmap in fallbacks():
        if cp in cmap:
            return style
    return ""


def split(text: str, heading: bool):
    """Split text into (segment, style) pieces. style None = brand font."""
    out = []
    for ch in text:
        st = style_for(ch, heading)
        st = None if st == "" else st
        if out and out[-1][1] == st:
            out[-1][0] += ch
        else:
            out.append([ch, st])
    return [(s, st) for s, st in out]


def uncovered(text: str, heading: bool) -> set:
    return {ch for ch in text if style_for(ch, heading) == ""}
