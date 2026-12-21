"""The six-step pipeline. Each step writes its output to the job folder so a
failure can be inspected and re-run from that step."""
import json
import re
import shutil
import time
import zipfile
from pathlib import Path

import pymupdf

from . import checks
from .extract_docx import extract_docx
from .fontcheck import require_brand_fonts
from .extract_pdf import extract_pdf
from .pdf import to_pdf
from .render import render
from .rules import normalise

MAX_BYTES = 25 * 1024 * 1024
MAX_PAGES = 50


class IngestError(ValueError):
    pass


def safe_stem(name: str) -> str:
    s = re.sub(r"[^\w\-. ]+", "", Path(name).stem).strip().replace(" ", "_")
    return s[:80] or "document"


def ingest(src: Path, job: Path) -> Path:
    ext = src.suffix.lower()
    if ext not in (".docx", ".pdf"):
        raise IngestError(f"'{src.name}' is not a Word (.docx) or PDF file.")
    if src.stat().st_size > MAX_BYTES:
        raise IngestError(f"'{src.name}' is over 25 MB.")
    if ext == ".pdf":
        d = pymupdf.open(str(src))
        if d.needs_pass:
            raise IngestError(f"'{src.name}' is password-protected.")
        if sum(len(p.get_text().strip()) for p in d) < 20 * max(1, d.page_count) and d.page_count:
            raise IngestError(f"'{src.name}' looks like a scanned PDF (no text layer). Scanned files need OCR, planned for phase 2.")
    else:
        try:
            with zipfile.ZipFile(src) as z:
                z.getinfo("word/document.xml")
        except Exception:
            raise IngestError(f"'{src.name}' is not a valid Word file, or it is password-protected.")
    job.mkdir(parents=True, exist_ok=True)
    dst = job / f"01_source{ext}"
    shutil.copy2(src, dst)
    return dst


def thumbs(pdf: Path, out_dir: Path, prefix: str, max_pages=6, dpi=50):
    out_dir.mkdir(parents=True, exist_ok=True)
    names = []
    d = pymupdf.open(str(pdf))
    for i in range(min(max_pages, d.page_count)):
        n = f"{prefix}_{i+1}.png"
        d[i].get_pixmap(dpi=dpi).save(out_dir / n)
        names.append(n)
    return names, d.page_count


def convert(src: Path, job: Path, progress=lambda step: None) -> dict:
    t0 = time.time()
    src = Path(src)
    progress("ingest")
    fonts = require_brand_fonts()
    source = ingest(src, job)
    stem = safe_stem(src.name)
    progress("extract")
    if source.suffix == ".pdf":
        extracted = extract_pdf(source, job)
    else:
        extracted = extract_docx(source, job)
    (job / "02_extract.json").write_text(json.dumps(extracted, indent=1, default=str))
    progress("normalise")
    model = normalise(extracted)
    if not model["title"]:
        model["title"] = Path(src.name).stem.replace("_", " ")
    (job / "03_model.json").write_text(json.dumps(model, indent=1, default=str))
    progress("render")
    out_docx = job / f"{stem} (BHASVIC brand).docx"
    notes = render(model, job / "images", out_docx)
    if fonts["backup_missing"]:
        notes.append("Backup fonts not installed on this server: " + ", ".join(fonts["backup_missing"]))
    nfig = sum(1 for b in model["blocks"] if b.get("figure"))
    if nfig:
        notes.append(f"{nfig} diagram(s) drawn with shapes were kept as pictures, so they still use the old colours "
                     "and their text can't be edited. Redraw them if they need to match the brand.")
    progress("pdf")
    out_pdf = to_pdf(out_docx, job)
    progress("check")
    report = checks.run_all(source, extracted, model, out_docx, out_pdf)
    # Before/after previews
    before_pdf = source
    if source.suffix == ".docx":
        before_pdf = to_pdf(source, job / "before_pdf")
    report["preview_before"], report["pages_before"] = thumbs(before_pdf, job / "preview", "before")
    report["preview_after"], report["pages_after"] = thumbs(out_pdf, job / "preview", "after")
    report.update({
        "source": src.name, "title": model["title"], "doc_type": model["doc_type"],
        "docx": out_docx.name, "pdf": out_pdf.name, "notes": notes,
        "layout_flags": model["layout_flags"], "needs_manual_redesign": bool(model["layout_flags"]),
        "dropped": len(extracted.get("dropped", [])), "seconds": round(time.time() - t0, 1),
        "uncertain": [i for i, b in enumerate(model["blocks"]) if b.get("uncertain")],
    })
    (job / "06_report.json").write_text(json.dumps(report, indent=1))
    progress("done")
    return report
