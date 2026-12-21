"""Where uploads and results live. Local disk (a Docker volume) by default.
Swap this module for cloud storage without touching the converter."""
import os
import shutil
import time
from pathlib import Path

ROOT = Path(os.environ.get("DATA_DIR", "/data")).resolve()
RETENTION_HOURS = float(os.environ.get("RETENTION_HOURS", "24"))


def job_dir(job_id: str) -> Path:
    p = (ROOT / "jobs" / job_id).resolve()
    if ROOT not in p.parents:
        raise ValueError("bad job id")
    return p


def cleanup():
    """Delete jobs older than RETENTION_HOURS."""
    cutoff = time.time() - RETENTION_HOURS * 3600
    base = ROOT / "jobs"
    if not base.exists():
        return 0
    n = 0
    for d in base.iterdir():
        if d.is_dir() and d.stat().st_mtime < cutoff:
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    return n
