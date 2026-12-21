"""Loads brand values. Every font, size and colour used anywhere comes from here."""
import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRAND = ROOT / "brand"


@lru_cache
def tokens() -> dict:
    return json.loads((BRAND / "tokens.json").read_text(encoding="utf-8"))


def colour(name: str) -> str:
    return tokens()["colours"][name]


def font(key: str) -> str:
    return tokens()["fonts"][key]


def brand_font_families() -> set[str]:
    return set(tokens()["font_files"].keys())


def template_path() -> Path:
    return BRAND / "bhasvic-brand.dotx"


def template_docx_path() -> Path:
    return BRAND / "bhasvic-brand-template.docx"
