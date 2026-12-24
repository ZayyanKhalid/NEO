"""Turn probabilities (or a clinician's edited mask) into stored, measured, versioned segmentations."""
import numpy as np
from sqlalchemy import func, select

from app.models import Lesion, Segmentation, Series, uid
from imaging.geometry import brain_mask, measure, pack, unpack
from imaging.picture import measure_picture
from security.crypto import storage

EDEMA_VALUE = 200  # lesions use 1..50


def primary(db, study_id: str) -> Series:
    s = db.scalar(select(Series).where(Series.study_id == study_id, Series.is_primary))
    if s is None:
        raise LookupError("study has no primary series")
    return s


def load_series(s: Series) -> tuple[np.ndarray, np.ndarray | None]:
    z = unpack(storage.get(s.storage_key))
    return z["data"].astype(np.float32), z.get("affine")


def load_mask(seg: Segmentation) -> np.ndarray:
    return unpack(storage.get(seg.storage_key))["mask"]


def kept_mask(db, sg: Segmentation) -> np.ndarray:
    """The outline without the areas a doctor took out. Swelling goes when no area is left."""
    m = load_mask(sg)
    out = {x.label for x in db.scalars(select(Lesion).where(Lesion.segmentation_id == sg.id, Lesion.review == "rejected"))}
    if out:
        m = np.where(np.isin(m, list(out)), 0, m)
        if not ((m > 0) & (m <= 50)).any():
            m = np.zeros_like(m)
    return m


def latest(db, study_id: str, approved: bool | None = None) -> Segmentation | None:
    q = select(Segmentation).where(Segmentation.study_id == study_id).order_by(Segmentation.version.desc()).limit(1)
    return db.scalar(q if approved is None else q.where(Segmentation.approved == approved))


def store(db, org_id, study, lesion_mask, edema_mask, *, source, job_id=None, user="system", probs=None) -> Segmentation:
    ser = primary(db, study.id)
    v, aff = load_series(ser)
    brain, _ = brain_mask(v, ser.spacing, study.modality)
    p = probs or {}
    if v.ndim == 2:
        lab, items = measure_picture(lesion_mask, brain, p.get("lesion"), p.get("std"))
        edema_mask = np.zeros(v.shape, bool)
    else:
        lab, items = measure(lesion_mask & brain, v, brain, aff, p.get("lesion"), p.get("std"), p["second"] > .5 if "second" in p else None)
    if v.ndim == 3 and ser.sequence != "T1CE":  # rim and core brightness mean something only on T1 after contrast
        for it in items:
            it["features"] = {}
    ed = edema_mask & brain & (lab == 0)
    if not items:
        ed = np.zeros_like(ed)
    out = lab.copy()
    out[ed] = EDEMA_VALUE
    version = (db.scalar(select(func.max(Segmentation.version)).where(Segmentation.study_id == study.id)) or 0) + 1
    sid = uid()
    key = f"{org_id}/{study.id}/seg-{sid}.npz"
    storage.put(key, pack(mask=out))
    seg = Segmentation(id=sid, study_id=study.id, job_id=job_id, version=version, source=source, storage_key=key, created_by=user,
                       edema_ml=round(float(ed.sum()) * float(np.prod(ser.spacing)) / 1000, 3) if v.ndim == 3 else 0.0)
    db.add(seg)
    db.flush()
    db.add_all(Lesion(segmentation_id=seg.id, study_id=study.id, **it) for it in items)
    db.commit()
    return seg
