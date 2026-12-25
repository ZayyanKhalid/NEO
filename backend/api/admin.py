import re
import shutil

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session as S

from agents import llm
from agents.registry import AGENTS, GATES
from api.common import iso, page
from api.schemas import Ask, GuidelineIn, OrgPatch, UserIn, UserPatch
from app import receiver
from app.config import settings
from app.db import engine as db_engine
from app.db import get_db
from app.models import AuditLog, AuthToken, Consent, Education, GuidelineDoc, Job, ModelVersion, Notification, Organization, PatientCase, Report, User, now
from clinical_rag.index import get_index, scan_injection, source_of
from inference import engine
from reporting.education import TERMS
from security import audit
from security.auth import hash_pw, need, password_problem

r = APIRouter()


# --- evidence -------------------------------------------------------------
@r.post("/evidence/ask", tags=["Clinical knowledge"])
def ask(b: Ask, u: User = Depends(need("kb.read")), db: S = Depends(get_db)):
    ix = get_index(db)
    out = ix.search(b.question, 5)
    out["synthesis"], out["model"] = llm.synthesise(ix, b.question, out["results"][:4]), llm.status()
    return out


@r.get("/guidelines", tags=["Clinical knowledge"])
def guidelines(u: User = Depends(need("kb.read")), db: S = Depends(get_db)):
    return [{**source_of(d), "license": d.meta.get("license"), "region": d.meta.get("region"), "passages": len(d.chunks)} for d in db.scalars(select(GuidelineDoc).order_by(GuidelineDoc.id))]


@r.get("/admin/guidelines", tags=["Administration"])
def admin_guidelines(u: User = Depends(need("kb.manage")), db: S = Depends(get_db)):
    return [{**source_of(d), "license": d.meta.get("license"), "passages": len(d.chunks), "flags": d.meta.get("flags", []), "preview": [c["text"] for c in d.chunks[:3]]}
            for d in db.scalars(select(GuidelineDoc).order_by(GuidelineDoc.created_at.desc(), GuidelineDoc.id))]


def split(text: str, target: int = 420) -> list[str]:
    """Sentence-aware chunks within paragraphs, so a recommendation is not cut in half."""
    out = []
    for para in re.split(r"\n\s*\n", text):
        cur = ""
        for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", para).strip()):
            if cur and len(cur) + len(s) > target:
                out.append(cur)
                cur = s
            else:
                cur = f"{cur} {s}".strip()
        if len(cur) > 25:
            out.append(cur)
    return out


@r.post("/admin/guidelines", status_code=201, tags=["Administration"])
def add_guideline(b: GuidelineIn, u: User = Depends(need("kb.manage")), db: S = Depends(get_db)):
    """New documents are quarantined: they are not searchable until someone approves them."""
    slug = re.sub(r"[^a-z0-9]+", "-", b.title.lower()).strip("-")[:50] + f"-{b.year}"
    if db.get(GuidelineDoc, slug):
        raise HTTPException(409, "A document with this title and year already exists.")
    flags = scan_injection(b.text)
    db.add(GuidelineDoc(id=slug, status="pending", added_by=u.id, meta={**b.model_dump(exclude={"text"}), "id": slug, "read_level": "full text supplied by administrator", "verified_on": None, "flags": flags},
                        chunks=[{"id": f"{slug}#{i + 1}", "topics": [], "text": t} for i, t in enumerate(split(b.text))]))
    db.commit()
    audit.write(db, "kb.submitted", u.id, u.org_id, slug, flags=len(flags))
    return {"id": slug, "status": "pending", "flags": flags}


@r.post("/admin/guidelines/{gid}/{status}", tags=["Administration"])
def set_guideline(gid: str, status: str, u: User = Depends(need("kb.manage")), db: S = Depends(get_db)):
    d = db.get(GuidelineDoc, gid)
    if not d or status not in ("current", "superseded", "rejected"):
        raise HTTPException(404, "Not found.")
    if status == "current":
        if d.meta.get("flags"):
            raise HTTPException(409, "This document contains instruction-like text and cannot be approved.")
        if not d.chunks:
            raise HTTPException(409, "This document has no text to search.")
    d.status = status
    if status == "current" and not d.meta.get("verified_on"):
        d.meta = {**d.meta, "verified_on": now().date().isoformat()}
    db.commit()
    audit.write(db, f"kb.{status}", u.id, u.org_id, gid)
    return {"id": gid, "status": status}


# --- administration -------------------------------------------------------
def urow(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "status": u.status, "email_verified": u.email_verified, "mfa_enabled": u.mfa_enabled, "created_at": iso(u.created_at)}


@r.get("/admin/users", tags=["Administration"])
def users(p: int = 1, size: int = 50, u: User = Depends(need("users.manage")), db: S = Depends(get_db)):
    return page(db, select(User).where(User.org_id == u.org_id).order_by(User.created_at), User, p, size, urow)


@r.post("/admin/users", status_code=201, tags=["Administration"])
def add_user(b: UserIn, u: User = Depends(need("users.manage")), db: S = Depends(get_db)):
    if x := password_problem(b.password):
        raise HTTPException(422, x)
    if db.scalar(select(User).where(User.email == b.email.lower())):
        raise HTTPException(409, "That email is already in use.")
    n = User(org_id=u.org_id, email=b.email.lower(), name=b.name, role=b.role, password_hash=hash_pw(b.password), status="active")
    db.add(n)
    db.commit()
    audit.write(db, "user.created", u.id, u.org_id, n.id, role=b.role)
    return urow(n)


@r.patch("/admin/users/{uid}", tags=["Administration"])
def patch_user(uid: str, b: UserPatch, u: User = Depends(need("users.manage")), db: S = Depends(get_db)):
    t = db.get(User, uid)
    if not t or t.org_id != u.org_id:
        raise HTTPException(404, "Not found.")
    if t.id == u.id:
        raise HTTPException(409, "You cannot change your own role or status.")
    if b.status == "active" and t.status == "pending" and not t.email_verified:
        raise HTTPException(409, "The email address has not been verified yet.")
    for k, v in b.model_dump(exclude_none=True).items():
        setattr(t, k, v)
    if b.status == "disabled" or b.role:
        db.query(AuthToken).filter(AuthToken.user_id == uid).delete()
    db.commit()
    audit.write(db, "user.updated", u.id, u.org_id, uid, **b.model_dump(exclude_none=True))
    return urow(t)


@r.patch("/admin/organization", tags=["Administration"])
def patch_org(b: OrgPatch, u: User = Depends(need("users.manage")), db: S = Depends(get_db)):
    o = db.get(Organization, u.org_id)
    for k, v in b.model_dump(exclude_none=True).items():
        setattr(o, k, v)
    db.commit()
    audit.write(db, "organization.updated", u.id, u.org_id, o.id, **b.model_dump(exclude_none=True))
    return {"retention_days": o.retention_days, "low_bandwidth": o.low_bandwidth}


@r.get("/admin/audit", tags=["Administration"])
def audit_list(p: int = 1, size: int = 50, action: str = "", u: User = Depends(need("audit.read")), db: S = Depends(get_db)):
    q = select(AuditLog).where(AuditLog.org_id == u.org_id).order_by(AuditLog.seq.desc())
    if action:
        q = q.where(AuditLog.action.startswith(action[:40], autoescape=True))
    names = {x.id: x.name for x in db.scalars(select(User).where(User.org_id == u.org_id))}
    return {**page(db, q, AuditLog, p, size, lambda a: {"seq": a.seq, "at": a.at + "Z", "actor": names.get(a.actor, a.actor), "action": a.action, "target": a.target, "detail": a.detail, "hash": a.hash[:12]}), "chain": audit.verify(db)}


@r.get("/admin/system", tags=["Administration"])
def system(u: User = Depends(need("system.read")), db: S = Depends(get_db)):
    s = settings()
    models = []
    for n in (engine.PRIMARY, engine.SECOND, engine.SPARE, engine.PICTURE):
        try:
            engine.load(n)
            models.append({"name": n, "loaded": True, **engine.registry()[n]})
        except engine.ModelUnavailable as e:
            models.append({"name": n, "loaded": False, "error": str(e)})
    d = shutil.disk_usage(s.data_dir)
    cut = func.date(PatientCase.created_at)
    from datetime import timedelta

    org = db.get(Organization, u.org_id)
    old = db.scalar(select(func.count()).select_from(PatientCase).where(PatientCase.org_id == u.org_id, cut < (now() - timedelta(days=org.retention_days)).date().isoformat()))
    return {"environment": s.env, "database": db_engine.dialect.name, "device": engine.device(), "worker": "embedded" if s.embedded_worker else "separate process", "disk_free_gb": round(d.free / 1e9, 1),
            "queue": {k: v for k, v in db.execute(select(Job.status, func.count()).where(Job.org_id == u.org_id).group_by(Job.status))}, "models": models,
            "agents": [{"agent": k, "title": t, "tools": tl} for k, (t, tl) in AGENTS.items()], "gates": GATES, "language_model": llm.status(),
            "receiving": {"on": receiver.running(), "title": s.dicom_ae_title, "address": f"{s.dicom_host}:{s.dicom_port}", "senders": sorted(k for k, v in s.dicom_senders.items() if v == org.name)},
            "retention": {"days": org.retention_days, "cases_past_retention": old, "note": "Cases are never deleted automatically. A clinician must confirm each deletion."},
            "security": {"files_encrypted": "AES-256-GCM", "clinical_text_encrypted": True, "tls": "terminate at the reverse proxy", "key_source": "environment" if s.master_key else "local development key",
                         "external_ai": "allowed by policy" if s.allow_external_llm else "blocked", "password_hash": "Argon2id"},
            "model_versions": [{"name": m.name, "version": m.version, "training_data": m.training_data, "metrics": m.metrics, "active": m.active, "sha256": m.sha256[:16]} for m in db.scalars(select(ModelVersion))]}


# --- patient portal -------------------------------------------------------
def my_case(db, u: User) -> PatientCase:
    c = db.scalar(select(PatientCase).where(PatientCase.patient_user_id == u.id, PatientCase.org_id == u.org_id))
    if not c:
        raise HTTPException(404, "No record is linked to your account yet.")
    return c


@r.get("/portal", tags=["Patient portal"])
def portal(u: User = Depends(need("portal.read")), db: S = Depends(get_db)):
    from api.common import consents, note_row

    c = my_case(db, u)
    con = consents(db, c.id)
    e = db.scalar(select(Education).join(Report, Report.id == Education.report_id).where(Education.case_id == c.id, Education.released, Report.status == "approved").order_by(Education.created_at.desc()).limit(1))
    ok = con.get("patient_portal", {}).get("granted")
    audit.write(db, "portal.viewed", u.id, u.org_id, c.id, c.id)
    return {"name": u.name, "summary": {"texts": e.texts, "at": iso(e.created_at)} if e and ok else None, "terms": TERMS, "consents": con,
            "followups": [note_row(n)["due_date"] for n in db.scalars(select(Notification).where(Notification.case_id == c.id, Notification.kind == "reminder", Notification.done.is_(False)))]}


@r.post("/portal/consents/{scope}/{state}", tags=["Patient portal"])
def portal_consent(scope: str, state: str, u: User = Depends(need("portal.read")), db: S = Depends(get_db)):
    c = my_case(db, u)
    if scope not in ("clinical_ai", "research", "patient_portal") or state not in ("grant", "withdraw"):
        raise HTTPException(404, "Not found.")
    db.add(Consent(case_id=c.id, scope=scope, granted=state == "grant", recorded_by=u.id, note="Changed by the patient"))
    db.commit()
    audit.write(db, "consent.granted" if state == "grant" else "consent.withdrawn", u.id, u.org_id, c.id, c.id, scope=scope, by="patient")
    from api.common import consents

    return consents(db, c.id)
