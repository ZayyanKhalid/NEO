import hashlib
import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session as S

from agents.coordinator import FINAL
from agents.safety import definitive
from api import feedback
from api.common import iso, page, report_row
from api.schemas import Email, ReportDecision, ReportEdit
from app.db import get_db
from app.models import Feedback, Job, Lesion, Report, ReportApproval, ReportShare, ReportVersion, TreatmentItem, User
from reporting import service
from security import audit
from security.auth import current_user, need, owned
from segmentation import service as seg

r = APIRouter(tags=["Reports"])


def readable(db, rid: str, u: User) -> Report:
    rep = db.get(Report, rid)
    if rep and rep.status == "approved" and u.role == "clinician" and db.scalar(select(ReportShare).where(ReportShare.report_id == rid, ReportShare.user_id == u.id)):
        return rep
    return owned(db, Report, rid, u)


@r.get("/reports")
def reports(status: str | None = None, p: int = 1, size: int = 25, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    q = select(Report).where(Report.org_id == u.org_id).order_by(Report.created_at.desc())
    return page(db, q.where(Report.status == status) if status else q, Report, p, size, lambda x: report_row(db, x))


@r.get("/shared-reports")
def shared(u: User = Depends(need("report.approve")), db: S = Depends(get_db)):
    return [report_row(db, x) for x in db.scalars(select(Report).join(ReportShare, ReportShare.report_id == Report.id).where(ReportShare.user_id == u.id, Report.status == "approved"))]


@r.get("/reports/{rid}")
def get(rid: str, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    rep = readable(db, rid, u)
    names = {x.id: x.name for x in db.scalars(select(User).where(User.org_id == rep.org_id))}
    j = db.get(Job, rep.job_id)
    audit.write(db, "report.viewed", u.id, rep.org_id, rid, rep.case_id)
    return {**report_row(db, rep), "feedback": feedback.row(db.scalar(select(Feedback).where(Feedback.job_id == rep.job_id))) if rep.org_id == u.org_id else None, "can_rate": rep.org_id == u.org_id and rep.status != "draft", "content": service.version(db, rep).content, "can_decide": (j.pending or {}).get("kind") == FINAL and rep.org_id == u.org_id,
            "versions": [{"version": v.version, "at": iso(v.created_at), "by": names.get(v.edited_by, "NEO"), "note": v.note} for v in
                         db.scalars(select(ReportVersion).where(ReportVersion.report_id == rid).order_by(ReportVersion.version.desc()))],
            "approvals": [{"decision": a.decision, "version": a.version, "at": iso(a.created_at), "by": names.get(a.user_id), "comment": a.comment} for a in
                          db.scalars(select(ReportApproval).where(ReportApproval.report_id == rid).order_by(ReportApproval.created_at.desc()))]}


@r.put("/reports/{rid}")
def edit(rid: str, b: ReportEdit, u: User = Depends(need("report.approve")), db: S = Depends(get_db)):
    rep = owned(db, Report, rid, u)
    if rep.status != "draft":
        raise HTTPException(409, "Only drafts can be edited.")
    if b.base_version != rep.current_version:
        raise HTTPException(409, "Someone else changed this report. Reload it and try again.")
    c = dict(service.version(db, rep).content)
    c["impression"], c["clinician_comments"] = b.impression, b.clinician_comments
    rep.current_version += 1
    db.add(ReportVersion(report_id=rid, version=rep.current_version, content=c, edited_by=u.id, note=b.note or "Edited by clinician"))
    db.commit()
    audit.write(db, "report.edited", u.id, u.org_id, rid, rep.case_id, version=rep.current_version)
    return {**get(rid, u, db), "warnings": ["The impression states a confirmed diagnosis. Make sure this rests on tests other than imaging."] if definitive(b.impression + " " + b.clinician_comments) else []}


@r.post("/reports/{rid}/decision")
def decide(rid: str, b: ReportDecision, u: User = Depends(need("report.approve")), db: S = Depends(get_db)):
    rep = owned(db, Report, rid, u)
    j = db.get(Job, rep.job_id)
    if rep.status != "draft" or j.status != "awaiting_review" or (j.pending or {}).get("kind") != FINAL:
        raise HTTPException(409, "This report is not waiting for a decision.")
    if b.version != rep.current_version:
        raise HTTPException(409, "The report changed after you opened it. Review the latest version.")
    v = service.version(db, rep)
    if b.decision == "approve":
        if any(i["severity"] == "block" and i["code"] in ("measurement_mismatch",) for i in v.content["safety"]):
            raise HTTPException(409, "The safety check blocked this report. Start a new analysis.")
        # one signature covers everything shown on the screen that the doctor did not take out
        for x in db.scalars(select(Lesion).where(Lesion.segmentation_id == seg.latest(db, rep.study_id).id, Lesion.review == "pending")):
            x.review = "accepted"
        for t in db.scalars(select(TreatmentItem).where(TreatmentItem.job_id == j.id, TreatmentItem.status == "pending")):
            t.status, t.decided_by = "approved", u.id
    elif not b.comment:
        raise HTTPException(422, "Give a reason for rejecting the report.")
    rep.status = "approved" if b.decision == "approve" else "rejected"
    db.add(ReportApproval(report_id=rid, version=b.version, user_id=u.id, decision=rep.status, comment=b.comment, content_sha256=hashlib.sha256(json.dumps(v.content, sort_keys=True).encode()).hexdigest()))
    if b.followup_date:
        j.result = {**(j.result or {}), "next_scan": b.followup_date.isoformat()}
    if b.feedback:
        db.flush()  # the areas the doctor took out count
        feedback.save(db, rep, u, b.feedback)
    j.resume = {"action": b.decision}
    j.status, j.pending = "queued", None
    db.commit()
    audit.write(db, f"report.{rep.status}", u.id, u.org_id, rid, rep.case_id, version=b.version)
    if b.feedback:
        audit.write(db, "feedback.saved", u.id, u.org_id, rid, rep.case_id, rating=b.feedback.rating)
    return get(rid, u, db)


@r.get("/reports/{rid}/pdf")
def pdf(rid: str, u: User = Depends(current_user), db: S = Depends(get_db)):
    if u.role not in ("clinician", "technician"):
        raise HTTPException(403, "Your role does not allow this.")
    rep = readable(db, rid, u)
    b = service.pdf(db, rep)
    audit.write(db, "report.exported", u.id, rep.org_id, rid, rep.case_id, status=rep.status)
    return Response(b, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{rep.number}-v{rep.current_version}.pdf"', "Cache-Control": "private, no-store"})


@r.post("/reports/{rid}/share", status_code=201)
def share(rid: str, b: Email, u: User = Depends(need("report.approve")), db: S = Depends(get_db)):
    """Gives one named clinician, possibly at another hospital, read access to one approved report."""
    rep = owned(db, Report, rid, u)
    if rep.status != "approved":
        raise HTTPException(409, "Only approved reports can be shared.")
    to = db.scalar(select(User).where(User.email == b.email.lower(), User.role == "clinician", User.status == "active"))
    if not to:
        raise HTTPException(404, "No active clinician account uses that email.")
    if not db.scalar(select(ReportShare).where(ReportShare.report_id == rid, ReportShare.user_id == to.id)):
        db.add(ReportShare(report_id=rid, user_id=to.id, shared_by=u.id))
        db.commit()
    audit.write(db, "report.shared", u.id, u.org_id, rid, rep.case_id, to=to.id)
    return {"shared_with": to.name}


