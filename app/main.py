"""Web app: upload, progress, checks, before/after preview, download."""
import io
import os
import threading
import time
import zipfile
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import jobs, storage
from .auth import current_user

MAX_BYTES = 25 * 1024 * 1024
app = FastAPI(title="BHASVIC brand converter", docs_url=None, redoc_url=None)
STATIC = Path(__file__).parent / "static"


def _janitor():
    while True:
        try:
            storage.cleanup()
        except Exception:
            pass
        time.sleep(1800)


threading.Thread(target=_janitor, daemon=True).start()


def _owned(job_id, user):
    m = jobs.load(job_id)
    if not m or m["owner"] != user:
        raise HTTPException(404, "Job not found")
    return m


@app.get("/api/me")
def me(user: str = Depends(current_user)):
    return {"email": user}


@app.post("/api/jobs")
async def create(files: list[UploadFile] = File(...), paths: list[str] = Form(default=[]),
                 user: str = Depends(current_user)):
    if jobs.active_count(user) + len(files) > jobs.MAX_ACTIVE_PER_USER:
        raise HTTPException(429, f"You can have up to {jobs.MAX_ACTIVE_PER_USER} documents converting at once. Please wait for some to finish.")
    created = []
    for i, f in enumerate(files):
        name = Path(f.filename or "document").name
        if Path(name).suffix.lower() not in (".docx", ".pdf"):
            raise HTTPException(415, f"'{name}' is not a Word (.docx) or PDF file.")
        data = await f.read()
        if len(data) > MAX_BYTES:
            raise HTTPException(413, f"'{name}' is over 25 MB.")
        rel = str(Path(paths[i]).parent) if i < len(paths) and paths[i] else ""
        created.append(jobs.submit(user, name, data, "" if rel == "." else rel))
    return created


@app.get("/api/jobs")
def list_jobs(user: str = Depends(current_user)):
    return jobs.list_for(user)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str, user: str = Depends(current_user)):
    return _owned(job_id, user)


@app.get("/api/jobs/{job_id}/files/{name}")
def get_file(job_id: str, name: str, user: str = Depends(current_user)):
    m = _owned(job_id, user)
    r = m.get("report") or {}
    if name not in (r.get("docx"), r.get("pdf")):
        raise HTTPException(404)
    return FileResponse(storage.job_dir(job_id) / "out" / name, filename=name)


@app.get("/api/jobs/{job_id}/preview/{name}")
def preview(job_id: str, name: str, user: str = Depends(current_user)):
    m = _owned(job_id, user)
    r = m.get("report") or {}
    if name not in r.get("preview_before", []) + r.get("preview_after", []):
        raise HTTPException(404)
    return FileResponse(storage.job_dir(job_id) / "out" / "preview" / name, media_type="image/png")


@app.get("/api/download-all")
def download_all(user: str = Depends(current_user)):
    """Every finished file as one zip, keeping the uploaded folder structure."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for m in jobs.list_for(user):
            r = m.get("report")
            if m["status"] != "done" or not r:
                continue
            for n in (r["docx"], r["pdf"]):
                z.write(storage.job_dir(m["id"]) / "out" / n, str(Path(m.get("folder") or "") / n))
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": 'attachment; filename="bhasvic-branded.zip"'})


@app.get("/healthz")
def health():
    from converter.fontcheck import font_status
    return {"ok": True, "fonts": font_status()}


app.mount("/fonts", StaticFiles(directory=Path(__file__).parent.parent / "brand" / "fonts"), name="fonts")
app.mount("/logo", StaticFiles(directory=Path(__file__).parent.parent / "brand" / "logos"), name="logo")
app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
