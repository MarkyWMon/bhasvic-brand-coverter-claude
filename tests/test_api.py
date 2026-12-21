import importlib
import os

from fastapi.testclient import TestClient


def client(tmp_path, mode="header"):
    os.environ.update(AUTH_MODE=mode, DATA_DIR=str(tmp_path))
    import app.auth, app.storage, app.jobs, app.main
    for m in (app.auth, app.storage, app.jobs, app.main):
        importlib.reload(m)
    return TestClient(app.main.app)


def test_sign_in_required(tmp_path):
    c = client(tmp_path)
    assert c.get("/api/jobs").status_code == 401
    assert c.get("/api/jobs", headers={"x-forwarded-email": "someone@gmail.com"}).status_code == 403
    assert c.get("/api/jobs", headers={"x-forwarded-email": "staff@bhasvic.ac.uk"}).status_code == 200


def test_wrong_file_type(tmp_path):
    c = client(tmp_path)
    r = c.post("/api/jobs", headers={"x-forwarded-email": "a@bhasvic.ac.uk"}, files={"files": ("a.txt", b"x")})
    assert r.status_code == 415


def test_users_cannot_see_each_others_jobs(tmp_path):
    c = client(tmp_path)
    a = {"x-forwarded-email": "a@bhasvic.ac.uk"}; b = {"x-forwarded-email": "b@bhasvic.ac.uk"}
    job = c.post("/api/jobs", headers=a, files={"files": ("x.pdf", b"%PDF-1.4 broken")}).json()[0]
    assert c.get(f"/api/jobs/{job['id']}", headers=b).status_code == 404
    assert c.get("/api/jobs", headers=b).json() == []
