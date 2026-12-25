import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session as S

from agents.coordinator import FINAL
from agents.registry import AGENTS, GATES, STAGES
from api.common import consents, iso, page
from api.schemas import CorrectIn, JobIn, ReviewIn, TreatmentDecision
from app.db import Session, get_db
from app.models import AgentExecution, Evidence, Job, Lesion, PatientCase, Report, Study, TreatmentItem, User
from clinical_rag.index import get_index, source_of
from security import audit
from security.auth import need, owned
from segmentation import service as seg

r = APIRouter(tags=["Agentic workflow"])


def view(db, j: Job, full=True) -> dict:
    ex = db.scalars(select(AgentExecution).where(AgentExecution.job_id == j.id).order_by(AgentExecution.started_at))
    out = {"id": j.id, "case_id": j.case_id, "case": db.get(PatientCase, j.case_id).pseudonym, "study_id": j.study_id, "status": j.status, "gate": (j.pending or {}).get("kind"),
           "gate_title": GATES.get((j.pending or {}).get("kind")), "ask": {k: v for k, v in (j.pending or {}).items() if k != "steps"} | {"steps": [AGENTS[x][0] for x in (j.pending or {}).get("steps", [])]} if j.pending else None, "error": j.error, "created_at": iso(j.created_at), "updated_at": iso(j.updated_at),
           "mode": (j.result or {}).get("mode"), "mode_reason": (j.result or {}).get("mode_reason"),
           "agents": [{"agent": e.agent, "title": AGENTS[e.agent][0], "status": e.status, "attempt": e.attempt, "summary": e.summary, "error": e.error, "tools": e.tools, "started_at": iso(e.started_at),
                       "seconds": round((e.finished_at - e.started_at).total_seconds(), 2) if e.finished_at else None} for e in ex]}
    if full:
        rep = db.scalar(select(Report).where(Report.job_id == j.id))
        out |= {"result": {k: v for k, v in (j.result or {}).items() if k not in ("treatment_draft", "withheld", "removed", "corrected")}, "report_id": rep.id if rep else None}
    return out


@r.get("/agents")
def agents(u: User = Depends(need("case.read"))):
    stage = {a: s for s, xs in STAGES for a in xs}
    return {"stages": [s for s, _ in STAGES], "agents": [{"agent": k, "title": t, "tools": tools, "stage": stage.get(k)} for k, (t, tools) in AGENTS.items()]}


@r.get("/jobs")
def jobs(status: str | None = None, p: int = 1, size: int = 25, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    q = select(Job).where(Job.org_id == u.org_id).order_by(Job.created_at.desc())
    return page(db, q.where(Job.status == status) if status else q, Job, p, size, lambda j: view(db, j, False))


@r.post("/jobs", status_code=201)
def start(b: JobIn, u: User = Depends(need("analysis.run")), db: S = Depends(get_db)):
    st = owned(db, Study, b.study_id, u)
    if not consents(db, st.case_id).get("clinical_ai", {}).get("granted"):
        raise HTTPException(409, "Record consent for AI-assisted analysis first.")
    if db.scalar(select(Job.id).where(Job.study_id == st.id, Job.status.in_(["queued", "running", "awaiting_review"]))):
        raise HTTPException(409, "This study already has an analysis in progress.")
    return view(db, begin(db, st, u.id, b.second_opinion))


def begin(db, st: Study, by: str, second_opinion: bool = True) -> Job:
    j = Job(org_id=st.org_id, case_id=st.case_id, study_id=st.id, created_by=by, second_opinion=second_opinion, result={})
    db.add(j)
    db.commit()
    audit.write(db, "job.created", by, st.org_id, j.id, st.case_id)
    return j


@r.get("/jobs/{jid}")
def get(jid: str, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    return view(db, owned(db, Job, jid, u))


@r.get("/jobs/{jid}/events")
async def events(jid: str, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    """Server-sent events with the real execution state, sent whenever it changes."""
    owned(db, Job, jid, u)

    def snap():
        with Session() as s:
            return view(s, s.get(Job, jid), False)

    async def gen():
        last = None
        for i in range(3600):
            v = await asyncio.to_thread(snap)
            d = json.dumps(v)
            if d != last:
                yield f"data: {d}\n\n"
                last = d
            elif i % 25 == 0:
                yield ": keep-alive\n\n"
            if v["status"] in ("completed", "failed", "stopped", "awaiting_review"):
                return
            await asyncio.sleep(0.6)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


@r.post("/jobs/{jid}/review")
def review(jid: str, b: ReviewIn, u: User = Depends(need("review.decide")), db: S = Depends(get_db)):
    """Answers an early stop. The final review is answered with /correct or with the decision on the report."""
    j = owned(db, Job, jid, u)
    ask = j.pending or {}
    kind = ask.get("kind")
    if j.status != "awaiting_review" or not kind or (kind == FINAL and b.action != "stop"):
        raise HTTPException(409, "This analysis is not waiting for that decision.")
    if b.action == "retry" and kind != "step_failed":
        raise HTTPException(422, "There is no failed step to try again.")
    if b.action != "retry" and not b.reason.strip():
        raise HTTPException(422, "Give a reason.")
    if b.action == "continue" and kind == "step_failed" and not ask.get("can_skip"):
        raise HTTPException(409, "The report cannot be written without this step. Try again or stop.")
    if b.action == "continue" and kind == "privacy_review":
        st = db.get(Study, j.study_id)
        st.privacy = {**st.privacy, "cleared_by": u.id}
    if b.action == "continue":
        j.result = {**(j.result or {}), "overrides": [*(j.result or {}).get("overrides", []), {"kind": kind, "title": GATES[kind], "steps": [AGENTS[x][0] for x in ask.get("steps", [])], "reason": b.reason, "by": u.id}]}
    return resume(db, j, u, {"action": b.action}, f"review.{kind}", choice=b.action)


def resume(db, j: Job, u: User, answer: dict, action: str, **detail) -> dict:
    j.resume, j.status, j.pending = answer, "queued", None
    db.commit()
    audit.write(db, action, u.id, u.org_id, j.id, j.case_id, **detail)
    return view(db, j)


def corrected(db, j: Job, u: User, changed: list[str], **detail) -> dict:
    """The coordinator repeats only the steps that rest on what the doctor changed."""
    areas = sum(x.review != "rejected" for x in db.scalars(select(Lesion).where(Lesion.segmentation_id == seg.latest(db, j.study_id).id)))
    j.result = {**(j.result or {}), "corrected": changed}
    return resume(db, j, u, {"action": "correct", "changed": changed, "areas": areas}, "report.corrected", changed=changed, **detail)


@r.post("/jobs/{jid}/correct")
def correct(jid: str, b: CorrectIn, u: User = Depends(need("review.decide")), db: S = Depends(get_db)):
    j = owned(db, Job, jid, u)
    if j.status != "awaiting_review" or (j.pending or {}).get("kind") != FINAL:
        raise HTTPException(409, "This analysis is not waiting for the final review.")
    rows = {x.id: x for x in db.scalars(select(Lesion).where(Lesion.segmentation_id == seg.latest(db, j.study_id).id))}
    changed = []
    for d in b.areas:
        if d.id not in rows:
            raise HTTPException(422, "The outline changed after you opened it. Reload the page.")
        if d.remove and not (d.reason or "").strip():
            raise HTTPException(422, "Give a reason for each area you take out.")
        want = "rejected" if d.remove else "pending"
        if rows[d.id].review != want:
            rows[d.id].review, rows[d.id].review_reason = want, d.reason if d.remove else None
            changed = ["areas"]
            audit.write(db, "finding.rejected" if d.remove else "finding.restored", u.id, u.org_id, d.id, j.case_id, label=rows[d.id].label)
    old = (j.result or {}).get("doctor_findings") or {}
    new = {**old, **{k: v for k, v in b.findings.model_dump().items() if v is not None}}
    new = {k: v for k, v in new.items() if k not in b.reset}
    if new != old:
        j.result = {**(j.result or {}), "doctor_findings": new}
        changed.append("findings")
        audit.write(db, "findings.changed", u.id, u.org_id, jid, j.case_id, changed=sorted(k for k in {*new, *old} if new.get(k) != old.get(k)))
    if not changed:
        raise HTTPException(422, "Nothing was changed.")
    return corrected(db, j, u, changed)


@r.get("/jobs/{jid}/support")
def support(jid: str, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    """Everything the clinical decision-support workspace shows."""
    j = owned(db, Job, jid, u)
    ix = get_index(db)
    src = lambda cs: [{"chunk_id": c, "text": h[1]["text"], "source": source_of(h[0])} for c in cs if (h := ix.chunk(c))]  # noqa: E731
    ev: dict = {}
    for e in db.scalars(select(Evidence).where(Evidence.job_id == jid).order_by(Evidence.score.desc())):
        if h := ix.chunk(e.chunk_id):
            ev.setdefault(e.query, []).append({"chunk_id": e.chunk_id, "text": h[1]["text"], "score": e.score, "source": source_of(h[0])})
    res = j.result or {}
    return {"status": j.status, "gate": (j.pending or {}).get("kind"), "evidence": [{"query": q, "passages": p} for q, p in ev.items()], "differential": res.get("differential"), "diagnosis_steps": res.get("diagnosis_steps"),
            "assessment": res.get("assessment"), "comparison": res.get("comparison"), "safety": res.get("safety"),
            "treatment": [{"id": t.id, "kind": t.kind, "text": t.text, "why": t.why, "status": t.status, "reason": t.reason, "sources": src(t.citations)}
                          for t in db.scalars(select(TreatmentItem).where(TreatmentItem.job_id == jid))],
            "citations": {c: s for d in res.get("differential") or [] for k in ("supporting", "conflicting", "needed") for x in d[k] for c in x["citations"] for s in src([c])} | {c: s for i in (res.get("diagnosis_steps") or {}).get("items", []) for c in i["citations"] for s in src([c])}}


@r.post("/treatment/{tid}")
def decide(tid: str, b: TreatmentDecision, u: User = Depends(need("report.approve")), db: S = Depends(get_db)):
    t = db.get(TreatmentItem, tid)
    if not t:
        raise HTTPException(404, "Not found.")
    j = owned(db, Job, t.job_id, u)
    if (j.pending or {}).get("kind") != FINAL:
        raise HTTPException(409, "These items can be changed only during the final review.")
    if b.status == "rejected" and not b.reason:
        raise HTTPException(422, "Give a reason for rejecting this item.")
    t.status, t.reason, t.decided_by = b.status, b.reason, u.id
    db.commit()
    audit.write(db, f"treatment.{b.status}", u.id, u.org_id, tid, j.case_id)
    return {"id": tid, "status": t.status}
