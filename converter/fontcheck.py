"""Start-up check: are the brand and backup fonts installed where LibreOffice can see them?"""
import shutil
import subprocess
from functools import lru_cache

from .tokens import brand_font_families, tokens


@lru_cache
def installed_families() -> frozenset:
    if not shutil.which("fc-list"):
        return frozenset()
    out = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout
    return frozenset(f.strip() for line in out.splitlines() for f in line.split(","))


def font_status() -> dict:
    have = installed_families()
    brand = sorted(brand_font_families() - have)
    backup = sorted({f["family"] for f in tokens()["fallback_fonts"]} - have)
    return {"brand_missing": brand, "backup_missing": backup, "ok": not brand}


def require_brand_fonts():
    s = font_status()
    if s["brand_missing"]:
        raise RuntimeError("The brand fonts aren't installed on this server: " + ", ".join(s["brand_missing"])
                           + ". Install the files in brand/fonts (the Docker image does this) and try again.")
    return s
