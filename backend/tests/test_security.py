"""Authentication, authorisation, tenant isolation, privacy and audit."""
import pyotp
import pytest
from conftest import PW, Api, new_case, nii, upload
from sqlalchemy import select, text

from app import models as m
from app.config import settings
from app.db import Session
from security import audit


def test_login_errors_do_not_reveal_accounts(client):
    a = client.post("/api/auth/login", json={"email": "clinician0@test.example.com", "password": "wrong-password-1"})
    b = client.post("/api/auth/login", json={"email": "nobody@test.example.com", "password": "wrong-password-1"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_passwords_use_argon2id():
    with Session() as db:
        assert all(h.startswith("$argon2id$") for h in db.scalars(select(m.User.password_hash)))


def test_lockout_after_repeated_failures(client):
    for _ in range(6):
        client.post("/api/auth/login", json={"email": "technician1@test.example.com", "password": "x"})
    assert client.post("/api/auth/login", json={"email": "technician1@test.example.com", "password": PW}).status_code == 429


def test_rate_limit(client, monkeypatch):
    monkeypatch.setattr(settings(), "login_rate_per_minute", 3)
    codes = [client.post("/api/auth/login", json={"email": "no@test.example.com", "password": "x"}).status_code for _ in range(5)]
    assert codes[-1] == 429


def test_refresh_rotation_and_reuse_detection(client):
    r = client.post("/api/auth/login", json={"email": "clinician1@test.example.com", "password": PW})
    old = r.cookies["neo_refresh"]
    assert "HttpOnly" in r.headers["set-cookie"] and "samesite=strict" in r.headers["set-cookie"].lower()
    assert client.post("/api/auth/refresh", cookies={"neo_refresh": old}).status_code == 403  # no custom header
    r2 = client.post("/api/auth/refresh", headers={"X-Neo": "1"})
    assert r2.status_code == 200
    new = r2.cookies["neo_refresh"]
    assert new != old
    with Session() as db:  # age the used token past the grace period
        db.execute(text("UPDATE auth_tokens SET used_at='2020-01-01 00:00:00.000000' WHERE used_at IS NOT NULL"))
        db.commit()
    client.cookies.clear()
    assert client.post("/api/auth/refresh", headers={"X-Neo": "1"}, cookies={"neo_refresh": old}).status_code == 401
    assert client.post("/api/auth/refresh", headers={"X-Neo": "1"}, cookies={"neo_refresh": new}).status_code == 401  # whole family ended
    client.cookies.clear()


def _last_token():
    f = sorted((settings().data_dir / "outbox").iterdir())[-1]
    assert f.stat().st_mode & 0o077 == 0
    return f.read_text().split("Token: ")[1].strip()


def test_registration_verification_activation_and_reset(client, admin):
    b = {"email": "new@test.example.com", "name": "New Doctor", "password": "Long-Enough-Pass-1", "organization": "Hospital A"}
    assert client.post("/api/auth/register", json={**b, "password": "short"}).status_code == 422
    assert client.post("/api/auth/register", json=b).status_code == 202
    tok = _last_token()
    row = next(u for u in admin("GET", "/admin/users")["items"] if u["email"] == b["email"])
    admin("PATCH", f"/admin/users/{row['id']}", 409, json={"status": "active"})  # email not verified
    assert client.post("/api/auth/verify-email", json={"token": tok}).status_code == 200
    assert client.post("/api/auth/verify-email", json={"token": tok}).status_code == 400  # single use
    assert client.post("/api/auth/login", json={"email": b["email"], "password": b["password"]}).status_code == 403
    admin("PATCH", f"/admin/users/{row['id']}", json={"status": "active"})
    assert client.post("/api/auth/login", json={"email": b["email"], "password": b["password"]}).status_code == 200
    assert client.post("/api/auth/forgot-password", json={"email": b["email"]}).status_code == 202
    assert client.post("/api/auth/reset-password", json={"token": _last_token(), "password": "Another-Long-Pass-2"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": b["email"], "password": b["password"]}).status_code == 401


def test_mfa(client, admin):
    admin("POST", "/admin/users", 201, json={"email": "mfa@test.example.com", "name": "Mfa User", "role": "clinician", "password": PW})
    a = Api(client, "mfa@test.example.com")
    sec = a("POST", "/auth/mfa/setup")["secret"]
    a("POST", "/auth/mfa/enable", 400, json={"code": "000000"})
    a("POST", "/auth/mfa/enable", json={"code": pyotp.TOTP(sec).now()})
    b = {"email": "mfa@test.example.com", "password": PW}
    assert client.post("/api/auth/login", json=b).json()["error"]["message"] == "mfa_required"
    assert client.post("/api/auth/login", json={**b, "code": pyotp.TOTP(sec).now()}).status_code == 200


def test_every_route_needs_authentication(client):
    public = {"/api/health", "/api/openapi.json", "/api/docs", "/api/docs/oauth2-redirect"}
    n = 0
    for path, ops in client.get("/api/openapi.json").json()["paths"].items():
        if path in public or path.startswith("/api/auth/"):
            continue
        for method in ops:
            url = path.replace("{file}", "0").replace("{chunk}", "0")
            import re

            r = client.request(method, re.sub(r"\{\w+\}", "x", url))
            assert r.status_code == 401, (method, path, r.status_code)
            n += 1
    assert n > 40


@pytest.mark.parametrize("role,method,path", [
    ("admin0", "GET", "/cases"), ("admin0", "GET", "/reports"), ("patient0", "GET", "/cases"), ("patient0", "GET", "/admin/audit"), ("clinician0", "GET", "/admin/users"),
    ("clinician0", "GET", "/admin/audit"), ("technician0", "GET", "/shared-reports"),
])
def test_roles_are_least_privilege(client, role, method, path):
    Api(client, f"{role}@test.example.com")(method, path, 403)


def test_technician_cannot_review_or_approve(client):
    t = Api(client, "technician0@test.example.com")
    t("POST", "/jobs/x/review", 403, json={"action": "continue"})
    t("POST", "/reports/x/decision", 403, json={"decision": "approve", "version": 1})
    t("POST", "/treatment/x", 403, json={"status": "approved"})


def test_tenant_isolation(doc, other, scans):
    cid = new_case(doc)
    s = upload(doc, cid, [nii(scans["base"])])
    for method, path, kw in (("GET", f"/cases/{cid}", {}), ("GET", f"/studies/{s['id']}", {}), ("GET", f"/studies/{s['id']}/volume", {}), ("GET", f"/studies/{s['id']}/mesh", {}),
                             ("GET", f"/cases/{cid}/timeline", {}), ("PUT", f"/cases/{cid}/history", {"json": {"idh": "mutant"}}), ("DELETE", f"/cases/{cid}?confirm=x", {}),
                             ("POST", "/jobs", {"json": {"study_id": s["id"]}}), ("POST", f"/cases/{cid}/consents", {"json": {"scope": "research", "granted": True}})):
        other(method, path, 404, **kw)
    assert cid not in [c["id"] for c in other("GET", "/cases?size=100")["items"]]


def test_no_upload_or_analysis_without_consent(doc, scans):
    cid = new_case(doc, consent=False)
    b = {"case_id": cid, "files": [{"name": "a", "size": 5}], "modality": "MR", "study_date": "2026-01-01", "consent_confirmed": True}
    doc("POST", "/uploads", 409, json=b)
    doc("POST", f"/cases/{cid}/consents", 201, json={"scope": "clinical_ai", "granted": True})
    s = upload(doc, cid, [nii(scans["base"])])
    doc("POST", f"/cases/{cid}/consents", 201, json={"scope": "clinical_ai", "granted": False})
    doc("POST", "/jobs", 409, json={"study_id": s["id"]})


def test_files_and_clinical_text_are_encrypted_at_rest(doc, scans):
    cid = new_case(doc, notes="Zebrafish-marker headache", idh="mutant")
    s = upload(doc, cid, [nii(scans["base"])])
    blobs = [p.read_bytes() for p in (settings().data_dir / "objects").rglob("*") if p.is_file() and s["id"] in str(p)]
    assert blobs and all(b[:4] == b"NEO1" and b"NUMPY" not in b for b in blobs)
    raw = b"".join(p.read_bytes() for p in settings().data_dir.glob("neo.db*"))
    assert b"Zebrafish-marker" not in raw


def test_upload_resumes_and_checks_sizes(doc, scans):
    cid, data = new_case(doc), nii(scans["base"])
    up = doc("POST", "/uploads", 201, json={"case_id": cid, "files": [{"name": "a", "size": len(data)}], "modality": "MR", "sequence": "T1CE", "study_date": "2026-01-01", "consent_confirmed": True})
    doc("PUT", f"/uploads/{up['id']}/0/0", 400, content=data[:10])
    doc("POST", f"/uploads/{up['id']}/complete", 409)
    assert doc("GET", f"/uploads/{up['id']}")["received"] == [[]]
    doc("PUT", f"/uploads/{up['id']}/0/0", 204, content=data[:up["chunk_size"]])
    assert doc("GET", f"/uploads/{up['id']}")["received"] == [[0]]
    doc("PUT", f"/uploads/{up['id']}/0/9", 409, content=b"x")
    doc("POST", f"/uploads/{up['id']}/complete", 201)
    assert not list((settings().data_dir / "objects").rglob(f"{up['id']}*"))  # staging parts are removed


def test_corrupted_upload_gives_a_clear_error(doc):
    assert "Unsupported" in upload(doc, new_case(doc), [b"not an image" * 100], code=422)["error"]["message"]


def test_case_deletion_removes_files_and_keeps_audit(doc, scans):
    cid = new_case(doc)
    s = upload(doc, cid, [nii(scans["base"])])
    doc("DELETE", f"/cases/{cid}?confirm=wrong", 400)
    name = doc("GET", f"/cases/{cid}")["pseudonym"]
    doc("DELETE", f"/cases/{cid}?confirm={name}", 204)
    doc("GET", f"/cases/{cid}", 404)
    assert not [p for p in (settings().data_dir / "objects").rglob("*") if p.is_file() and s["id"] in str(p)]
    with Session() as db:
        assert db.scalar(select(m.AuditLog).where(m.AuditLog.action == "case.deleted", m.AuditLog.target == cid))


def test_audit_chain_detects_tampering(admin):
    with Session() as db:
        assert audit.verify(db)["intact"]
        row = db.scalar(select(m.AuditLog).order_by(m.AuditLog.seq).offset(3).limit(1))
        seq, old = row.seq, row.action
        db.execute(text("UPDATE audit_logs SET action='x' WHERE seq=:s"), {"s": seq})
        db.commit()
        db.expire_all()
        assert audit.verify(db) == {"intact": False, "entries": seq - 1, "broken_at": seq}
        db.execute(text("UPDATE audit_logs SET action=:a WHERE seq=:s"), {"s": seq, "a": old})
        db.commit()
        db.expire_all()
        assert audit.verify(db)["intact"]


def test_validation_errors_never_echo_input(client):
    r = client.post("/api/auth/login", json={"email": "bad", "password": "SECRET-VALUE" * 40})
    assert r.status_code == 422 and "SECRET-VALUE" not in r.text


def test_security_headers_and_sql_injection(client, doc):
    h = client.get("/api/health").headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY" and "default-src 'none'" in h["content-security-policy"]
    assert doc("GET", "/cases", params={"q": "' OR 1=1 --"})["total"] == 0
    assert client.get("/api/health", headers={"Host": "evil.example"}).status_code == 400


def test_production_requires_a_key(monkeypatch):
    from app.config import Settings

    with pytest.raises(RuntimeError):
        _ = Settings(env="production", master_key="", _env_file=None).key
