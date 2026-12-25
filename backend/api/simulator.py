"""The simulated MRI machine on the Upload page, for demonstrations.

It starts demo/mri_machine.py as a separate program. That program sends a public research scan over the DICOM connection, like a real machine would.
It is off in production and sends only to fictional cases, so a sample scan can never end up in a patient's record.
"""
import json
import os
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as S

from api.common import consents
from api.schemas import SimulatorIn
from app import receiver
from app.config import ROOT, settings
from app.db import get_db
from app.models import Consent, Job, Notification, Organization, PatientCase, Study, User, now
from security import audit
from security.auth import need, owned

r = APIRouter(tags=["Simulated MRI machine"])
NAME = "SIMULATED-MRI"
SCANS = {"demo-a": "Sample scan 1", "demo-b": "Sample scan 2", "demo-c": "Sample scan 3, a tumour that does not take up contrast"}
LIMIT = 180  # seconds for one transfer


@dataclass
class Run:
    case_id: str
    case: str
    since: datetime = field(default_factory=now)
    state: str = "starting"  # starting | sending | sent | failed
    sent: int = 0
    total: int = 0
    series: dict[str, list[int]] = field(default_factory=dict)
    error: str | None = None


runs: dict[str, Run] = {}  # the latest one of each hospital
lock = threading.Lock()


def available(db, u: User) -> bool:
    s = settings()
    return s.env != "production" and receiver.running() and s.dicom_senders.get(NAME) == db.get(Organization, u.org_id).name


def work(run: Run, scan: str) -> None:
    keep = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TMPDIR")}  # it gets no NEO key or database address
    p = subprocess.Popen([sys.executable, str(ROOT / "demo" / "mri_machine.py"), run.case, scan, "--port", str(settings().dicom_port), "--json"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=keep)
    stop = threading.Timer(LIMIT, p.kill)
    stop.start()
    try:
        for line in p.stdout:
            e = json.loads(line)
            if e["event"] == "ready":
                run.total = e["total"]
            elif e["event"] == "connected":
                run.state = "sending"
            elif e["event"] == "image":
                run.sent, run.series[e["series"]] = e["sent"], [e["n"], e["of"]]
            elif e["event"] == "sent":
                run.state = "sent"
            elif e["event"] == "no_answer":
                run.error = "NEO's receiver did not answer."
            elif e["event"] == "refused":
                run.error = "NEO refused the scan."
    except ValueError:
        run.error = "The simulated machine stopped unexpectedly."
    finally:
        stop.cancel()
        p.kill()
        p.wait()
        if run.state != "sent":
            run.error = run.error or "The simulated machine stopped before the scan was complete."
            run.state = "failed"


def view(db, run: Run | None) -> dict | None:
    if not run:
        return None
    job = db.scalar(select(Job).join(Study, Study.id == Job.study_id).where(Job.case_id == run.case_id, Study.provenance == "simulated_mri", Job.created_at >= run.since).order_by(Job.created_at.desc()).limit(1))
    no = db.scalar(select(Notification).where(Notification.case_id == run.case_id, Notification.kind == "scan_refused", Notification.created_at >= run.since).order_by(Notification.created_at.desc()).limit(1))
    return {"case_id": run.case_id, "case": run.case, "state": "started" if job else "failed" if no else run.state, "sent": run.sent, "total": run.total,
            "series": [{"name": k, "n": n, "of": of} for k, (n, of) in list(run.series.items())], "error": no.text if no and not job else run.error, "job_id": job.id if job else None}


@r.get("/simulator")
def status(u: User = Depends(need("study.upload")), db: S = Depends(get_db)):
    on = available(db, u)
    cases = db.scalars(select(PatientCase).where(PatientCase.org_id == u.org_id, PatientCase.is_demo, PatientCase.archived_at.is_(None)).order_by(PatientCase.created_at.desc()).limit(100)) if on else []
    return {"available": on, "machine": NAME, "scans": [{"id": k, "title": v} for k, v in SCANS.items()], "cases": [{"id": c.id, "pseudonym": c.pseudonym, "consent": bool(consents(db, c.id).get("clinical_ai", {}).get("granted"))} for c in cases],
            "run": view(db, runs.get(u.org_id)) if on else None}


@r.post("/simulator/send", status_code=202)
def send(b: SimulatorIn, u: User = Depends(need("study.upload")), db: S = Depends(get_db)):
    if not available(db, u):
        raise HTTPException(409, "The simulated MRI machine is not connected. Start NEO with scripts/run-backend.sh.")
    if not b.consent_confirmed:
        raise HTTPException(409, "Record consent for AI-assisted analysis first.")
    with lock:
        old = runs.get(u.org_id)
        if old and old.state in ("starting", "sending"):
            raise HTTPException(409, "The machine is still sending a scan. Wait until it is done.")
        if b.new_case:
            c = PatientCase(org_id=u.org_id, created_by=u.id, is_demo=True, **b.new_case.model_dump())
            db.add(c)
            try:
                db.commit()
            except IntegrityError as e:
                db.rollback()
                raise HTTPException(409, "That case ID is already in use.") from e
            audit.write(db, "case.created", u.id, u.org_id, c.id, c.id)
        else:
            c = owned(db, PatientCase, b.case_id or "", u)
            if not c.is_demo:
                raise HTTPException(409, "The simulated machine sends sample scans, so it can only be used with fictional cases.")
        if not consents(db, c.id).get("clinical_ai", {}).get("granted"):
            db.add(Consent(case_id=c.id, scope="clinical_ai", granted=True, recorded_by=u.id, note="Recorded at the simulated MRI machine"))
            db.commit()
            audit.write(db, "consent.granted", u.id, u.org_id, c.id, c.id, scope="clinical_ai")
        run = runs[u.org_id] = Run(c.id, c.pseudonym)
    threading.Thread(target=work, args=(run, b.scan), daemon=True, name="neo-simulator").start()
    return view(db, run)
