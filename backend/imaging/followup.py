"""Compare two studies of one case."""
import numpy as np
from sqlalchemy import select

from app.models import Followup, Lesion, PatientCase, Study
from imaging.geometry import brain_mask
from imaging.longitudinal import compare, register, warp
from segmentation import service as seg


def compute(db, case: PatientCase, base: Study, cur: Study, user: str) -> Followup:
    sb, sc = seg.latest(db, base.id, True) or seg.latest(db, base.id), seg.latest(db, cur.id, True) or seg.latest(db, cur.id)
    if not sb or not sc:
        raise ValueError("Both studies need a segmentation before they can be compared.")
    if not (seg.primary(db, base.id).is_volume and seg.primary(db, cur.id).is_volume):
        raise ValueError("Single pictures have no scale, so they cannot be compared. Choose two full MRI scans.")
    vb, ab = seg.load_series(seg.primary(db, base.id))
    vc, ac = seg.load_series(seg.primary(db, cur.id))
    bb, _ = brain_mask(vb, np.linalg.norm(ab[:3, :3], axis=0), base.modality)
    tx, reg = register(vb, ab, vc, ac, bb)
    lesions = lambda s: [{k: getattr(x, k) for k in ("label", "volume_ml", "max_diameter_mm", "centroid_vox", "location")}  # noqa: E731
                         for x in db.scalars(select(Lesion).where(Lesion.segmentation_id == s.id, Lesion.review != "rejected").order_by(Lesion.label))]
    lb, lc = lesions(sb), lesions(sc)
    rows = compare(lb, lc, seg.load_mask(sb), warp(seg.load_mask(sc), ac, vb, ab, tx, labels=True), ab) if reg["acceptable"] else []
    tb, tc = sum(x["volume_ml"] for x in lb), sum(x["volume_ml"] for x in lc)
    pct = round((tc - tb) / tb * 100, 1) if tb >= .1 else None
    n = lambda k: sum(r["status"] == k for r in rows)  # noqa: E731
    if reg["acceptable"]:
        summary = f"Total tumour volume {tb:.2f} mL to {tc:.2f} mL{f' ({pct:+.0f}%)' if pct is not None else ''}. {n('new')} new, {n('larger')} larger, {n('smaller')} smaller, {n('stable')} stable, {n('not_seen')} no longer seen."
    else:
        summary = f"Total tumour volume {tb:.2f} mL to {tc:.2f} mL. The two scans could not be lined up reliably, so single areas were not matched. Compare them side by side."
    f = Followup(case_id=case.id, baseline_study_id=base.id, current_study_id=cur.id, created_by=user, result={
        "registration": reg, "lesions": rows, "baseline_total_ml": round(tb, 3), "current_total_ml": round(tc, 3), "change_pct": pct, "summary": summary,
        "concerning": bool(n("new") or n("larger")), "approved_inputs": bool(sb.approved and sc.approved),
        "note": "Changes within 20% are reported as stable; this tolerance is an engineering default. Growth in the first 12 weeks after radiotherapy can be pseudoprogression and does not by itself mean that the tumour has progressed.",
        "citations": ["rano-2023#2", "eano-glioma-2021#18"]})
    db.add(f)
    db.commit()
    return f
