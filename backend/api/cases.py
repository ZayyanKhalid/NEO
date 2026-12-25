from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as S

from api.common import case_row, consents, history, iso, note_row, page, report_row, study_row
from api.schemas import CaseIn, CompareIn, ConsentIn, History, PatientLink
from app.db import get_db
from app.models import Artifact, AuditLog, ClinicalHistory, Consent, Education, Followup, Job, Lesion, Notification, PatientCase, Report, Segmentation, Series, Study, User, now
from security import audit
from security.auth import need, owned
from security.crypto import storage
from segmentation import service as seg

r = APIRouter(tags=["Patient cases"])


@r.get("/dashboard")
def dashboard(u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    cnt = lambda m, *w: db.scalar(select(func.count()).select_from(m).where(m.org_id == u.org_id, *w))  # noqa: E731
    act = db.scalars(select(AuditLog).where(AuditLog.org_id == u.org_id, AuditLog.case_id.is_not(None), AuditLog.action.not_like("agent.%")).order_by(AuditLog.seq.desc()).limit(12))
    names = {x.id: x.name for x in db.scalars(select(User).where(User.org_id == u.org_id))}
    pseud = {c.id: c.pseudonym for c in db.scalars(select(PatientCase).where(PatientCase.org_id == u.org_id))}
    done = [(j.updated_at - j.created_at).total_seconds() for j in db.scalars(select(Job).where(Job.org_id == u.org_id, Job.status == "completed"))]
    week = [0] * 14
    for d in db.scalars(select(Job.created_at).where(Job.org_id == u.org_id)):
        k = (now().date() - d.date()).days
        if 0 <= k < 14:
            week[13 - k] += 1
    return {"cases": cnt(PatientCase, PatientCase.archived_at.is_(None)), "running": cnt(Job, Job.status.in_(["queued", "running"])), "awaiting_review": cnt(Job, Job.status == "awaiting_review"),
            "approved_reports": cnt(Report, Report.status == "approved"), "failed": cnt(Job, Job.status == "failed"), "analyses_per_day": week,
            "median_minutes_to_sign_off": round(sorted(done)[len(done) // 2] / 60, 1) if len(done) >= 5 else None,
            "queue": [{**case_row(db, db.get(PatientCase, j.case_id)), "study_id": j.study_id, "study_date": db.get(Study, j.study_id).study_date, "waiting_since": iso(j.updated_at),
                       "job": {"id": j.id, "status": j.status, "gate": (j.pending or {}).get("kind")}}  # this analysis, not the newest one of the case
                      for j in db.scalars(select(Job).where(Job.org_id == u.org_id, Job.status == "awaiting_review").order_by(Job.updated_at).limit(8))],
            "notifications": [note_row(n) for n in db.scalars(select(Notification).where(Notification.org_id == u.org_id, Notification.done.is_(False)).order_by(Notification.created_at.desc()).limit(10))],
            "activity": [{"at": a.at + "Z", "action": a.action, "actor": names.get(a.actor, "NEO workflow"), "case_id": a.case_id, "case": pseud.get(a.case_id)} for a in act]}


@r.post("/notifications/{nid}/done", status_code=204)
def note_done(nid: str, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    owned(db, Notification, nid, u).done = True
    db.commit()


@r.get("/cases")
def list_cases(q: str = "", p: int = 1, size: int = 25, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    s = select(PatientCase).where(PatientCase.org_id == u.org_id, PatientCase.archived_at.is_(None)).order_by(PatientCase.created_at.desc())
    if q:
        s = s.where(PatientCase.pseudonym.contains(q.upper()[:32], autoescape=True))
    return page(db, s, PatientCase, p, size, lambda c: case_row(db, c))


@r.post("/cases", status_code=201)
def create_case(b: CaseIn, u: User = Depends(need("case.write")), db: S = Depends(get_db)):
    c = PatientCase(org_id=u.org_id, created_by=u.id, **b.model_dump())
    db.add(c)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(409, "That case ID is already in use.") from e
    audit.write(db, "case.created", u.id, u.org_id, c.id, c.id)
    return case_row(db, c)


@r.get("/cases/{cid}")
def get_case(cid: str, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    c = owned(db, PatientCase, cid, u)
    audit.write(db, "case.viewed", u.id, u.org_id, cid, cid)
    linked = db.get(User, c.patient_user_id) if c.patient_user_id else None
    return {**case_row(db, c), "history": history(db, cid), "consents": consents(db, cid),
            "studies": [study_row(db, s) for s in db.scalars(select(Study).where(Study.case_id == cid).order_by(Study.study_date.desc(), Study.created_at.desc()))],
            "reports": [report_row(db, x) for x in db.scalars(select(Report).where(Report.case_id == cid).order_by(Report.created_at.desc()))],
            "reminders": [note_row(n) for n in db.scalars(select(Notification).where(Notification.case_id == cid, Notification.kind == "reminder").order_by(Notification.due_date))],
            "education": [{"id": e.id, "report_id": e.report_id, "texts": e.texts, "released": e.released} for e in db.scalars(select(Education).where(Education.case_id == cid).order_by(Education.created_at.desc()))],
            "portal_linked": bool(linked), "portal_account": {"name": linked.name, "email": linked.email} if linked else None}


@r.put("/cases/{cid}/history")
def put_history(cid: str, b: History, u: User = Depends(need("case.write")), db: S = Depends(get_db)):
    owned(db, PatientCase, cid, u)
    db.add(ClinicalHistory(case_id=cid, data=b.model_dump(exclude_none=True), recorded_by=u.id))
    db.commit()
    audit.write(db, "case.history_updated", u.id, u.org_id, cid, cid, fields=len(b.model_dump(exclude_none=True)))
    return history(db, cid)


@r.post("/cases/{cid}/consents", status_code=201)
def add_consent(cid: str, b: ConsentIn, u: User = Depends(need("case.write")), db: S = Depends(get_db)):
    owned(db, PatientCase, cid, u)
    db.add(Consent(case_id=cid, recorded_by=u.id, **b.model_dump()))
    db.commit()
    audit.write(db, "consent.granted" if b.granted else "consent.withdrawn", u.id, u.org_id, cid, cid, scope=b.scope)
    return consents(db, cid)


@r.delete("/cases/{cid}", status_code=204)
def delete_case(cid: str, confirm: str, u: User = Depends(need("report.approve")), db: S = Depends(get_db)):
    """Permanently deletes images, results and reports. The audit trail keeps the fact of deletion only."""
    c = owned(db, PatientCase, cid, u)
    if confirm != c.pseudonym:
        raise HTTPException(400, "Type the case ID exactly to confirm deletion.")
    if db.scalar(select(Job).where(Job.case_id == cid, Job.status.in_(["queued", "running"]))):
        raise HTTPException(409, "An analysis is running. Wait for it to finish.")
    sids = select(Study.id).where(Study.case_id == cid)
    keys = [k for m in (Series, Segmentation, Artifact) for k in db.scalars(select(m.storage_key).where(m.study_id.in_(sids)))]
    db.query(Notification).filter(Notification.case_id == cid).delete()
    db.delete(c)
    db.commit()
    for k in keys:
        storage.delete(k)
    audit.write(db, "case.deleted", u.id, u.org_id, cid, cid, files=len(keys))


@r.get("/cases/{cid}/timeline")
def timeline(cid: str, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    """Digital twin: approved measurements over time. Descriptive only, never predictive."""
    owned(db, PatientCase, cid, u)
    pts = []
    for s in db.scalars(select(Study).where(Study.case_id == cid).order_by(Study.study_date)):
        sg = db.scalar(select(Segmentation).where(Segmentation.study_id == s.id, Segmentation.approved).order_by(Segmentation.version.desc()).limit(1))
        if sg and seg.primary(db, s.id).is_volume:  # single pictures have no volume to plot
            les = list(db.scalars(select(Lesion).where(Lesion.segmentation_id == sg.id, Lesion.review == "accepted").order_by(Lesion.label)))
            pts.append({"study_id": s.id, "date": s.study_date, "label": s.label, "total_ml": round(sum(x.volume_ml for x in les), 3), "edema_ml": sg.edema_ml if les else 0,
                        "lesions": [{"label": x.label, "volume_ml": x.volume_ml, "max_diameter_mm": x.max_diameter_mm, "location": x.location} for x in les]})
    cmp_ = [{"id": f.id, "at": iso(f.created_at), "baseline_study_id": f.baseline_study_id, "current_study_id": f.current_study_id, **f.result}
            for f in db.scalars(select(Followup).where(Followup.case_id == cid).order_by(Followup.created_at.desc()))
            if f.created_by != "agent:comparison" or f.result.get("approved_inputs")]  # a comparison inside an unapproved draft is not history yet
    ev = [{"at": a.at + "Z", "action": a.action} for a in db.scalars(select(AuditLog).where(AuditLog.case_id == cid, AuditLog.action.in_(
        ["study.uploaded", "job.completed", "report.approved", "report.rejected", "consent.granted", "consent.withdrawn", "followup.compared"])).order_by(AuditLog.seq.desc()).limit(40))]
    return {"points": pts, "comparisons": cmp_, "events": ev, "note": "Shows approved measurements only. It does not predict progression or treatment response."}


@r.post("/cases/{cid}/compare", status_code=201)
def compare(cid: str, b: CompareIn, u: User = Depends(need("case.write")), db: S = Depends(get_db)):
    from imaging.followup import compute

    c = owned(db, PatientCase, cid, u)
    a, z = owned(db, Study, b.baseline_study_id, u), owned(db, Study, b.current_study_id, u)
    if a.case_id != cid or z.case_id != cid or a.id == z.id:
        raise HTTPException(400, "Choose two different studies from this case.")
    try:
        f = compute(db, c, a, z, u.id)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    audit.write(db, "followup.compared", u.id, u.org_id, f.id, cid)
    return {"id": f.id, "baseline_study_id": a.id, "current_study_id": z.id, **f.result}


@r.post("/education/{eid}/release")
def release(eid: str, u: User = Depends(need("report.approve")), db: S = Depends(get_db)):
    e = db.get(Education, eid)
    if not e:
        raise HTTPException(404, "Not found.")
    owned(db, PatientCase, e.case_id, u)
    if db.get(Report, e.report_id).status != "approved":
        raise HTTPException(409, "The report must be approved first.")
    if not consents(db, e.case_id).get("patient_portal", {}).get("granted"):
        raise HTTPException(409, "Record the patient's consent for the portal first.")
    if not db.get(PatientCase, e.case_id).patient_user_id:
        raise HTTPException(409, "Link a patient account to this case first.")
    e.released, e.released_by = True, u.id
    db.commit()
    audit.write(db, "education.released", u.id, u.org_id, eid, e.case_id)
    return {"released": True}


@r.put("/cases/{cid}/patient")
def link_patient(cid: str, b: PatientLink, u: User = Depends(need("report.approve")), db: S = Depends(get_db)):
    """Links one patient account to one case. This shares nothing by itself: the doctor releases the summary afterwards."""
    c = owned(db, PatientCase, cid, u)
    if c.patient_user_id:
        raise HTTPException(409, "A patient account is already linked. Unlink it first.")
    p = db.scalar(select(User).where(User.email == b.email.lower(), User.org_id == u.org_id, User.role == "patient", User.status == "active"))
    if not p:
        raise HTTPException(404, "No active patient account at your hospital uses this email. An administrator can create one.")
    other = db.scalar(select(PatientCase).where(PatientCase.patient_user_id == p.id, PatientCase.org_id == u.org_id))
    if other:
        raise HTTPException(409, f"This account is linked to case {other.pseudonym}. Unlink it there first.")
    unshare(db, cid)
    c.patient_user_id = p.id
    db.commit()
    audit.write(db, "portal.linked", u.id, u.org_id, p.id, cid)
    return {"name": p.name, "email": p.email}


@r.delete("/cases/{cid}/patient", status_code=204)
def unlink_patient(cid: str, u: User = Depends(need("report.approve")), db: S = Depends(get_db)):
    c = owned(db, PatientCase, cid, u)
    old = c.patient_user_id
    if not old:
        raise HTTPException(409, "No patient account is linked to this case.")
    unshare(db, cid)
    c.patient_user_id = None
    db.commit()
    audit.write(db, "portal.unlinked", u.id, u.org_id, old, cid)


def unshare(db, cid: str) -> None:
    """A summary released to one account must never open for the next one."""
    for e in db.scalars(select(Education).where(Education.case_id == cid, Education.released)):
        e.released = False
