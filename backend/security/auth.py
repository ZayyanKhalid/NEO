"""Passwords, tokens, roles and request guards."""
import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session as S

from app.config import settings
from app.db import get_db
from app.models import AuthToken, PatientCase, User, now
from security.crypto import derive

ph = PasswordHasher()  # Argon2id
DUMMY = ph.hash("not-a-real-password")
bearer = HTTPBearer(auto_error=False)

ROLES = {
    # Administrators run the system; they deliberately cannot open clinical records.
    "admin": ["users.manage", "audit.read", "kb.manage", "system.read"],
    "clinician": ["case.read", "case.write", "study.upload", "analysis.run", "review.decide", "report.approve", "kb.read", "users.list"],
    "technician": ["case.read", "case.write", "study.upload", "analysis.run", "kb.read"],
    "patient": ["portal.read"],
}


def hash_pw(p: str) -> str:
    return ph.hash(p)


def check_pw(h: str | None, p: str) -> bool:
    try:
        return ph.verify(h or DUMMY, p) and h is not None
    except VerificationError:
        return False


def password_problem(p: str) -> str | None:
    if len(p) < 12:
        return "Use at least 12 characters."
    if len(set(p)) < 6 or p.lower() in {"password1234", "123456789012", "twistedminds1"}:
        return "That password is too easy to guess."
    return None


def access_token(u: User) -> str:
    t = int(time.time())
    return jwt.encode({"sub": u.id, "org": u.org_id, "iat": t, "exp": t + settings().access_minutes * 60, "typ": "access"}, derive("jwt"), "HS256")


def sha(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def issue(db: S, user: User, kind: str, ttl: timedelta, family: str | None = None) -> str:
    raw = secrets.token_urlsafe(32)
    db.add(AuthToken(user_id=user.id, kind=kind, family=family or secrets.token_hex(16), token_hash=sha(raw), expires_at=now() + ttl))
    return raw


def current_user(request: Request, cred: HTTPAuthorizationCredentials | None = Depends(bearer), db: S = Depends(get_db)) -> User:
    if cred is None:
        raise HTTPException(401, "Sign in to continue.")
    try:
        c = jwt.decode(cred.credentials, derive("jwt"), ["HS256"], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError as e:
        raise HTTPException(401, "Your session has expired. Sign in again.") from e
    u = db.get(User, c["sub"])
    if not u or u.status != "active" or c.get("typ") != "access":
        raise HTTPException(401, "Sign in to continue.")
    request.state.user = u
    return u


def need(perm: str):
    def dep(u: User = Depends(current_user)) -> User:
        if perm not in ROLES.get(u.role, []):
            raise HTTPException(403, "Your role does not allow this.")
        return u
    return dep


def owned(db: S, model, id_: str, u: User):
    """Fetch a tenant row or 404. Cross-tenant ids look exactly like missing ones."""
    row = db.get(model, id_)
    if row is None or row.org_id != u.org_id:
        raise HTTPException(404, "Not found.")
    if isinstance(row, PatientCase) and row.archived_at:
        raise HTTPException(404, "Not found.")
    return row


class RateLimiter:
    """Sliding window, per process. Put a shared limiter at the proxy when running several replicas."""

    def __init__(self):
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str, limit: int, window: float = 60.0) -> None:
        t = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and q[0] < t - window:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(429, "Too many requests. Wait a minute and try again.", headers={"Retry-After": "60"})
            q.append(t)
            if len(self.hits) > 10000:
                self.hits = defaultdict(deque, {k: v for k, v in self.hits.items() if v and v[-1] > t - window})


limiter = RateLimiter()
