"""Five tumour findings the AI answers from its own outline. Each is a measurement with a fixed rule, not a second guess.

Every answer is one of seen, not_seen, unclear or not_assessable, carries its measurement, and stays a suggestion until a
clinician confirms or changes it. The same rules applied to expert outlines give the accuracy figures in MODEL_CARD.md.
"""
import numpy as np
from scipy import ndimage as ndi

ENHANCING, INNER = 1, 2  # overlay values
KEYS = ("enhancement", "dark_centre", "swelling", "midline", "multifocal")
# (not seen up to, seen from) in mL. Values between the two are answered "unclear". Engineering defaults, not clinical limits.
LIMITS = {"enhancement": (.1, .5), "dark_centre": (.1, .5), "swelling": (.5, 2.0), "midline": (.1, 1.0)}
PART_ML = .5  # a separate tumour area smaller than this is not counted
MIDLINE_MM = 2.0  # tissue this close to the middle counts for neither side


def answer(state: str, reason: str, measure: str | None = None, **kw) -> dict:
    return {"state": state, "reason": reason, "measure": measure, **kw}


def band(value: float, key: str) -> str:
    lo, hi = LIMITS[key]
    return "seen" if value >= hi else "not_seen" if value <= lo else "unclear"


def crop(m: np.ndarray, pad: int = 4):
    idx = np.argwhere(m)
    return tuple(slice(max(int(a) - pad, 0), int(b) + pad + 1) for a, b in zip(idx.min(0), idx.max(0), strict=True))


def measure(core: np.ndarray, enhancing: np.ndarray, swelling: np.ndarray, brain: np.ndarray, aff) -> tuple[dict, np.ndarray]:
    """`core` is the whole tumour without swelling, `enhancing` its bright part. Returns the numbers and the part inside the rim."""
    aff = np.asarray(aff, float)
    ml = float(abs(np.linalg.det(aff[:3, :3]))) / 1000
    inside = np.zeros(core.shape, bool)
    n = {"tumour_ml": round(float(core.sum()) * ml, 2), "enhancing_ml": round(float(enhancing.sum()) * ml, 2), "swelling_ml": round(float(swelling.sum()) * ml, 2), "dark_centre_ml": 0.0, "across_midline_ml": 0.0, "parts": 0}
    if not core.any():
        return n, inside
    bx = crop(core)
    e, c = enhancing[bx], core[bx]
    if e.any():  # what the bright rim encloses, slice by slice and in 3D, so a small gap does not empty it
        w = ndi.binary_closing(np.pad(e, 3), iterations=2)
        full = ndi.binary_fill_holes(w)
        for ax in range(3):
            full |= np.stack([ndi.binary_fill_holes(s) for s in np.moveaxis(w, ax, 0)], ax)
        inside[bx] = full[3:-3, 3:-3, 3:-3] & c & ~e
        n["dark_centre_ml"] = round(float(inside.sum()) * ml, 2)
    lo, hi = np.percentile(np.argwhere(brain[::2, ::2, ::2]) * 2 @ aff[0, :3], [.5, 99.5])  # millimetres along the patient's left-right axis
    side = np.argwhere(core) @ aff[0, :3] - (lo + hi) / 2
    n["across_midline_ml"] = round(min(int((side > MIDLINE_MM).sum()), int((side < -MIDLINE_MM).sum())) * ml, 2)
    lab, k = ndi.label(c, np.ones((3, 3, 3)))
    n["parts"] = int(sum(s * ml >= PART_ML for s in np.bincount(lab.ravel())[1:])) if k else 0
    return n, inside


def answers(n: dict, series: list[str], model_ran: bool, ood: bool = False) -> dict:
    """`series` lists the MRI series the AI used. With `model_ran` False only what can be read from a hand-drawn outline is answered."""
    if n["tumour_ml"] == 0:
        why = "No tumour is marked, so there is nothing to measure. This does not exclude disease."
        return {k: answer("not_seen" if model_ran and not ood and k in ("enhancement", "swelling") else "not_assessable", why) for k in KEYS}
    out, t1ce = {}, "T1CE" in series and model_ran
    st = band(n["enhancing_ml"], "enhancement")
    out["enhancement"] = answer(st, {"seen": "Part of the tumour is bright after contrast.", "not_seen": "No part of the tumour is clearly bright after contrast. This does not show that it is low grade.",
                                     "unclear": "Only a very small part is bright after contrast."}[st], f"{n['enhancing_ml']:.1f} mL of {n['tumour_ml']:.1f} mL") if t1ce else answer("not_assessable", "This needs a T1 scan after contrast that the AI has analysed.")
    st = band(n["dark_centre_ml"], "dark_centre")
    out["dark_centre"] = answer(st, {"seen": "The bright rim surrounds tissue that does not enhance, which can be dead tissue (necrosis). An infection can look the same.", "not_seen": "No dark centre was found inside a bright rim.",
                                     "unclear": "Only a very small dark centre was found."}[st], f"{n['dark_centre_ml']:.1f} mL") if t1ce else answer("not_assessable", "This needs a T1 scan after contrast that the AI has analysed.")
    st = band(n["swelling_ml"], "swelling")
    out["swelling"] = answer(st, {"seen": "Swelling around the tumour. It can also contain tumour cells, which this scan cannot separate.", "not_seen": "Little or no swelling was marked.", "unclear": "Only a little swelling was marked."}[st],
                             f"{n['swelling_ml']:.1f} mL") if model_ran and {"FLAIR", "T2"} & set(series) else answer("not_assessable", "This needs a FLAIR or T2 scan that the AI has analysed.")
    st = band(n["across_midline_ml"], "midline")
    out["midline"] = answer(st, {"seen": "Tumour is marked on both sides of the middle of the brain.", "not_seen": "The marked tumour stays on one side.", "unclear": "The marked tumour just reaches the middle."}[st], f"{n['across_midline_ml']:.1f} mL on the smaller side")
    p = n["parts"]
    out["multifocal"] = answer("seen" if p > 1 else "not_seen" if p == 1 else "unclear", "More than one separate area is marked. Metastases are one possible reason." if p > 1 else "One connected area is marked." if p == 1 else "The marked areas are very small.", f"{p} area{'' if p == 1 else 's'} of {PART_ML} mL or more")
    if ood:
        for a in out.values():
            if a["state"] != "not_assessable":
                a["state"], a["reason"] = "unclear", "This scan is unlike the training scans, so the AI does not commit to an answer."
    return out


def spot(m: np.ndarray) -> list[int] | None:
    """A marked voxel in the slice where the finding is largest, so the viewer can jump to it."""
    if not m.any():
        return None
    z = int(m.sum((0, 1)).argmax())
    p = np.argwhere(m[:, :, z])
    x, y = p[np.abs(p - p.mean(0)).sum(1).argmin()]
    return [int(x), int(y), z]


def analyse(core, enhancing, swelling, brain, aff, series: list[str], model_ran: bool, ood: bool = False) -> tuple[dict, np.ndarray]:
    """Answers with their positions, plus the overlay (1 enhancing, 2 dark centre)."""
    n, inside = measure(core, enhancing, swelling, brain, aff)
    out = answers(n, series, model_ran, ood)
    shown = np.zeros(core.shape, np.uint8)
    shown[enhancing], shown[inside] = ENHANCING, INNER
    for k, m, v in (("enhancement", enhancing, ENHANCING), ("dark_centre", inside, INNER), ("swelling", swelling, None), ("midline", core, None), ("multifocal", core, None)):
        if out[k]["state"] != "not_assessable":
            out[k]["at"] = spot(m)
            if v:
                out[k]["overlay"] = v
    return {"answers": out, "numbers": n}, shown


def review(result: dict | None, mine: dict) -> dict:
    """The AI's answer next to the clinician's, for the report and the audit log."""
    said = ((result or {}).get("signs") or {}).get("answers") or {}
    out = {}
    for k in KEYS:
        a, v = said.get(k) or {}, mine.get(k)
        out[k] = {"ai": a.get("state"), "measure": a.get("measure"), "clinician": v, "changed": a.get("state") in ("seen", "not_seen") and v != (a["state"] == "seen")}
    return out
