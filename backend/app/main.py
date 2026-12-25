import logging
import threading
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import inspect
from starlette.middleware.trustedhost import TrustedHostMiddleware

from api import admin, auth, cases, feedback, jobs, reports, simulator, studies
from app import receiver, worker
from app.config import settings
from app.db import engine as db_engine
from security.auth import limiter

log = logging.getLogger("neo.api")


@asynccontextmanager
async def life(app: FastAPI):
    _ = settings().key  # fail fast when production has no key
    if not inspect(db_engine).has_table("analysis_jobs"):
        raise RuntimeError("The database is not set up. Run: python -m alembic -c database/alembic.ini upgrade head")
    stop, t = threading.Event(), None
    if settings().embedded_worker:
        t = threading.Thread(target=worker.loop, args=(stop,), daemon=True, name="neo-worker")
        t.start()
    inbox = receiver.start() if settings().dicom_port else None
    yield
    stop.set()
    if inbox:
        inbox.close()
    if t:
        t.join(timeout=5)


app = FastAPI(title="NEO", version="0.1.0", lifespan=life, docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None,
              description="Research prototype for brain tumour imaging support. Not a medical device. Every clinical output needs clinician review.")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings().allowed_hosts)
app.add_middleware(CORSMiddleware, allow_origins=settings().cors_origins, allow_credentials=True, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type", "X-Neo"],
                   expose_headers=["X-Dims", "X-Range", "X-Version"])


@app.middleware("http")
async def guard(req: Request, call_next):
    rid = uuid.uuid4().hex[:12]
    try:
        limiter.check(f"all:{req.client.host if req.client else '?'}", 1200)
        res = await call_next(req)
    except HTTPException as e:
        res = JSONResponse({"error": {"message": e.detail, "request_id": rid}}, e.status_code, headers=e.headers)
    except Exception:
        log.exception("request %s failed", rid)  # the path is not logged, since it can hold record ids
        res = JSONResponse({"error": {"message": "Something went wrong on the server. Try again.", "request_id": rid}}, 500)
    res.headers.update({"X-Request-ID": rid, "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Permissions-Policy": "camera=(), microphone=(), geolocation=()"})
    if not req.url.path.startswith("/api/docs"):
        res.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    if settings().env == "production":
        res.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return res


@app.exception_handler(HTTPException)
async def http_error(_: Request, e: HTTPException):
    return JSONResponse({"error": {"message": e.detail}}, e.status_code, headers=e.headers)


@app.exception_handler(RequestValidationError)
async def bad_input(_: Request, e: RequestValidationError):
    # Submitted values are not echoed back: they could be clinical text or a password.
    return JSONResponse({"error": {"message": "Check the highlighted fields.", "fields": [{"field": ".".join(str(x) for x in i["loc"][1:]), "message": i["msg"].removeprefix("Value error, ")} for i in e.errors()]}}, 422)


for m in (auth, cases, studies, jobs, reports, feedback, simulator, admin):
    app.include_router(m.r, prefix="/api")


@app.get("/api/health", tags=["System"])
def health():
    return {"status": "ok"}
