import gzip
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
os.environ.update(NEO_DATA_DIR=tempfile.mkdtemp(prefix="neo-test-"), NEO_EMBEDDED_WORKER="false", NEO_LOGIN_RATE_PER_MINUTE="100000", NEO_ENV="development", NEO_DATABASE_URL="",
                  NEO_LLM_PROVIDER="none", NEO_ALLOW_EXTERNAL_LLM="false", NEO_MASTER_KEY="", NEO_MAX_UPLOAD_MB="512")

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from scipy import ndimage as ndi  # noqa: E402

from app import models as m  # noqa: E402
from app import worker  # noqa: E402
from app.db import Base, Session, engine  # noqa: E402
from app.main import app  # noqa: E402
from clinical_rag.index import seed  # noqa: E402
from inference import engine as infer  # noqa: E402
from ml.preprocessing.synthetic import Lesion, make_case, rigid_matrix  # noqa: E402
from security.auth import ROLES, hash_pw, limiter  # noqa: E402

PW = "Test-Password-2026"
LESIONS = [Lesion((30, -24, 30), 11.5, "ring", 7, 1.5, .45, 1), Lesion((-28, 18, 26), 8, "ring", 5, 1.45, .5, 2)]
FOLLOW = [Lesion((30, -24, 30), 8.0, "ring", 4, 1.45, .5, 1), LESIONS[1], Lesion((-34, -44, 22), 7, "ring", 4, 1.5, .45, 5)]


@pytest.fixture(scope="session", autouse=True)
def database():
    Base.metadata.create_all(engine)
    with Session() as db:
        for k, v in ROLES.items():
            db.add(m.Role(name=k, permissions=v))
        for i, o in enumerate(("Hospital A", "Hospital B")):
            org = m.Organization(name=o)
            db.add(org)
            db.flush()
            for role in ROLES:
                db.add(m.User(org_id=org.id, email=f"{role}{i}@test.example.com", name=f"{role} {i}", role=role, password_hash=hash_pw(PW), status="active", email_verified=True))
        db.commit()
        seed(db)


@pytest.fixture(autouse=True)
def fresh_limits():
    limiter.hits.clear()


@pytest.fixture(scope="session")
def client():
    return TestClient(app)


class Api:
    def __init__(self, client, email):
        r = client.post("/api/auth/login", json={"email": email, "password": PW})
        assert r.status_code == 200, r.text
        self.c, self.h = client, {"Authorization": f"Bearer {r.json()['access_token']}"}
        self.user = r.json()["user"]

    def __call__(self, method, path, code=200, **kw):
        r = self.c.request(method, "/api" + path, headers=self.h, **kw)
        assert r.status_code == code, f"{method} {path}: {r.status_code} {r.text[:400]}"
        return r.json() if r.content and "json" in r.headers.get("content-type", "") else r


@pytest.fixture(scope="session")
def doc(client):
    return Api(client, "clinician0@test.example.com")


@pytest.fixture(scope="session")
def other(client):
    return Api(client, "clinician1@test.example.com")


@pytest.fixture(scope="session")
def admin(client):
    return Api(client, "admin0@test.example.com")


@pytest.fixture(scope="session")
def patient(client):
    return Api(client, "patient0@test.example.com")


@pytest.fixture(scope="session")
def scans():
    mk = lambda **k: make_case(spacing=2.0, noise=.015, deform_mm=4, anatomy_seed=70, **k)  # noqa: E731
    return {"base": mk(seed=1, lesions=LESIONS), "follow": mk(seed=2, lesions=FOLLOW, motion=rigid_matrix((4, -3, 5), (3, -4, 2))), "clear": mk(seed=3, lesions=[])}


def nii(case) -> bytes:
    import nibabel as nib

    return gzip.compress(nib.Nifti1Image((case.image * 2000).astype(np.int16), case.affine).to_bytes(), 1)


def upload(api, case_id, blobs, date="2026-05-01", code=201, **kw):
    b = {"case_id": case_id, "files": [{"name": "x", "size": len(x)} for x in blobs], "modality": "MR", "sequence": "T1CE", "study_date": date, "consent_confirmed": True, **kw}
    up = api("POST", "/uploads", 201, json=b)
    for i, x in enumerate(blobs):
        for n in range(up["files"][i]["chunks"]):
            api("PUT", f"/uploads/{up['id']}/{i}/{n}", 204, content=x[n * up["chunk_size"]:(n + 1) * up["chunk_size"]])
    return api("POST", f"/uploads/{up['id']}/complete", code)


_n = iter(range(1, 9999))


def new_case(api, consent=True, **hist):
    c = api("POST", "/cases", 201, json={"pseudonym": f"T-{next(_n):04d}", "age": 34, "sex": "female"})
    if consent:
        api("POST", f"/cases/{c['id']}/consents", 201, json={"scope": "clinical_ai", "granted": True})
    if hist:
        api("PUT", f"/cases/{c['id']}/history", json=hist)
    return c["id"]


def drain():
    while j := worker.claim():
        worker.run(j)


@pytest.fixture
def stub_models(monkeypatch, scans):
    """Replaces the networks with the known synthetic labels, so workflow tests are fast and deterministic."""
    state = {"agreement": 0.9, "agreement_again": None, "score": .95, "looks": [], "ood": False, "labels": scans["base"].labels}

    def predict(series, brain, sp, second_opinion=True, thorough=False):
        state["series"] = sorted(series)
        state["looks"].append(thorough)
        y = state["labels"]
        les = (y == 2).astype(np.float32) * state["score"]
        r = {"lesion": les, "enhancing": les * ~ndi.binary_erosion(y == 2, iterations=2), "edema": (y == 1).astype(np.float32) * .9, "std": les * .02, "ood": {"checked": True, "distance": 1.0, "threshold": 5.0, "out_of_distribution": state["ood"]}, "frame": None}
        if second_opinion:
            r |= {"second": les, "agreement_dice": state["agreement_again"] if thorough and state["agreement_again"] is not None else state["agreement"]}
        return r

    def predict_picture(v):
        head = v > 20
        les = np.zeros(v.shape, np.float32)
        r, c = (int(x.mean()) for x in np.nonzero(head))
        les[r - 12:r + 12, c + 50:c + 74] = .9
        return {"lesion": les, "std": les * .02, "head": head, "ood": {"checked": True, "distance": .5, "threshold": 1.0, "out_of_distribution": state["ood"]}}

    monkeypatch.setattr(infer, "predict_picture", predict_picture)
    monkeypatch.setattr(infer, "predict", predict)
    monkeypatch.setattr(infer, "Frame", lambda *a: None)
    monkeypatch.setattr(infer, "attention_map", lambda fr, p: p)
    monkeypatch.setattr(infer, "registry", lambda: {n: {"version": "stub", "training_data": "stub", "sha256": "0" * 64} for n in (infer.PRIMARY, infer.SECOND, infer.PICTURE)})
    return state


def analyse(api, study):
    j = api("POST", "/jobs", 201, json={"study_id": study})
    drain()
    return api("GET", f"/jobs/{j['id']}")


def go_on(api, job, action="continue", reason="Checked"):
    api("POST", f"/jobs/{job['id']}/review", json={"action": action, "reason": reason})
    drain()
    return api("GET", f"/jobs/{job['id']}")


def correct(api, job, **kw):
    api("POST", f"/jobs/{job['id']}/correct", json=kw)
    drain()
    return api("GET", f"/jobs/{job['id']}")


def approve(api, job, **kw):
    r = api("GET", f"/reports/{job['report_id']}")
    api("POST", f"/reports/{job['report_id']}/decision", json={"decision": "approve", "version": r["version"], **kw})
    drain()
    return api("GET", f"/jobs/{job['id']}")
