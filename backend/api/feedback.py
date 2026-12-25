"""The doctor's verdict on the AI's outline, and the corrected outlines that may be used to train the next version.

Nothing here changes a model. Training runs separately, and a new version is used only after it scores better on patients that neither version learned from.
"""
import gzip
import json
import zipfile

import nibabel as nib
import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session as S

from api.common import consents, iso
from api.schemas import FeedbackIn
from app.db import Session, get_db
from app.models import Feedback, Job, PatientCase, Report, Segmentation, Series, Study, User
from security import audit
from security.auth import need, owned
from segmentation import service as seg

r = APIRouter(tags=["Doctor feedback"])
SAME = .9999
NOTE = ("Corrected outlines from NEO for training and testing. Each folder is one scan. ai.nii.gz is the AI's outline and approved.nii.gz the doctor's (1-50 tumour, 200 swelling). "
        "Names, case codes and dates are left out, but the scans still show the shape of the face, so keep them protected. "
        "Scans marked demo are public research scans or examples, not patients of this hospital: leave them out of training. Keep patients apart when you split the data: scans with the same patient number belong to one person.")


def outline(db, job_id: str, source: str | None = None) -> Segmentation | None:
    q = select(Segmentation).where(Segmentation.job_id == job_id)
    return db.scalar((q.where(Segmentation.source == source) if source else q).order_by(Segmentation.version.desc()).limit(1))


def overlap(a: np.ndarray, b: np.ndarray) -> float:
    """Dice over tumour and swelling. A voxel counts only when both outlines call it the same, so 1 means nothing was changed."""
    a, b = (np.where(x == seg.EDEMA_VALUE, 2, x > 0) for x in (a, b))
    n = int((a > 0).sum()) + int((b > 0).sum())
    return 1.0 if n == 0 else 2 * int(((a > 0) & (a == b)).sum()) / n


def save(db, rep: Report, u: User, b: FeedbackIn) -> Feedback:
    """Added to the caller's transaction, so a decision and its feedback are stored together or not at all."""
    f = db.scalar(select(Feedback).where(Feedback.job_id == rep.job_id)) or Feedback(org_id=rep.org_id, case_id=rep.case_id, job_id=rep.job_id, report_id=rep.id)
    f.user_id, f.rating = u.id, b.rating
    f.detail = {} if b.rating == "good" else {"reasons": sorted(set(b.reasons)), "comment": b.comment if "other" in b.reasons else ""}
    ai, last = outline(db, rep.job_id, "model"), outline(db, rep.job_id)
    f.overlap = round(overlap(seg.load_mask(ai), seg.kept_mask(db, last)), 6) if ai and rep.status == "approved" else None
    db.add(f)
    db.flush()
    return f


def row(f: Feedback | None) -> dict | None:
    return {"rating": f.rating, "reasons": f.detail.get("reasons", []), "comment": f.detail.get("comment", ""), "overlap": f.overlap, "at": iso(f.created_at)} if f else None


@r.put("/reports/{rid}/feedback")
def put(rid: str, b: FeedbackIn, u: User = Depends(need("report.approve")), db: S = Depends(get_db)):
    """For a doctor who skipped the question when signing."""
    rep = owned(db, Report, rid, u)
    if rep.status == "draft":
        raise HTTPException(409, "Decide on the report first.")
    f = save(db, rep, u, b)
    db.commit()
    audit.write(db, "feedback.saved", u.id, u.org_id, rid, rep.case_id, rating=b.rating)
    return row(f)


def not_ready(db, f: Feedback, rep: Report) -> str | None:
    """Why a scan cannot be used for training, or None when it can."""
    if rep.status != "approved":
        return "The report was rejected"
    if f.rating != "good" and (f.overlap is None or f.overlap >= SAME):
        return "The doctor found a fault but did not correct the outline"
    if not consents(db, f.case_id).get("research", {}).get("granted"):
        return "The patient has not agreed to training"
    st = db.get(Study, rep.study_id)
    if st.modality != "MR" or not seg.primary(db, st.id).is_volume:
        return "Not a full MRI scan"
    return None


def rows(db, org_id: str) -> list[tuple[Feedback, Report]]:
    return list(db.execute(select(Feedback, Report).join(Report, Report.id == Feedback.report_id).where(Feedback.org_id == org_id).order_by(Feedback.created_at.desc())))


@r.get("/feedback")
def overview(u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    got = rows(db, u.org_id)
    names = {x.id: x.name for x in db.scalars(select(User).where(User.org_id == u.org_id))}
    items = []
    for f, rep in got:
        why = not_ready(db, f, rep)
        items.append({**row(f), "report_id": rep.id, "number": rep.number, "case_id": f.case_id, "case": db.get(PatientCase, f.case_id).pseudonym, "by": names.get(f.user_id), "ready": why is None, "why_not": why})
    lap = [f.overlap for f, _ in got if f.overlap is not None]
    decided = db.scalar(select(func.count()).select_from(Report).where(Report.org_id == u.org_id, Report.status != "draft"))
    return {"items": items[:200], "rated": len(got), "unrated": decided - len(got), "ready": sum(i["ready"] for i in items),
            "ratings": {k: sum(f.rating == k for f, _ in got) for k in ("good", "small_fixes", "wrong")},
            "reasons": {k: n for k in ("missed", "too_much", "wrong_place", "swelling", "other") if (n := sum(k in f.detail.get("reasons", []) for f, _ in got))},
            "compared": len(lap), "unchanged": sum(x >= SAME for x in lap), "mean_overlap": round(sum(lap) / len(lap), 4) if lap else None}


class Pipe:
    """Lets zipfile write into a response piece by piece, so no scan is written to disk and only one is in memory."""

    def __init__(self):
        self.parts = []

    def write(self, b):
        self.parts.append(bytes(b))
        return len(b)

    def flush(self):
        pass

    def take(self) -> bytes:
        out, self.parts = b"".join(self.parts), []
        return out


@r.get("/feedback/export")
def export(u: User = Depends(need("report.approve")), db: S = Depends(get_db)):
    if not any(not_ready(db, f, rep) is None for f, rep in rows(db, u.org_id)):
        raise HTTPException(409, "No scan is ready for training yet.")
    org, user = u.org_id, u.id

    def body():
        out, about, people = Pipe(), [], {}
        with Session() as s, zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
            for f, rep in reversed(rows(s, org)):
                if not_ready(s, f, rep):  # asked again here, because permission can be withdrawn at any time
                    continue
                st, c = s.get(Study, rep.study_id), s.get(PatientCase, f.case_id)
                name, last, ai = f"scan-{len(about) + 1:04d}", outline(s, f.job_id), outline(s, f.job_id, "model")
                put = lambda n, a, aff, name=name: z.writestr(f"{name}/{n}.nii.gz", gzip.compress(nib.Nifti1Image(a, aff).to_bytes(), 3))  # noqa: E731
                prim, files = seg.primary(s, st.id), []
                for i, x in enumerate(s.scalars(select(Series).where(Series.study_id == st.id).order_by(Series.sequence))):
                    v, aff = seg.load_series(x)
                    if x.is_volume:
                        files.append({"file": f"series-{i + 1}-{x.sequence}.nii.gz", "sequence": x.sequence, "outlines_match_this_grid": x.id == prim.id})
                        put(files[-1]["file"].removesuffix(".nii.gz"), v, aff)
                        yield out.take()
                aff = np.array(prim.affine)
                put("approved", seg.kept_mask(s, last), aff)
                if ai:
                    put("ai", seg.load_mask(ai), aff)
                job = s.get(Job, f.job_id)
                about.append({"scan": name, "patient": people.setdefault(f.case_id, len(people) + 1), "demo": c.is_demo or st.provenance not in ("uploaded", "received"), "series": files, "rating": f.rating,
                              "reasons": f.detail.get("reasons", []), "overlap_ai_and_approved": f.overlap, "models": [f"{m['name']} {m['version']}" for m in (job.result or {}).get("detection", {}).get("models", [])]})
                audit.write(s, "training.exported", user, org, f.report_id, f.case_id)
                yield out.take()
            z.writestr("about.json", json.dumps({"note": NOTE, "scans": about}, indent=1))
        yield out.take()

    return StreamingResponse(body(), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="neo-training-scans.zip"', "Cache-Control": "private, no-store"})
