"""Tamper-evident audit trail (SHA-256 hash chain). Never put identifiers or clinical text in `detail`."""
import hashlib
import json
import threading

from sqlalchemy import select, text
from sqlalchemy.orm import Session as S

from app.models import AuditLog, now

_lock = threading.RLock()
GENESIS = "0" * 64


def _digest(prev, at, org, actor, action, target, case_id, detail) -> str:
    return hashlib.sha256(json.dumps([prev, at, org, actor, action, target, case_id, detail], sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def write(db: S, action: str, actor: str = "system", org_id: str | None = None, target: str = "", case_id: str | None = None, **detail) -> None:
    """Append and commit. Commits immediately so the chain head is never contended for long."""
    with _lock:
        if db.bind.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(727274)"))
        else:
            db.flush()
        prev = db.scalar(select(AuditLog.hash).order_by(AuditLog.seq.desc()).limit(1)) or GENESIS
        at = now().isoformat(timespec="milliseconds")
        db.add(AuditLog(at=at, org_id=org_id, actor=actor, action=action, target=target, case_id=case_id, detail=detail, prev_hash=prev,
                        hash=_digest(prev, at, org_id, actor, action, target, case_id, detail)))
        db.commit()


def verify(db: S) -> dict:
    prev, n = GENESIS, 0
    for r in db.scalars(select(AuditLog).order_by(AuditLog.seq)):
        if r.prev_hash != prev or r.hash != _digest(prev, r.at, r.org_id, r.actor, r.action, r.target, r.case_id, r.detail):
            return {"intact": False, "entries": n, "broken_at": r.seq}
        prev, n = r.hash, n + 1
    return {"intact": True, "entries": n, "broken_at": None}
