"""Characters the brand fonts lack get an approved backup font; nothing is lost or blocked."""
import zipfile

import pytest
from docx import Document

from converter import glyphs
from converter.pipeline import convert


def test_split_marks_only_missing_characters():
    parts = glyphs.split("Pay £13 → здраве ■ ok", heading=False)
    styles = {seg: st for seg, st in parts}
    assert styles.get("→") == "Fallback Math"
    assert styles.get("здраве") == "Fallback Text"
    assert styles.get("■") == "Fallback Symbols"
    assert "".join(seg for seg, _ in parts) == "Pay £13 → здраве ■ ok"


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    d = tmp_path_factory.mktemp("fb")
    doc = Document()
    doc.add_heading("Ελληνικά and Русский heading", 1)
    doc.add_paragraph("Step 1 → Step 2 ↓ done ✓ ■ and an emoji 😀 at the end.")
    src = d / "symbols.docx"; doc.save(src)
    return convert(src, d / "out"), d / "out"


def test_converts_and_passes(result):
    report, _ = result
    failed = [c for c in report["checks"] if c["blocking"] and not c["pass"]]
    assert not failed, failed


def test_backup_fonts_embedded_and_noted(result):
    report, out = result
    z = zipfile.ZipFile(out / report["docx"])
    table = z.read("word/fontTable.xml").decode()
    assert "Noto Sans" in table and "embedRegular" in table
    assert any("backup font" in n for n in report["notes"])
    assert any("😀" in n for n in report["notes"])  # nothing covers emoji: flagged, not dropped
    assert "😀" in z.read("word/document.xml").decode()
