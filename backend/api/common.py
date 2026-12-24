from sqlalchemy import func, select

from app.models import ClinicalHistory, Consent, Job, Lesion, Notification, PatientCase, Report, Series, Study
from segmentation import service as seg


def page(db, q, model, page_: int, size: int, fn) -> dict:
    size = min(max(size, 1), 100)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    return {"items": [fn(x) for x in db.scalars(q.offset((max(page_, 1) - 1) * size).limit(size))], "total": total, "page": max(page_, 1), "size": size}


def iso(d):
    return d.isoformat(timespec="seconds") + "Z" if d else None


def consents(db, case_id) -> dict:
    out = {}
    for c in db.scalars(select(Consent).where(Consent.case_id == case_id).order_by(Consent.created_at)):
        out[c.scope] = {"granted": c.granted, "at": iso(c.created_at), "note": c.note}
    return out


def history(db, case_id) -> dict:
    h = db.scalar(select(ClinicalHistory).where(ClinicalHistory.case_id == case_id).order_by(ClinicalHistory.created_at.desc()).limit(1))
    return h.data if h else {}


def case_row(db, c: PatientCase) -> dict:
    st = db.scalar(select(Study).where(Study.case_id == c.id).order_by(Study.study_date.desc(), Study.created_at.desc()).limit(1))
    j = db.scalar(select(Job).where(Job.case_id == c.id).order_by(Job.created_at.desc()).limit(1))
    return {"id": c.id, "pseudonym": c.pseudonym, "age": c.age, "sex": c.sex, "is_demo": c.is_demo, "created_at": iso(c.created_at),
            "studies": db.scalar(select(func.count()).select_from(Study).where(Study.case_id == c.id)), "last_study": st.study_date if st else None,
            "job": {"id": j.id, "status": j.status, "gate": (j.pending or {}).get("kind")} if j else None}


def study_row(db, s: Study) -> dict:
    ser = list(db.scalars(select(Series).where(Series.study_id == s.id)))
    sg = seg.latest(db, s.id)
    j = db.scalar(select(Job).where(Job.study_id == s.id).order_by(Job.created_at.desc()).limit(1))
    les = list(db.scalars(select(Lesion).where(Lesion.segmentation_id == sg.id, Lesion.review != "rejected"))) if sg else []
    return {"id": s.id, "case_id": s.case_id, "study_date": s.study_date, "modality": s.modality, "label": s.label, "provenance": s.provenance, "status": s.status, "privacy": s.privacy,
            "quality": s.quality, "warnings": s.warnings,
            "series": [{"id": x.id, "sequence": x.sequence, "dims": x.dims, "spacing": x.spacing, "affine": x.affine, "is_volume": x.is_volume, "is_primary": x.is_primary, "tags": x.tags} for x in ser],
            "segmentation": {"id": sg.id, "version": sg.version, "source": sg.source, "approved": sg.approved, "edema_ml": sg.edema_ml, "lesions": len(les),
                             "total_ml": round(sum(x.volume_ml for x in les), 3)} if sg else None,
            "job": {"id": j.id, "status": j.status, "gate": (j.pending or {}).get("kind")} if j else None}


def note_row(n: Notification) -> dict:
    return {"id": n.id, "kind": n.kind, "text": n.text, "case_id": n.case_id, "due_date": n.due_date, "done": n.done, "at": iso(n.created_at)}


def report_row(db, r: Report) -> dict:
    c = db.get(PatientCase, r.case_id)
    s = db.get(Study, r.study_id)
    return {"id": r.id, "number": r.number, "status": r.status, "version": r.current_version, "case_id": r.case_id, "case": c.pseudonym, "study_id": r.study_id, "study_date": s.study_date,
            "job_id": r.job_id, "created_at": iso(r.created_at)}
