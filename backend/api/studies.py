import gzip
import json
import re
import zlib

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session as S

from api.common import consents, study_row
from api.schemas import Marks, UploadIn
from app.config import settings
from app.db import get_db
from app.models import Artifact, Job, Lesion, PatientCase, Series, Study, Upload, User, uid
from imaging.geometry import pack, quality, unpack
from imaging.ingest import RejectedFile, classify_sequence, intake
from inference.engine import resize
from security import audit
from security.auth import need, owned
from security.crypto import pseudo_uid, storage
from segmentation import service as seg

r = APIRouter(tags=["Imaging"])
CHUNK = 4 * 1024 * 1024
PREFER = ["T1CE", "FLAIR", "T1", "T2", "CTCE", "CT", "SWI", "DWI", "ADC", "unknown"]


def ckey(u: Upload, f: int, n: int) -> str:
    return f"{u.org_id}/uploads/{u.id}-{f}-{n}.part"


@r.post("/uploads", status_code=201)
def start_upload(b: UploadIn, u: User = Depends(need("study.upload")), db: S = Depends(get_db)):
    owned(db, PatientCase, b.case_id, u)
    if not b.consent_confirmed or not consents(db, b.case_id).get("clinical_ai", {}).get("granted"):
        raise HTTPException(409, "Record consent for AI-assisted analysis before uploading images.")
    if sum(f.size for f in b.files) > settings().max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Uploads are limited to {settings().max_upload_mb} MB.")
    up = Upload(org_id=u.org_id, case_id=b.case_id, user_id=u.id, files=[{"size": f.size, "chunks": -(-f.size // CHUNK), "sequence": classify_sequence(re.sub(r"[_\W]+", " ", f.name))} for f in b.files],
                context={"modality": b.modality, "sequence": b.sequence, "study_date": b.study_date.isoformat(), "label": b.label})
    db.add(up)
    db.commit()
    return {"id": up.id, "chunk_size": CHUNK, "files": up.files}


@r.get("/uploads/{uid_}")
def upload_status(uid_: str, u: User = Depends(need("study.upload")), db: S = Depends(get_db)):
    """Lists the chunks already received, so an interrupted upload can resume."""
    up = owned(db, Upload, uid_, u)
    return {"id": up.id, "status": up.status, "error": up.error, "study_id": up.study_id, "chunk_size": CHUNK,
            "received": [[n for n in range(f["chunks"]) if storage.exists(ckey(up, i, n))] for i, f in enumerate(up.files)] if up.status == "open" else []}


@r.put("/uploads/{uid_}/{file}/{chunk}", status_code=204)
async def put_chunk(uid_: str, file: int, chunk: int, req: Request, u: User = Depends(need("study.upload")), db: S = Depends(get_db)):
    up = owned(db, Upload, uid_, u)
    if up.status != "open" or not 0 <= file < len(up.files) or not 0 <= chunk < up.files[file]["chunks"]:
        raise HTTPException(409, "This part does not belong to an open upload.")
    f = up.files[file]
    want = CHUNK if chunk < f["chunks"] - 1 else f["size"] - CHUNK * (f["chunks"] - 1)
    body = bytearray()
    async for part in req.stream():
        body += part
        if len(body) > want:
            raise HTTPException(413, "The part is larger than declared.")
    if len(body) != want:
        raise HTTPException(400, "The part arrived incomplete. Send it again.")
    storage.put(ckey(up, file, chunk), bytes(body))


@r.post("/uploads/{uid_}/complete", status_code=201)
def complete(uid_: str, u: User = Depends(need("study.upload")), db: S = Depends(get_db)):
    up = owned(db, Upload, uid_, u)
    if up.status != "open":
        raise HTTPException(409, "This upload is already closed.")
    keys = [[ckey(up, i, n) for n in range(f["chunks"])] for i, f in enumerate(up.files)]
    if not all(storage.exists(k) for ks in keys for k in ks):
        raise HTTPException(409, "Some parts have not arrived yet.")
    up.status = "processing"
    db.commit()
    try:
        st = ingest(db, u.org_id, up.case_id, [b"".join(storage.get(k) for k in ks) for ks in keys], **up.context, hints=[f.get("sequence", "unknown") for f in up.files])
        up.status, up.study_id = "complete", st.id
        db.commit()
    except RejectedFile as e:
        db.rollback()
        up.status, up.error = "rejected", str(e)
        db.commit()
        audit.write(db, "study.rejected", u.id, u.org_id, up.id, up.case_id)
        raise HTTPException(422, str(e)) from e
    except Exception:
        db.rollback()
        up.status, up.error = "rejected", "The images could not be processed."
        db.commit()
        raise
    finally:
        for ks in keys:
            for k in ks:
                storage.delete(k)
    audit.write(db, "study.uploaded", u.id, u.org_id, st.id, up.case_id, identifiers_removed=len(st.privacy["removed_tags"]), quality=st.quality["rating"])
    return study_row(db, st)


def ingest(db, org_id: str, case_id: str, blobs: list[bytes], modality: str, sequence: str, study_date: str, label: str = "", provenance: str = "uploaded", hints: list[str] | None = None) -> Study:
    """`hints` holds what each file name says about its MRI series. The names themselves are not kept."""
    got = intake(blobs)
    if modality == "MR" and hints and len(hints) == len(got.volumes) > 1:
        for v, h in zip(got.volumes, hints, strict=True):
            v.sequence = h if v.sequence == "unknown" else v.sequence
    if len(got.volumes) > 12:
        raise RejectedFile("A study can hold up to 12 series.")
    for v in got.volumes:
        if v.modality in ("MR", "CT") and modality in ("MR", "CT") and v.modality != modality:
            raise RejectedFile(f"You selected {modality}, but the files say {v.modality}.")
        if v.sequence == "unknown":
            v.sequence = sequence if sequence != "auto" and len(got.volumes) == 1 else modality if modality != "MR" else "unknown"
    vol = [v for v in got.volumes if v.data.ndim == 3]
    prim = min(vol or got.volumes, key=lambda v: PREFER.index(v.sequence) if v.sequence in PREFER else 99)
    seqs = sorted({v.sequence for v in got.volumes if v.sequence != "unknown"})
    q = quality(prim.data, prim.affine, modality, seqs, prim.warnings)
    st = Study(org_id=org_id, case_id=case_id, study_date=study_date, modality=modality, label=re.sub(r"[^\w .,()+-]", "", label), provenance=provenance, quality=q, warnings=got.warnings + [w for w in prim.warnings if ":" not in w],
               privacy={"removed_tags": got.removed_tags, "private_tags_removed": got.private_tags_removed, "burned_in": got.burned_in, "file_kind": got.file_kind, "original_retained": False})
    db.add(st)
    db.flush()
    for v in got.volumes:
        sid = uid()
        key = f"{org_id}/{st.id}/series-{sid}.npz"
        arr = {"data": v.data} if v.affine is None else {"data": v.data, "affine": v.affine}
        db.add(Series(id=sid, study_id=st.id, sequence=v.sequence, contrast=v.contrast, dims=list(v.data.shape), spacing=v.spacing, affine=v.affine.tolist() if v.affine is not None else None,
                      is_volume=v.data.ndim == 3, is_primary=v is prim, storage_key=key, sha256=storage.put(key, pack(**arr)), tags=v.tags | ({"uid": pseudo_uid(org_id, v.uid)} if v.uid else {})))
    db.commit()
    return st


@r.get("/studies/{sid}")
def get_study(sid: str, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    from agents.nodes import as_dict

    s = owned(db, Study, sid, u)
    sg = seg.latest(db, sid)
    les = [as_dict(x) for x in db.scalars(select(Lesion).where(Lesion.segmentation_id == sg.id).order_by(Lesion.label))] if sg else []
    arts = {a.kind: {"id": a.id, "meta": a.meta} for a in db.scalars(select(Artifact).where(Artifact.study_id == sid).order_by(Artifact.created_at))}
    return {**study_row(db, s), "case": db.get(PatientCase, s.case_id).pseudonym, "lesions": les, "artifacts": arts}


def raw(a: np.ndarray, low: bool, nearest: bool, headers: dict) -> Response:
    """uint8 voxels, x fastest. Low-bandwidth mode halves each dimension, about one eighth of the data."""
    if low and a.ndim == 3:
        a = a[::2, ::2, ::2] if nearest else np.clip(resize(a, [(n + 1) // 2 for n in a.shape]), 0, 255).astype(np.uint8)
    body = gzip.compress(np.asfortranarray(a).tobytes(order="F"), 3)
    return Response(body, media_type="application/octet-stream", headers={"Content-Encoding": "gzip", "X-Dims": ",".join(map(str, a.shape)), "Cache-Control": "private, no-store", **headers})


@r.get("/studies/{sid}/volume")
def volume(sid: str, series: str | None = None, low: bool = False, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    st = owned(db, Study, sid, u)
    s = db.get(Series, series) if series else seg.primary(db, sid)
    if not s or s.study_id != sid:
        raise HTTPException(404, "Not found.")
    v, _ = seg.load_series(s)
    lo, hi = (-100.0, 300.0) if st.modality == "CT" else (float(min(v.min(), 0)), float(np.percentile(v[v > 0], 99.9)) if (v > 0).any() else 1.0)
    a = np.clip((v - lo) / max(hi - lo, 1e-6) * 255, 0, 255).astype(np.uint8)
    audit.write(db, "study.viewed", u.id, u.org_id, sid, st.case_id)
    return raw(a, low, False, {"X-Range": f"{lo},{hi}"})


@r.get("/studies/{sid}/mask")
def mask(sid: str, low: bool = False, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    owned(db, Study, sid, u)
    sg = seg.latest(db, sid)
    if not sg:
        raise HTTPException(404, "There is no segmentation yet.")
    return raw(seg.load_mask(sg), low, True, {"X-Version": str(sg.version)})


@r.get("/studies/{sid}/overlay/{kind}")
def overlay(sid: str, kind: str, low: bool = False, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    owned(db, Study, sid, u)
    src = {"heatmap": ("heatmap", "heatmap"), "uncertainty": ("probability", "std"), "second": ("probability", "second"), "signs": ("signs", "signs")}.get(kind)
    a = src and db.scalar(select(Artifact).where(Artifact.study_id == sid, Artifact.kind == src[0]).order_by(Artifact.created_at.desc()).limit(1))
    z = unpack(storage.get(a.storage_key)) if a else {}
    if not a or src[1] not in z:
        raise HTTPException(404, "This overlay is not available for the study.")
    v = z[src[1]]
    return raw(np.clip(v.astype(np.float32) * 4, 0, 255).astype(np.uint8) if kind == "uncertainty" else v, low, kind == "signs", {})


@r.put("/studies/{sid}/segmentation")
async def edit_segmentation(sid: str, req: Request, u: User = Depends(need("review.decide")), db: S = Depends(get_db)):
    """Clinician-corrected mask: gzip of uint8 voxels at native size (1-50 lesion, 200 edema). Lesions are re-split and re-measured."""
    st = owned(db, Study, sid, u)
    cur = seg.latest(db, sid)
    j = db.scalar(select(Job).where(Job.study_id == sid).order_by(Job.created_at.desc()).limit(1))
    if not cur or not j or j.status != "awaiting_review" or (j.pending or {}).get("kind") != "final_review":
        raise HTTPException(409, "The outline can be changed only during the final review. Start a new analysis to change it now.")
    ser = seg.primary(db, sid)
    n = int(np.prod(ser.dims))
    body = await req.body()
    if len(body) > 60_000_000:
        raise HTTPException(413, "The mask is too large.")
    try:
        d = zlib.decompressobj(31)
        data = d.decompress(body, n + 1)
    except zlib.error as e:
        raise HTTPException(400, "The mask could not be read.") from e
    if len(data) != n:
        raise HTTPException(400, "The mask does not match the scan dimensions.")
    m = np.frombuffer(data, np.uint8).reshape(ser.dims, order="F")
    from starlette.concurrency import run_in_threadpool

    from api.jobs import corrected

    def work():
        new = seg.store(db, u.org_id, st, (m > 0) & (m <= 50), m == seg.EDEMA_VALUE, source="clinician", job_id=j.id, user=u.id)
        audit.write(db, "segmentation.edited", u.id, u.org_id, sid, st.case_id, version=new.version, changed_voxels=int((seg.load_mask(cur) != seg.load_mask(new)).sum()))
        corrected(db, j, u, ["outline"])  # the coordinator repeats the 3D model, the measurements and the draft

    await run_in_threadpool(work)
    return get_study(sid, u, db)


def _marks(db, sid: str) -> Artifact | None:
    return db.scalar(select(Artifact).where(Artifact.study_id == sid, Artifact.kind == "annotations").limit(1))


@r.get("/studies/{sid}/annotations")
def get_marks(sid: str, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    owned(db, Study, sid, u)
    a = _marks(db, sid)
    return {"items": json.loads(storage.get(a.storage_key)) if a else []}


@r.put("/studies/{sid}/annotations")
def put_marks(sid: str, b: Marks, u: User = Depends(need("case.write")), db: S = Depends(get_db)):
    """Rulers and notes in voxel coordinates, stored encrypted like the images."""
    st = owned(db, Study, sid, u)
    a = _marks(db, sid)
    key = a.storage_key if a else f"{u.org_id}/{sid}/annotations.json"
    storage.put(key, json.dumps(b.model_dump()["items"]).encode())
    if not a:
        db.add(Artifact(study_id=sid, kind="annotations", storage_key=key, meta={}))
        db.commit()
    audit.write(db, "annotations.saved", u.id, u.org_id, sid, st.case_id, count=len(b.items))
    return b.model_dump()


@r.get("/studies/{sid}/mesh")
def mesh_file(sid: str, format: str = "glb", u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    import io

    import trimesh

    from reconstruction.mesh import export

    st = owned(db, Study, sid, u)
    a = db.scalar(select(Artifact).where(Artifact.study_id == sid, Artifact.kind == "mesh_glb").order_by(Artifact.created_at.desc()).limit(1))
    if not a:
        raise HTTPException(404, "There is no 3D reconstruction. It needs volumetric data and a finished segmentation.")
    if format not in ("glb", "stl", "obj"):
        raise HTTPException(400, "Choose glb, stl or obj.")
    b = storage.get(a.storage_key)
    if format != "glb":
        b = export(trimesh.load(io.BytesIO(b), file_type="glb", process=False), format)
        audit.write(db, "mesh.exported", u.id, u.org_id, sid, st.case_id, format=format)
    return Response(b, media_type={"glb": "model/gltf-binary", "stl": "model/stl", "obj": "text/plain"}[format], headers={"Content-Disposition": f'attachment; filename="study-{sid[:8]}.{format}"', "Cache-Control": "private, no-store"})


@r.get("/studies/{sid}/seg.nii.gz")
def export_mask(sid: str, u: User = Depends(need("case.read")), db: S = Depends(get_db)):
    import nibabel as nib

    st = owned(db, Study, sid, u)
    sg = seg.latest(db, sid)
    if not sg:
        raise HTTPException(404, "There is no segmentation yet.")
    v, aff = seg.load_series(seg.primary(db, sid))
    if v.ndim == 2:
        from io import BytesIO

        from PIL import Image

        f = BytesIO()
        Image.fromarray((seg.load_mask(sg) > 0).astype(np.uint8) * 255).save(f, "PNG")
        audit.write(db, "mask.exported", u.id, u.org_id, sid, st.case_id)
        return Response(f.getvalue(), media_type="image/png", headers={"Content-Disposition": f'attachment; filename="segmentation-{sid[:8]}.png"'})
    audit.write(db, "mask.exported", u.id, u.org_id, sid, st.case_id)
    return Response(gzip.compress(nib.Nifti1Image(seg.load_mask(sg), aff).to_bytes()), media_type="application/gzip", headers={"Content-Disposition": f'attachment; filename="segmentation-{sid[:8]}.nii.gz"'})
