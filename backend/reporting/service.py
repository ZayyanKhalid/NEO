import numpy as np
from sqlalchemy import select

from app.models import Artifact, Report, ReportApproval, ReportVersion, Study, TreatmentItem, User
from imaging.geometry import brain_mask, unpack
from reconstruction.mesh import snapshot
from reporting.pdf import picture_rgb, render, slice_rgb
from security.crypto import storage
from segmentation import service as seg


def version(db, r: Report, n: int | None = None) -> ReportVersion:
    return db.scalar(select(ReportVersion).where(ReportVersion.report_id == r.id, ReportVersion.version == (n or r.current_version)))


def scan_images(db, r, st, ser, vol, aff, mask, les, c) -> list:
    images, planes = [], (2, 1, 0)
    images.append(("Original scan at the largest marked area: axial, coronal, sagittal. Radiological display: the left of the image is the patient's right.", [slice_rgb(vol, mask, c, a, ser.spacing, False) for a in planes]))
    if les:
        images.append((("Approved outline" if r.status == "approved" else "Suggested outline, not approved") + ". Red: tumour. Orange: swelling.", [slice_rgb(vol, mask, c, a, ser.spacing) for a in planes]))
        h = db.scalar(select(Artifact).where(Artifact.job_id == r.job_id, Artifact.kind == "heatmap").limit(1))
        if h:
            heat = unpack(storage.get(h.storage_key))["heatmap"].astype(np.float32)
            images.append(("Attention map (HiResCAM): what influenced the model. This is not a tumour outline.", [slice_rgb(vol, mask, c, a, ser.spacing, False, heat) for a in planes]))
    brain, _ = brain_mask(vol, ser.spacing, st.modality)
    images.append(("3D reconstruction from this scan: from above, front and right. In the view from above, the left of the image is the patient's left, opposite to the slices.", [snapshot(brain, mask, aff, seg.EDEMA_VALUE, a) for a in (2, 1, 0)]))
    return images


def pdf(db, r: Report) -> bytes:
    v = version(db, r)
    names = {u.id: u.name for u in db.scalars(select(User).where(User.org_id == r.org_id))}
    hist = [{"version": x.version, "at": f"{x.created_at:%Y-%m-%d %H:%M} UTC", "by": names.get(x.edited_by, "NEO"), "note": x.note}
            for x in db.scalars(select(ReportVersion).where(ReportVersion.report_id == r.id).order_by(ReportVersion.version))]
    ap = db.scalar(select(ReportApproval).where(ReportApproval.report_id == r.id).order_by(ReportApproval.created_at.desc()).limit(1))
    st = db.get(Study, r.study_id)
    ser = seg.primary(db, st.id)
    vol, aff = seg.load_series(ser)
    mask = seg.load_mask(seg.latest(db, st.id))
    keep = [x["label"] for x in v.content["findings"]["lesions"]]
    mask = np.where((mask == seg.EDEMA_VALUE) & bool(keep) | np.isin(mask, keep), mask, 0)
    images = []
    les = v.content["findings"]["lesions"]
    c = max(les, key=lambda x: x["volume_ml"])["centroid_vox"] if les else [s / 2 for s in vol.shape]
    if vol.ndim == 2:
        images.append(("The picture" + (", and the same picture with the outlined area in red." if les else "."), [picture_rgb(vol, mask, x) for x in ((False, True) if les else (False,))]))
    else:
        images = scan_images(db, r, st, ser, vol, aff, mask, les, c)
    items = [{"kind": t.kind, "text": t.text, "why": t.why, "citations": t.citations, "status": t.status} for t in db.scalars(select(TreatmentItem).where(TreatmentItem.job_id == r.job_id))]
    if r.status == "approved":
        items = [t for t in items if t["status"] == "approved"]
    meta = {"number": r.number, "version": r.current_version, "status": r.status, "history": hist,
            "approval": {"decision": ap.decision, "by": names.get(ap.user_id, "Unknown"), "at": f"{ap.created_at:%Y-%m-%d %H:%M} UTC", "comment": ap.comment} if ap else None}
    return render(v.content, meta, images, items)
