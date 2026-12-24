from datetime import timedelta

import pyotp
from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session as S

from api.schemas import Code, Email, Login, Register, Reset, Token
from app.config import settings
from app.db import get_db
from app.models import AuthToken, Organization, User, now
from security import audit
from security import auth as A
from security.crypto import decrypt, encrypt

r = APIRouter(prefix="/auth", tags=["Authentication"])
COOKIE = "neo_refresh"


def outbox(user: User, subject: str, token: str) -> None:
    """No mail provider is configured. Development writes the message to a local file so the flow can be exercised."""
    if settings().env == "production":
        raise HTTPException(501, "Email delivery is not configured.")
    d = settings().data_dir / "outbox"
    d.mkdir(exist_ok=True, mode=0o700)
    f = d / f"{now():%Y%m%d-%H%M%S-%f}.txt"
    f.write_text(f"To: {user.email}\nSubject: {subject}\n\nToken: {token}\n")
    f.chmod(0o600)


def session(db: S, u: User, resp: Response, family: str | None = None) -> dict:
    raw = A.issue(db, u, "refresh", timedelta(days=settings().refresh_days), family)
    db.commit()
    resp.set_cookie(COOKIE, raw, max_age=settings().refresh_days * 86400, httponly=True, samesite="strict", secure=settings().env == "production", path="/api/auth")
    return {"access_token": A.access_token(u), "expires_in": settings().access_minutes * 60, "user": public(db, u)}


def public(db: S, u: User) -> dict:
    o = db.get(Organization, u.org_id)
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "status": u.status, "email_verified": u.email_verified, "mfa_enabled": u.mfa_enabled,
            "permissions": A.ROLES[u.role], "organization": {"id": o.id, "name": o.name, "low_bandwidth": o.low_bandwidth, "retention_days": o.retention_days}}


def limit(req: Request, what: str, n: int | None = None):
    A.limiter.check(f"{what}:{req.client.host if req.client else '?'}", n or settings().login_rate_per_minute)


@r.post("/login")
def login(b: Login, req: Request, resp: Response, db: S = Depends(get_db)):
    limit(req, "login")
    u = db.scalar(select(User).where(User.email == b.email.lower()))
    if u and u.locked_until and u.locked_until > now():
        raise HTTPException(429, "Too many failed attempts. Try again in 15 minutes.")
    if not A.check_pw(u.password_hash if u else None, b.password):
        if u:
            u.failed_logins += 1
            if u.failed_logins >= 6:
                u.locked_until, u.failed_logins = now() + timedelta(minutes=15), 0
            db.commit()
        audit.write(db, "auth.login_failed", u.id if u else "unknown", u.org_id if u else None)
        raise HTTPException(401, "Email or password is incorrect.")
    if u.status != "active":
        raise HTTPException(403, "This account is waiting for an administrator to activate it." if u.status == "pending" else "This account is disabled.")
    if u.mfa_enabled:
        if not b.code:
            raise HTTPException(401, "mfa_required")
        if not pyotp.TOTP(decrypt(bytes.fromhex(u.mfa_secret), "mfa").decode()).verify(b.code, valid_window=1):
            raise HTTPException(401, "The authentication code is incorrect.")
    u.failed_logins, u.locked_until = 0, None
    out = session(db, u, resp)
    audit.write(db, "auth.login", u.id, u.org_id)
    return out


@r.post("/refresh")
def refresh(resp: Response, x_neo: str | None = Header(None), neo_refresh: str | None = Cookie(None), db: S = Depends(get_db)):
    if x_neo != "1":  # a cross-site form cannot set this header
        raise HTTPException(403, "Missing request header.")
    t = db.scalar(select(AuthToken).where(AuthToken.token_hash == A.sha(neo_refresh or ""), AuthToken.kind == "refresh"))
    if not t:
        raise HTTPException(401, "Sign in to continue.")
    if t.used_at:
        if now() - t.used_at > timedelta(seconds=20):  # replay of a rotated token: end every session in this family
            db.query(AuthToken).filter(AuthToken.family == t.family).delete()
            db.commit()
            audit.write(db, "auth.refresh_reuse", t.user_id)
        raise HTTPException(401, "Sign in to continue.")
    u = db.get(User, t.user_id)
    if t.expires_at < now() or not u or u.status != "active":
        raise HTTPException(401, "Sign in to continue.")
    t.used_at = now()
    return session(db, u, resp, t.family)


@r.post("/logout", status_code=204)
def logout(resp: Response, neo_refresh: str | None = Cookie(None), db: S = Depends(get_db)):
    t = db.scalar(select(AuthToken).where(AuthToken.token_hash == A.sha(neo_refresh or "")))
    if t:
        db.query(AuthToken).filter(AuthToken.family == t.family).delete()
        db.commit()
    resp.delete_cookie(COOKIE, path="/api/auth")


@r.get("/me")
def me(u: User = Depends(A.current_user), db: S = Depends(get_db)):
    return public(db, u)


@r.post("/register", status_code=202)
def register(b: Register, req: Request, db: S = Depends(get_db)):
    limit(req, "register", 5)
    if p := A.password_problem(b.password):
        raise HTTPException(422, p)
    org = db.scalar(select(Organization).where(Organization.name == b.organization))
    if org and not db.scalar(select(User).where(User.email == b.email.lower())):
        u = User(org_id=org.id, email=b.email.lower(), name=b.name, role="clinician", password_hash=A.hash_pw(b.password), status="pending")
        db.add(u)
        db.flush()
        outbox(u, "Verify your NEO email", A.issue(db, u, "verify", timedelta(hours=24)))
        db.commit()
        audit.write(db, "auth.registered", u.id, org.id)
    return {"message": "If the details are valid, a verification message was sent. An administrator must then activate the account."}


def _use(db: S, raw: str, kind: str) -> User:
    t = db.scalar(select(AuthToken).where(AuthToken.token_hash == A.sha(raw), AuthToken.kind == kind))
    if not t or t.used_at or t.expires_at < now():
        raise HTTPException(400, "This link is invalid or has expired.")
    t.used_at = now()
    return db.get(User, t.user_id)


@r.post("/verify-email")
def verify_email(b: Token, req: Request, db: S = Depends(get_db)):
    limit(req, "verify")
    u = _use(db, b.token, "verify")
    u.email_verified = True
    db.commit()
    return {"message": "Email verified. An administrator can now activate the account."}


@r.post("/forgot-password", status_code=202)
def forgot(b: Email, req: Request, db: S = Depends(get_db)):
    limit(req, "forgot", 5)
    u = db.scalar(select(User).where(User.email == b.email.lower(), User.status == "active"))
    if u:
        outbox(u, "Reset your NEO password", A.issue(db, u, "reset", timedelta(minutes=30)))
        db.commit()
    return {"message": "If the account exists, a reset message was sent."}


@r.post("/reset-password")
def reset(b: Reset, req: Request, db: S = Depends(get_db)):
    limit(req, "reset")
    if p := A.password_problem(b.password):
        raise HTTPException(422, p)
    u = _use(db, b.token, "reset")
    u.password_hash, u.failed_logins, u.locked_until = A.hash_pw(b.password), 0, None
    db.query(AuthToken).filter(AuthToken.user_id == u.id, AuthToken.kind == "refresh").delete()
    db.commit()
    audit.write(db, "auth.password_reset", u.id, u.org_id)
    return {"message": "Password changed. Sign in with the new password."}


@r.post("/mfa/setup")
def mfa_setup(u: User = Depends(A.current_user), db: S = Depends(get_db)):
    if u.mfa_enabled:
        raise HTTPException(409, "Two-step sign-in is already on.")
    sec = pyotp.random_base32()
    u.mfa_secret = encrypt(sec.encode(), "mfa").hex()
    db.commit()
    return {"secret": sec, "uri": pyotp.TOTP(sec).provisioning_uri(name=u.email, issuer_name="NEO")}


@r.post("/mfa/enable")
def mfa_enable(b: Code, u: User = Depends(A.current_user), db: S = Depends(get_db)):
    A.limiter.check(f"mfa:{u.id}", 10)
    if not u.mfa_secret or not pyotp.TOTP(decrypt(bytes.fromhex(u.mfa_secret), "mfa").decode()).verify(b.code, valid_window=1):
        raise HTTPException(400, "The code is incorrect.")
    u.mfa_enabled = True
    db.commit()
    audit.write(db, "auth.mfa_enabled", u.id, u.org_id)
    return {"mfa_enabled": True}
