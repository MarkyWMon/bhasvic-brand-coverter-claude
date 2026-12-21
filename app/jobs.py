"""Job queue: a small in-process worker pool. Swap for Cloud Tasks / Redis later
without touching the converter."""
import json
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from converter.pipeline import IngestError, convert

from . import storage

WORKERS = int(os.environ.get("JOB_WORKERS", "2"))
MAX_ACTIVE_PER_USER = int(os.environ.get("MAX_ACTIVE_PER_USER", "20"))
_pool = ThreadPoolExecutor(max_workers=WORKERS)
_lock = threading.Lock()


def _meta_path(job_id):
    return storage.job_dir(job_id) / "job.json"


def save(meta):
    p = _meta_path(meta["id"])
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(meta))
    tmp.replace(p)


def load(job_id):
    try:
        return json.loads(_meta_path(job_id).read_text())
    except (FileNotFoundError, ValueError):
        return None


def list_for(user):
    base = storage.ROOT / "jobs"
    out = []
    if base.exists():
        for d in base.iterdir():
            m = load(d.name)
            if m and m["owner"] == user:
                out.append(m)
    return sorted(out, key=lambda m: m["created"], reverse=True)


def active_count(user):
    return sum(1 for m in list_for(user) if m["status"] in ("queued", "running"))


def submit(user, filename, data: bytes, rel_folder=""):
    job_id = uuid.uuid4().hex
    d = storage.job_dir(job_id)
    (d / "upload").mkdir(parents=True)
    safe = Path(filename).name
    src = d / "upload" / safe
    src.write_bytes(data)
    meta = {"id": job_id, "owner": user, "filename": safe, "folder": rel_folder, "status": "queued",
            "step": "queued", "created": time.time(), "report": None, "error": None}
    save(meta)
    _pool.submit(_run, job_id)
    return meta


def _run(job_id):
    meta = load(job_id)
    d = storage.job_dir(job_id)

    def progress(step):
        meta["step"] = step
        meta["status"] = "running" if step != "done" else meta["status"]
        save(meta)

    try:
        report = convert(d / "upload" / meta["filename"], d / "out", progress)
        meta.update(status="done", step="done", report=report)
    except IngestError as e:
        meta.update(status="error", error=str(e))
    except Exception as e:  # keep the worker alive, show a plain message
        meta.update(status="error", error=f"Conversion failed ({type(e).__name__}). The file has been kept for checking.")
    save(meta)
