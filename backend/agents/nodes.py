"""Agent implementations. Each runs in its own transaction, records a real execution row and may only use its listed tools."""
import functools
import io
import logging
import threading
import time

import numpy as np
from sqlalchemy import func, select

from agents import clinical, llm, safety
from agents import coordinator as co
from agents.registry import AGENTS, ToolDenied
from app.db import Session, tx
from app.models import (
    AgentExecution,
    Artifact,
    ClinicalHistory,
    Consent,
    Education,
    Evidence,
    Followup,
    GuidelineDoc,
    Job,
    Lesion,
    Notification,
    PatientCase,
    Report,
    ReportVersion,
    Segmentation,
    Series,
    Study,
    TreatmentItem,
    now,
    uid,
)
from clinical_rag.index import get_index, scan_injection
from imaging.geometry import BRAIN_ML, brain_mask, pack, unpack
from imaging.multiseries import align
from inference import engine, findings
from inference.preprocess import SERIES
from reconstruction import mesh
from reporting.content import FINDING_LABELS
from security import audit
from security.crypto import storage
from segmentation import service as seg

log = logging.getLogger("neo.agents")
_result_lock = threading.Lock()
NEEDS = ("T1CE", "FLAIR")  # the networks were trained to work with at least one of these


class Stopped(Exception):
    """The workflow must end here for a stated reason. Not an error to retry."""


class StepProblem(Exception):
    """A step could not do its work, for a reason the doctor can read."""


class Ctx:
    def __init__(self, agent: str, job_id: str, db):
        self.agent, self.job_id, self.db, self.used = agent, job_id, db, []
        self.job = db.get(Job, job_id)
        self.study = db.get(Study, self.job.study_id)

    def use(self, tool: str) -> None:
        if tool not in AGENTS[self.agent][1]:
            audit.write(self.db, "agent.tool_denied", f"agent:{self.agent}", self.job.org_id, tool, self.job.case_id)
            raise ToolDenied(f"{self.agent} may not use {tool}")
        if tool not in self.used:
            self.used.append(tool)

    def history(self) -> dict:
        self.use("read_case")
        h = self.db.scalar(select(ClinicalHistory).where(ClinicalHistory.case_id == self.job.case_id).order_by(ClinicalHistory.created_at.desc()).limit(1))
        return h.data if h else {}

    def case(self) -> PatientCase:
        self.use("read_case")
        return self.db.get(PatientCase, self.job.case_id)

    def volume(self):
        self.use("read_volume")
        s = seg.primary(self.db, self.study.id)
        v, aff = seg.load_series(s)
        return s, v, aff

    def series(self) -> tuple:
        """The main series, its volume and affine, and every MRI series the networks can use, on the main series' grid."""
        s, v, aff = self.volume()
        rows = {x.sequence: x for x in self.db.scalars(select(Series).where(Series.study_id == self.study.id, Series.is_volume, ~Series.is_primary).order_by(Series.created_at.desc())) if x.sequence in SERIES and x.sequence != s.sequence}
        got, skipped = align(v, aff, {k: seg.load_series(x) for k, x in rows.items()})
        return s, v, aff, {**({s.sequence: v} if s.sequence in SERIES else {}), **got}, skipped

    def segmentation(self) -> tuple[Segmentation, list[Lesion]]:
        self.use("read_segmentation")
        s = seg.latest(self.db, self.study.id)
        return s, list(self.db.scalars(select(Lesion).where(Lesion.segmentation_id == s.id).order_by(Lesion.label)))

    def artifact(self, kind: str, data: bytes, ext: str, **meta) -> None:
        self.use("write_artifact")
        a = uid()
        key = f"{self.job.org_id}/{self.study.id}/{kind}-{a}.{ext}"
        storage.put(key, data)
        self.db.add(Artifact(id=a, study_id=self.study.id, job_id=self.job_id, kind=kind, storage_key=key, meta=meta))
        self.db.commit()


def save_result(job_id: str, **kv) -> None:
    with _result_lock, tx() as db:
        j = db.get(Job, job_id)
        j.result = {**(j.result or {}), **kv}


def as_dict(x: Lesion) -> dict:
    return {k: getattr(x, k) for k in ("id", "label", "volume_ml", "max_diameter_mm", "extent_mm", "centroid_mm", "centroid_vox", "location", "features", "uncertainty", "review", "review_reason")}


RUN: dict = {}


def agent(name: str, retries: int = 1):
    def deco(fn):
        @functools.wraps(fn)
        def node(state: dict) -> dict:
            for attempt in range(1, retries + 2):
                with Session() as db:
                    ex = AgentExecution(job_id=state["job_id"], agent=name, status="running", attempt=attempt)
                    db.add(ex)
                    db.commit()
                    ctx = Ctx(name, state["job_id"], db)
                    t0 = time.perf_counter()
                    try:
                        summary, output, update = fn(ctx, state)
                        ex.status, ex.summary, ex.output = "succeeded", summary[:600], {**output, "seconds": round(time.perf_counter() - t0, 2)}
                        err = None
                    except Exception as e:
                        db.rollback()
                        err = e
                        ex.status, ex.error = "failed", str(e)[:400] if isinstance(e, Stopped | StepProblem | ToolDenied | engine.ModelUnavailable) else f"{type(e).__name__} during {name}"
                        if not isinstance(e, Stopped):
                            log.exception("agent %s failed (attempt %s)", name, attempt)
                    ex.tools, ex.finished_at = ctx.used, now()
                    db.commit()
                    audit.write(db, f"agent.{ex.status}", f"agent:{name}", ctx.job.org_id, state["job_id"], ctx.job.case_id, attempt=attempt)
                if err is None:
                    return update if name == "coordinator" else {**update, "done": {name: "done"}}
                if isinstance(err, Stopped | ToolDenied) or name == "coordinator":
                    raise err
                if attempt <= retries:
                    time.sleep(0.3 * attempt)
            return {"done": {name: "failed"}}  # the coordinator decides what to do about it
        node.__name__ = name
        RUN[name] = node
        return node
    return deco


def survey(c: Ctx) -> dict:
    """What kind of scan this is, before anything runs."""
    s = seg.primary(c.db, c.study.id)
    if not s.is_volume and c.study.modality == "MR":
        mode, why = "picture", "Single picture: the picture network outlines the tumour. A picture has no scale, so there is no size in millimetres, no volume and no 3D view."
    elif not s.is_volume:
        mode, why = "limited", "Single CT picture: viewing and annotation only. The AI was trained on MRI."
    elif c.study.modality != "MR":
        mode, why = "manual", "CT: the AI was trained on MRI only, so a doctor must outline the tumour."
    elif not set(NEEDS) & {x.sequence for x in c.db.scalars(select(Series).where(Series.study_id == c.study.id, Series.is_volume))}:
        mode, why = "manual", "The AI needs a T1 scan after contrast or a FLAIR scan. Neither was found, so a doctor must outline the tumour."
    else:
        mode, why = "auto", "Full MRI scan, read by two models." if c.job.second_opinion else "Full MRI scan, read by one model."
    save_result(c.job_id, mode=mode, mode_reason=why)
    return {"mode": mode, "previous": s.is_volume and earlier(c) is not None}


def earlier(c: Ctx) -> Study | None:
    """The latest approved full scan of this patient from before this one."""
    flat = select(Series.study_id).where(Series.is_primary, ~Series.is_volume)
    return c.db.scalar(select(Study).join(Segmentation, Segmentation.study_id == Study.id).where(Study.id.not_in(flat), Study.case_id == c.job.case_id, Study.id != c.study.id, Segmentation.approved,
                                                                                                Study.study_date < c.study.study_date).order_by(Study.study_date.desc()).limit(1))


@agent("coordinator")
def coordinator(c: Ctx, st):
    c.use("read_case")
    first = {} if st.get("mode") else survey(c)
    x = co.think({**st, **first})
    title = lambda k: AGENTS[k][0]  # noqa: E731
    do = [title(k) for k in x.go if k in AGENTS]
    why = f"{(c.job.result or {}).get('mode_reason', '')} {x.why}".strip() if first else x.why
    entry = {"at": now().isoformat(), "why": why, "run": do, "skipped": [{"agent": title(k), "why": w} for k, w in x.skipped.items()], "ahead": [title(k) for k in x.plan], "changed": x.changed,
             "waits": (x.update.get("ask") or {}).get("kind")}
    with _result_lock, tx() as db:
        j = db.get(Job, c.job_id)
        j.result = {**(j.result or {}), "plan": [*(j.result or {}).get("plan", []), entry]}
    if x.changed:
        audit.write(c.db, "plan.changed", "agent:coordinator", c.job.org_id, c.job_id, c.job.case_id, run=x.go)
    msg = why + (f" Next: {', '.join(do)}." if do else "") + "".join(f" Left out {title(k)}: {w}." for k, w in x.skipped.items())
    return msg, {"run": x.go, "changed": x.changed}, {**first, **x.update, "go": x.go}


@agent("privacy")
def privacy(c: Ctx, st):
    c.use("check_consent")
    con = c.db.scalar(select(Consent).where(Consent.case_id == c.job.case_id, Consent.scope == "clinical_ai").order_by(Consent.created_at.desc()).limit(1))
    if not con or not con.granted:
        raise Stopped("There is no active consent for AI-assisted analysis of this case.")
    c.use("read_privacy_result")
    p = c.study.privacy or {}
    c.use("scan_text")
    notes = str(c.history().get("notes") or "")
    inj = scan_injection(notes)
    if inj:
        audit.write(c.db, "security.embedded_instruction", "agent:privacy", c.job.org_id, c.study.id, c.job.case_id, matches=len(inj))
    burned = p.get("burned_in", "clear")
    msg = f"Consent is active. {len(p.get('removed_tags', []))} kind(s) of identifying field removed. Burned-in text check: {burned}."
    if inj:
        msg += " Clinical notes contain instruction-like text, which is treated as data only."
    return msg, {"burned_in": burned, "embedded_instructions": len(inj)}, {"flags": {"burned_in": burned != "clear" and not p.get("cleared_by"), "injection": bool(inj)}}


@agent("preprocessing")
def preprocessing(c: Ctx, st):
    c.use("assess_quality")
    s, v, aff = c.volume()
    b, method = brain_mask(v, s.spacing, c.study.modality)
    if st["mode"] == "picture":
        save_result(c.job_id, brain_mask={"method": method})
        found = b.mean() >= .02
        return (f"Quality: {c.study.quality.get('rating')}. " + ("The head was separated from the background." if found else "No head was found in the picture."), {"rating": c.study.quality.get("rating"), "mask": method},
                {"flags": {"insufficient": c.study.quality.get("rating") == "insufficient"}, "mode": "picture" if found else "manual"})
    ml = float(b.sum()) * float(np.prod(s.spacing)) / 1000
    q = c.study.quality
    odd = not BRAIN_ML[0] <= ml <= BRAIN_ML[1]
    if odd and not any(i["code"] == "brain_outline" for i in q.get("issues", [])):
        q = {**q, "rating": "insufficient", "issues": [*q.get("issues", []), {"level": "block", "code": "brain_outline", "text": f"The brain outline measures {ml:.0f} mL, which does not fit a whole adult brain. The outline may have failed, or part of the brain is missing."}]}
        c.study.quality = q
        c.db.commit()
    insufficient = odd or q.get("rating") == "insufficient"
    save_result(c.job_id, brain_mask={"method": method, "volume_ml": round(ml)})
    note = "Brain mask is approximate; no validated skull-stripping model is installed." if method == "heuristic" else "The image was already skull-stripped."
    return (f"Quality: {q.get('rating')}. {note}", {"rating": q.get("rating"), "brain_ml": round(ml), "mask": method},
            {"flags": {"insufficient": insufficient, "approx_mask": method == "heuristic"}, "mode": "manual" if ml < 200 else st["mode"]})


def picture_detection(c: Ctx):
    s, v, _ = c.volume()
    c.use("run_models")
    try:
        r = engine.predict_picture(v)
    except ValueError as e:
        raise StepProblem(str(e)) from e
    c.artifact("probability", pack(**{k: np.clip(r[k] * 255, 0, 255).astype(np.uint8) for k in ("lesion", "std")}), "npz")
    n = c.db.scalar(select(func.count()).select_from(Series).where(Series.study_id == c.study.id))
    skipped = [f"Only the first of {n} pictures was analysed. Upload each other picture as its own scan."] if n > 1 else []
    reg = engine.registry()[engine.PICTURE]
    out = {"available": True, "picture": True, "share_pct": round(float((r["lesion"] > .5).sum() / max(r["head"].sum(), 1) * 100), 1), "agreement_dice": None, "ood": r["ood"], "series": [], "skipped": skipped,
           "models": [{"name": engine.PICTURE, "version": reg["version"], "training_data": reg["training_data"]}]}
    wrong = ((reg.get("metrics") or {}).get("no_tumor_with_skull") or {}).get("wrongly_marked")
    out["experimental"] = "The AI for single pictures is experimental." + (f" In tests it wrongly marked {wrong} pictures that show no tumour." if wrong else "") + " Upload the full MRI for a better outline."
    save_result(c.job_id, detection=out)
    msg = f"Marked area: {out['share_pct']}% of the head in the picture." + "".join(f" {x}" for x in skipped)
    if r["ood"]["out_of_distribution"]:
        msg += " This picture differs from the training pictures, so the output is unreliable."
    return msg, out, {"flags": {"ood": bool(r["ood"]["out_of_distribution"])}}


@agent("detection")
def detection(c: Ctx, st):
    if st["mode"] == "picture":
        return picture_detection(c)
    s, v, aff, series, skipped = c.series()
    b, _ = brain_mask(v, s.spacing, c.study.modality)
    if not set(NEEDS) & set(series):
        why = "The T1 scan after contrast or FLAIR scan does not line up with the main scan, so the AI could not use it."
        raise StepProblem(why)
    c.use("run_models")
    again = "second_look" in (st.get("tried") or [])
    r = engine.predict(series, b, s.spacing, c.job.second_opinion, thorough=again)
    q = lambda a: np.clip(a * 255, 0, 255).astype(np.uint8)  # noqa: E731
    c.artifact("probability", pack(**{k: q(r[k]) for k in ("lesion", "enhancing", "edema", "std", "second") if k in r}), "npz")
    agree, od = r.get("agreement_dice"), r["ood"]
    reg = engine.registry()
    names = [engine.PRIMARY] + ([r.get("second_name") or engine.SECOND] if c.job.second_opinion else [])
    out = {"available": True, "candidate_ml": round(float((r["lesion"] > .5).sum() * np.prod(s.spacing) / 1000), 2), "agreement_dice": agree, "ood": od, "series": [k for k in SERIES if k in series], "skipped": skipped,
           "second_look": again, "models": [{"name": n, "version": reg[n]["version"], "training_data": reg[n]["training_data"]} for n in names]}
    save_result(c.job_id, detection=out)
    msg = ("Second look. " if again else "") + f"Marked tumour tissue: {out['candidate_ml']} mL, from {', '.join(out['series'])}."
    if agree is not None:
        msg += f" Overlap between the two models: {agree:.2f}."
    msg += "".join(f" {x}" for x in skipped)
    if od.get("out_of_distribution"):
        msg += " This scan differs from the training data, so the output is unreliable."
    return msg, out, {"flags": {"ood": bool(od.get("out_of_distribution")), "disagreement": agree is not None and agree < engine.AGREE}}


def doubtful(x: Lesion) -> bool:
    u = x.uncertainty or {}
    return bool(u) and (u.get("mean_score", 1) < .7 or (u.get("pass_std") or 0) > .15 or u.get("second_model_dice", 1) < .5)


@agent("segmentation")
def segmentation(c: Ctx, st):
    c.use("write_segmentation")
    ser = seg.primary(c.db, c.study.id)
    z = None
    if (st.get("done") or {}).get("detection") == "done":
        c.use("read_artifact")
        a = c.db.scalar(select(Artifact).where(Artifact.job_id == c.job_id, Artifact.kind == "probability").order_by(Artifact.created_at.desc()).limit(1))
        z = {k: x.astype(np.float32) / 255 for k, x in unpack(storage.get(a.storage_key)).items()}
    shape = tuple(ser.dims)
    les = z["lesion"] > .5 if z else np.zeros(shape, bool)
    ed = (z["edema"] > .5) if z and "edema" in z else np.zeros(shape, bool)
    s = seg.store(c.db, c.job.org_id, c.study, les, ed, source="model" if z else "manual_start", job_id=c.job_id, probs=z)
    rows = list(c.db.scalars(select(Lesion).where(Lesion.segmentation_id == s.id)))
    uncertain = [x.label for x in rows if doubtful(x)]
    main = max(rows, key=lambda x: (x.volume_ml, (x.features or {}).get("share_pct", 0)), default=None)
    msg = f"{len(rows)} tumour area(s) in the picture." if z and st["mode"] == "picture" else f"{len(rows)} tumour area(s), {sum(x.volume_ml for x in rows):.2f} mL in total." if z else "No model outlined this scan. The doctor draws the outline on the final screen."
    return msg, {"lesions": len(rows), "version": s.version, "uncertain": uncertain}, {"areas": len(rows), "flags": {"uncertain": bool(uncertain), "unsure": main is not None and doubtful(main)}}


@agent("explainability")
def explainability(c: Ctx, st):
    s, v, aff, series, _ = c.series()
    b, _ = brain_mask(v, s.spacing, c.study.modality)
    c.use("run_attention_map")
    c.use("read_artifact")
    a = c.db.scalar(select(Artifact).where(Artifact.job_id == c.job_id, Artifact.kind == "probability").order_by(Artifact.created_at.desc()).limit(1))
    cam = engine.attention_map(engine.Frame(series, b, s.spacing), unpack(storage.get(a.storage_key))["lesion"].astype(np.float32) / 255)
    if cam is None:
        return "No heatmap: the model marked no tumour.", {"heatmap": False}, {}
    c.artifact("heatmap", pack(heatmap=np.clip(cam * 255, 0, 255).astype(np.uint8)), "npz", method="HiResCAM, decoder stage 2")
    return "Attention map created (HiResCAM). It shows what influenced the model, not where a tumour ends.", {"heatmap": True}, {}


def rebuild_mesh(db, job_org: str, study: Study, job_id: str | None) -> list[dict]:
    ser = seg.primary(db, study.id)
    v, aff = seg.load_series(ser)
    if v.ndim == 2:
        return []
    b, _ = brain_mask(v, ser.spacing, study.modality)
    m = seg.kept_mask(db, seg.latest(db, study.id))
    scene, info = mesh.build(b, m, aff, seg.EDEMA_VALUE)
    a = uid()
    key = f"{job_org}/{study.id}/mesh-{a}.glb"
    storage.put(key, mesh.export(scene, "glb"))
    db.add(Artifact(id=a, study_id=study.id, job_id=job_id, kind="mesh_glb", storage_key=key, meta={"parts": info, "units": "mm", "space": "patient RAS"}))
    db.commit()
    return info


@agent("reconstruction")
def reconstruction(c: Ctx, st):
    for t in ("read_volume", "read_segmentation", "build_mesh", "write_artifact"):
        c.use(t)
    info = rebuild_mesh(c.db, c.job.org_id, c.study, c.job_id)
    les = [p for p in info if p["name"].startswith("lesion")]
    worst = max((abs(p["difference_pct"]) for p in les), default=0)
    return f"3D surfaces built for the brain and {len(les)} tumour area(s). Largest mesh-to-voxel volume difference: {worst:.1f}%.", {"parts": info}, {}


def tumour_findings(db, study: Study, job: Job) -> tuple[dict, np.ndarray | None]:
    """Answers the five findings from the current outline, whether the AI drew it or a clinician corrected it."""
    ser = seg.primary(db, study.id)
    v, aff = seg.load_series(ser)
    if v.ndim == 2:
        why = "One picture cannot show this reliably, so the AI does not answer."
        return {"answers": {k: findings.answer("not_assessable", why) for k in findings.KEYS}, "numbers": {}}, None
    brain, _ = brain_mask(v, ser.spacing, study.modality)
    m = seg.kept_mask(db, seg.latest(db, study.id))
    core, det = (m > 0) & (m <= 50), (job.result or {}).get("detection") or {}
    a = db.scalar(select(Artifact).where(Artifact.job_id == job.id, Artifact.kind == "probability").order_by(Artifact.created_at.desc()).limit(1)) if det.get("available") else None
    z = unpack(storage.get(a.storage_key)) if a else {}
    bright = core & (z["enhancing"].astype(np.uint16) * 2 > z["lesion"]) if a else np.zeros(core.shape, bool)
    return findings.analyse(core, bright, m == seg.EDEMA_VALUE, brain, aff, det.get("series", []), a is not None, bool((det.get("ood") or {}).get("out_of_distribution")))


@agent("findings")
def tumour_features(c: Ctx, st):
    for t in ("read_volume", "read_segmentation", "read_artifact", "write_artifact"):
        c.use(t)
    got, shown = tumour_findings(c.db, c.study, c.db.get(Job, c.job_id, populate_existing=True))
    if shown is not None:
        c.artifact("signs", pack(signs=shown), "npz")
    out = {"available": st["mode"] == "auto", **got} | ({} if st["mode"] == "auto" else {"reason": "No AI model outlined this scan. Outline the tumour to get the answers that can be measured."})
    save_result(c.job_id, signs=out)
    name = lambda want: ", ".join(FINDING_LABELS[k].lower() for k, a in out["answers"].items() if a["state"] == want)  # noqa: E731
    msg = (f"Found: {name('seen')}." if name("seen") else "No finding was marked as seen.") + (f" Unclear: {name('unclear')}." if name("unclear") else "")
    return msg + " The doctor checks these on the final screen.", {"states": {k: a["state"] for k, a in out["answers"].items()}, "numbers": out["numbers"]}, {}


def merged_findings(res: dict) -> dict:
    """What the scan shows: the AI's firm answers, replaced by the doctor's where the doctor corrected them."""
    ai = {k: a["state"] == "seen" for k, a in ((res.get("signs") or {}).get("answers") or {}).items() if a["state"] in ("seen", "not_seen")}
    return ai | (res.get("doctor_findings") or {})


@agent("tumour_assessment")
def tumour_assessment(c: Ctx, st):
    s, rows = c.segmentation()
    res = c.db.get(Job, c.job_id, populate_existing=True).result
    p = clinical.assessment(kept(rows), s.edema_ml, merged_findings(res), not seg.primary(c.db, c.study.id).is_volume)
    save_result(c.job_id, assessment=p)
    return " ".join(p["observations"]) + " " + p["statement"], {"assessment": p["assessment"]}, {}


@agent("comparison")
def comparison(c: Ctx, st):
    """Lines this scan up with the last approved one, so the change in volume is on the final screen."""
    from imaging.followup import compute

    c.use("read_case")
    c.use("read_segmentation")
    c.use("register_studies")
    prev = earlier(c)
    old = select(Followup).where(Followup.current_study_id == c.study.id, Followup.created_by == "agent:comparison")
    for f in c.db.scalars(old):
        c.db.delete(f)
    f = compute(c.db, c.case(), prev, c.study, "agent:comparison")
    r = f.result
    save_result(c.job_id, comparison={"id": f.id, "earlier_date": prev.study_date, "earlier_study_id": prev.id, **{k: r[k] for k in ("baseline_total_ml", "current_total_ml", "change_pct", "summary", "concerning", "lesions", "note")}, "aligned": r["registration"]["acceptable"]})
    return r["summary"], {"registration": r["registration"], "change_pct": r["change_pct"]}, {"flags": {"grown": bool(r["concerning"])}}


@agent("research")
def research(c: Ctx, st):
    c.use("search_guidelines")
    c.use("write_evidence")
    ix = get_index(c.db)
    sg, rows = c.segmentation()
    qs = clinical.questions(c.history(), kept(rows), sg.edema_ml, bool(st.get("previous")))
    c.db.query(Evidence).filter(Evidence.job_id == c.job_id).delete()
    n, empty = 0, []
    for q in qs:
        r = ix.search(q, 3)
        if not r["results"]:
            empty.append(q)
        for h in r["results"]:
            c.db.add(Evidence(job_id=c.job_id, query=q, chunk_id=h["chunk_id"], doc_id=h["doc_id"], score=h["score"]))
            n += 1
    national = c.db.scalar(select(GuidelineDoc).where(GuidelineDoc.id == "pk-hgg-2024"))
    missing = national is not None and "abstract" in national.meta.get("read_level", "")
    c.db.commit()
    msg = f"{n} passages retrieved for {len(qs)} questions." + (f" No suitable passage for {len(empty)}." if empty else "")
    return msg + (" Only the abstract of the Pakistan consensus guideline is loaded." if missing else ""), {"passages": n, "unanswered": empty}, {"flags": {"no_national_guideline": missing, "no_evidence": n == 0}}


def kept(rows):
    """Every marked area the doctor has not taken out."""
    return [as_dict(x) for x in rows if x.review != "rejected"]


@agent("differential")
def differential(c: Ctx, st):
    c.use("search_guidelines")
    h, case = c.history(), c.case()
    _, rows = c.segmentation()
    d = clinical.differential(kept(rows), h, case.age, [m["sequence"] for m in c.study.quality.get("missing", [])], merged_findings(c.db.get(Job, c.job_id, populate_existing=True).result))
    steps = clinical.diagnosis_steps(h, c.study.quality.get("available", []))
    save_result(c.job_id, differential=d, diagnosis_steps=steps)
    return f"{len(d)} alternatives listed with evidence for and against. Order does not imply likelihood.", {"considered": [x["name"] for x in d], "diagnosis_steps_open": len(steps["open"])}, {}


@agent("treatment")
def treatment(c: Ctx, st):
    c.use("search_guidelines")
    h, case = c.history(), c.case()
    _, rows = c.segmentation()
    items = clinical.treatment(h, case.age, len(kept(rows)), get_index(c.db).chunk)
    c.use("write_treatment_options")
    save_result(c.job_id, treatment_draft=items, withheld=[])
    miss = clinical.missing_info(h, case.age)
    return f"{len(items)} guideline passages selected for review." + (f" Missing: {', '.join(miss)}." if miss else ""), {"items": len(items), "missing": miss}, {"missing_info": miss}


@agent("reporting")
def reporting(c: Ctx, st):
    from reporting.content import build_content

    c.use("read_case")
    c.use("read_segmentation")
    c.use("write_report_draft")
    res = c.db.get(Job, c.job_id, populate_existing=True).result
    out = [(t.kind, t.citations, t.reason) for t in c.db.scalars(select(TreatmentItem).where(TreatmentItem.job_id == c.job_id, TreatmentItem.status == "rejected"))]
    c.db.query(TreatmentItem).filter(TreatmentItem.job_id == c.job_id).delete()
    for t in res.get("treatment_draft") or []:
        if t["citations"] in res.get("withheld", []):
            continue
        gone = next((why for k, cs, why in out if (k, cs) == (t["kind"], t["citations"])), None)  # an item the doctor took out stays out
        c.db.add(TreatmentItem(job_id=c.job_id, kind=t["kind"], text=t["text"], why=t["why"], citations=t["citations"], status="rejected" if gone else "pending", reason=gone))
    c.db.flush()
    content = build_content(c.db, c.job_id, st)
    rewrite = bool(res.get("removed"))
    worded = {"used": False, "reason": "The fixed wording is used after a failed check."} if rewrite else llm.word_impression(content["impression"]) if content["findings"]["lesions"] else {"used": False, "reason": "Nothing is outlined, so the fixed wording is used."}
    if worded["used"]:
        content["impression"] = worded.pop("text")
    content["wording"] = worded
    rep = c.db.scalar(select(Report).where(Report.job_id == c.job_id))
    corrected = bool(res.get("corrected"))
    if rep is None:
        rid = uid()
        rep = Report(id=rid, org_id=c.job.org_id, case_id=c.job.case_id, study_id=c.study.id, job_id=c.job_id, number=f"NEO-{now():%y%m%d}-{rid[:6].upper()}")
        c.db.add(rep)
        c.db.flush()
        c.db.add(ReportVersion(report_id=rep.id, version=1, content=content, edited_by="system", note="Draft written by NEO"))
        msg = f"Draft {rep.number} is written. It stays marked as unapproved until a doctor signs it."
    else:
        cur = c.db.scalar(select(ReportVersion).where(ReportVersion.report_id == rep.id, ReportVersion.version == rep.current_version))
        content["clinician_comments"] = cur.content["clinician_comments"]
        if corrected:
            rep.current_version += 1
            c.db.add(ReportVersion(report_id=rep.id, version=rep.current_version, content=content, edited_by="system", note=f"Redrafted after the doctor corrected the {' and '.join(res['corrected'])}"))
            msg = f"Draft {rep.number} is written again as version {rep.current_version}, using the doctor's corrections."
        else:  # nobody has seen this version yet
            cur.content = content
            msg = f"Draft {rep.number} is written again without the claims that had no support."
    c.db.commit()
    if corrected:
        save_result(c.job_id, corrected=[])
    msg += f" Worded by {worded['model']} and checked." if worded["used"] else f" {worded['reason']}"
    return msg, {"report": rep.number, "version": rep.current_version, "wording": worded}, {"report_id": rep.id}


@agent("safety")
def safety_check(c: Ctx, st):
    """Reads the written draft, not the agents' notes, and checks every claim in it."""
    h, case = c.history(), c.case()
    s, rows = c.segmentation()
    c.use("verify_claims")
    res = c.db.get(Job, c.job_id, populate_existing=True).result
    rep = c.db.get(Report, st["report_id"])
    ver = c.db.scalar(select(ReportVersion).where(ReportVersion.report_id == rep.id, ReportVersion.version == rep.current_version))
    text = ver.content
    acc = kept(rows)
    urgent = []
    if any(x["max_diameter_mm"] >= 30 for x in acc):
        urgent.append("a tumour area of 30 mm or more")
    if any((x["features"] or {}).get("share_pct", 0) >= 10 for x in acc):
        urgent.append("a tumour area that fills a large part of the head in the picture")
    if s.edema_ml >= 20 and acc:
        urgent.append("a large volume of swelling")
    if merged_findings(res).get("midline"):
        urgent.append("tumour marked on both sides of the midline")
    if (st.get("flags") or {}).get("grown"):
        urgent.append("tumour that is new or larger than on the earlier scan")
    urgent += [t for k, t in (("altered_consciousness", "altered consciousness"), ("raised_pressure", "signs of raised pressure in the head"), ("rapid_worsening", "rapid worsening")) if h.get(k)]
    items = list(c.db.scalars(select(TreatmentItem).where(TreatmentItem.job_id == c.job_id, TreatmentItem.status != "rejected")))
    causes = [dict(d) for d in text["differential"]]
    r = safety.review(get_index(c.db), treatment=[{"text": t.text, "citations": t.citations} for t in items], differential=causes, narrative=[text["impression"], (text.get("assessment") or {}).get("statement", "")], notes=str(h.get("notes") or ""),
                      lesions_reported=text["findings"]["lesions"], lesions_db=acc, flags={**(st.get("flags") or {}), "operated": h.get("prior_surgery") is True, "experimental": (res.get("detection") or {}).get("experimental"), "missing_info": st.get("missing_info"), "urgent": f"Needs prompt clinical review: {', '.join(urgent)}." if urgent else None})
    removed = res.get("removed", 0)
    if r["passed"]:
        if removed:
            r["issues"].append({"severity": "info", "code": "claims_removed", "text": f"{removed} claim(s) without support were taken out of the draft before you saw it."})
        ver.content = {**text, "safety": r["issues"]}
        if urgent and not c.db.scalar(select(Notification).where(Notification.case_id == c.job.case_id, Notification.kind == "urgent", ~Notification.done)):
            c.db.add(Notification(org_id=c.job.org_id, case_id=c.job.case_id, kind="urgent", text=f"{case.pseudonym}: needs prompt clinical review."))
        c.db.commit()
        save_result(c.job_id, safety=r, removed=0)
    else:
        blocked = [items[i].citations for i in r["blocked_treatment"]]
        n = sum(i["severity"] == "block" for i in r["issues"])
        save_result(c.job_id, safety=r, differential=causes, withheld=[*res.get("withheld", []), *blocked], removed=removed + n)
    k = {x: sum(i["severity"] == x for i in r["issues"]) for x in ("block", "warn", "urgent")}
    return (f"{r['checked_claims']} cited statements in the draft checked. " + (f"{k['block']} had no support." if k["block"] else f"All are supported. {k['warn']} flag(s) for the doctor.") + (" Urgent review flagged." if urgent else ""),
            {"checked": r["checked_claims"], **k}, {"flags": {"urgent": bool(urgent), "unsupported": not r["passed"]}})


@agent("monitoring")
def monitoring(c: Ctx, st):
    c.use("read_case")
    c.use("read_segmentation")
    s = seg.latest(c.db, c.study.id)
    s.approved = True
    for f in c.db.scalars(select(Followup).where(Followup.current_study_id == c.study.id, Followup.created_by == "agent:comparison")):
        f.result = {**f.result, "approved_inputs": True}
    c.db.commit()
    due = (c.db.get(Job, c.job_id, populate_existing=True).result or {}).get("next_scan")
    if due:
        c.use("write_reminder")
        c.db.add(Notification(org_id=c.job.org_id, case_id=c.job.case_id, kind="reminder", text=f"{c.case().pseudonym}: the next scan is due.", due_date=due))
        c.db.commit()
    flat = not seg.primary(c.db, c.study.id).is_volume
    msg = "Picture approved. Single pictures have no scale, so they are not added to the timeline." if flat else "The approved outline is on the patient's timeline. The next scan will be compared with it."
    return msg + (f" Reminder set for {due}." if due else ""), {"reminder": due}, {}


@agent("education")
def education(c: Ctx, st):
    from reporting.education import summary

    c.use("read_approved_report")
    rep = c.db.get(Report, st["report_id"])
    if rep.status != "approved":
        raise Stopped("Patient material can only be drafted from an approved report.")
    v = c.db.scalar(select(ReportVersion).where(ReportVersion.report_id == rep.id, ReportVersion.version == rep.current_version))
    c.use("write_education_draft")
    c.db.add(Education(case_id=c.job.case_id, report_id=rep.id, texts=summary(len(v.content["findings"]["lesions"]))))
    c.db.commit()
    return "Drafts prepared in English, Urdu and Roman Urdu. A doctor must release them before the patient can see them.", {"languages": 3}, {}


def png(rgb: np.ndarray) -> bytes:
    from PIL import Image

    f = io.BytesIO()
    Image.fromarray(rgb).save(f, "PNG", optimize=True)
    return f.getvalue()


