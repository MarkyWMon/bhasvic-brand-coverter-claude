"""End-to-end: build a messy Word file, convert it, and check the results."""
import zipfile
from pathlib import Path

import pytest
from docx import Document
from docx.shared import Pt, RGBColor

from converter.pipeline import IngestError, convert


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    d = tmp_path_factory.mktemp("job")
    doc = Document()
    p = doc.add_paragraph(); r = p.add_run("Safeguarding Policy"); r.bold = True; r.font.size = Pt(24)
    doc.add_paragraph("This policy applies to all staff.").runs[0].font.color.rgb = RGBColor(0, 0, 255)
    doc.add_heading("Who it covers", 1)
    doc.add_paragraph("Students", style="List Bullet")
    t = doc.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "Role", "Name", "DSL", "Jo"
    src = d / "messy.docx"; doc.save(src)
    return convert(src, d / "out"), d / "out"


def test_all_blocking_checks_pass(result):
    report, _ = result
    failed = [c for c in report["checks"] if c["blocking"] and not c["pass"]]
    assert not failed, failed


def test_no_direct_colour_survives(result):
    report, out = result
    xml = zipfile.ZipFile(out / report["docx"]).read("word/document.xml").decode()
    assert "0000FF" not in xml and "w:sz " not in xml


def test_fonts_embedded(result):
    report, out = result
    names = zipfile.ZipFile(out / report["docx"]).namelist()
    assert any(n.startswith("word/fonts/") for n in names)


def test_rejects_other_types(tmp_path):
    f = tmp_path / "x.txt"; f.write_text("hi")
    with pytest.raises(IngestError):
        convert(f, tmp_path / "o")
