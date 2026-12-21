"""Render the branded .docx to a tagged PDF with headless LibreOffice."""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

EXPORT = {
    "UseTaggedPDF": {"type": "boolean", "value": "true"},
    "ExportBookmarks": {"type": "boolean", "value": "true"},
    "EmbedStandardFonts": {"type": "boolean", "value": "true"},
    "UseLosslessCompression": {"type": "boolean", "value": "false"},
    "Quality": {"type": "long", "value": "90"},
    "PDFUACompliance": {"type": "boolean", "value": "true"},
    "DisplayPDFDocumentTitle": {"type": "boolean", "value": "true"},
}


def to_pdf(docx: Path, out_dir: Path, timeout=180) -> Path:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice (soffice) is not installed")
    profile = tempfile.mkdtemp(prefix="lo-profile-")  # own profile: safe to run jobs in parallel
    try:
        cmd = [soffice, f"-env:UserInstallation=file://{profile}", "--headless", "--norestore",
               "--convert-to", "pdf:writer_pdf_Export:" + json.dumps(EXPORT), "--outdir", str(out_dir), str(docx)]
        subprocess.run(cmd, check=True, capture_output=True, timeout=timeout, env={**os.environ, "HOME": profile})
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    pdf = out_dir / (docx.stem + ".pdf")
    if not pdf.exists():
        raise RuntimeError("LibreOffice did not produce a PDF")
    return pdf
