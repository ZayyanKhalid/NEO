"""Database-backed job queue. Runs inside the API process by default, or standalone: python -m app.worker"""
import logging
import threading
import time
from datetime import timedelta

from langgraph.types import Command
from sqlalchemy import select, update

from agents.graph import compiled
from agents.nodes import Stopped
from agents.registry import GATES
from app.db import Session
from app.models import Job, Notification, PatientCase, now
from security import audit

log = logging.getLogger("neo.worker")
STALE = timedelta(minutes=5)


def claim() -> str | None:
    with Session() as db:
        for jid in db.scalars(select(Job.id).where(Job.status == "queued").order_by(Job.updated_at).limit(5)):
            if db.execute(update(Job).where(Job.id == jid, Job.status == "queued").values(status="running", updated_at=now())).rowcount == 1:
                db.commit()
                return jid
            db.rollback()
    return None


def requeue_stale() -> None:
    with Session() as db:
        db.execute(update(Job).where(Job.status == "running", Job.updated_at < now() - STALE).values(status="queued"))
        db.commit()


def finish(jid: str, status: str, error: str | None = None, pending: dict | None = None) -> None:
    with Session() as db:
        j = db.get(Job, jid)
        j.status, j.error, j.pending, j.resume = status, error, pending, None
        # an earlier request for review has been answered once the workflow moves on
        db.query(Notification).filter(Notification.case_id == j.case_id, Notification.kind.in_(["review_needed", "scan_received"])).update({"done": True})
        if pending:
            case = db.get(PatientCase, j.case_id)
            db.add(Notification(org_id=j.org_id, case_id=j.case_id, kind="review_needed", text=f"{case.pseudonym}: {GATES[pending['kind']].lower()}."))
        db.commit()
        audit.write(db, f"job.{status}", "agent:coordinator", j.org_id, jid, j.case_id, **({"gate": pending["kind"]} if pending else {}))


def run(jid: str) -> None:
    g, cfg = compiled(), {"configurable": {"thread_id": jid}}
    stop = threading.Event()

    def beat():
        while not stop.wait(20):
            with Session() as db:
                db.execute(update(Job).where(Job.id == jid).values(updated_at=now()))
                db.commit()

    threading.Thread(target=beat, daemon=True).start()
    try:
        with Session() as db:
            resume = db.get(Job, jid).resume
        snap = g.get_state(cfg)
        out = g.invoke(Command(resume=resume) if resume else None if snap.next else {"job_id": jid, "flags": {}}, cfg)
        if ints := out.get("__interrupt__"):
            finish(jid, "awaiting_review", pending=ints[0].value)
        elif out.get("ended") == "stopped":
            finish(jid, "stopped", "Stopped by the reviewing doctor.")
        else:
            finish(jid, "completed")
    except Stopped as e:
        finish(jid, "stopped", str(e))
    except Exception as e:
        log.exception("job %s failed", jid)
        finish(jid, "failed", f"The analysis could not finish ({type(e).__name__}). You can start it again.")
    finally:
        stop.set()


def loop(stop: threading.Event) -> None:
    last = 0.0
    while not stop.is_set():
        try:
            if time.monotonic() - last > 60:
                requeue_stale()
                last = time.monotonic()
            jid = claim()
            if jid:
                run(jid)
            else:
                stop.wait(0.4)
        except Exception:
            log.exception("worker loop error")
            stop.wait(2)


if __name__ == "__main__":
    logging.basicConfig(level="INFO")
    loop(threading.Event())
