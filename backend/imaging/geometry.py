"""Volume packing, brain masking, quality checks and physical measurement."""
import io

import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import ConvexHull, QhullError
from scipy.spatial.distance import pdist
from skimage.filters import threshold_otsu
from skimage.restoration import estimate_sigma

EXPECTED_MR = ["T1", "T1CE", "T2", "FLAIR", "DWI", "ADC", "SWI"]
MISSING_EFFECT = {
    "T1": "no unenhanced baseline, so contrast enhancement cannot be judged against it",
    "T1CE": "contrast enhancement and a dark centre cannot be assessed, and the AI is less accurate",
    "T2": "swelling and fluid are harder to judge",
    "FLAIR": "swelling and non-enhancing tumour are harder to outline",
    "DWI": "diffusion restriction, which helps recognise an abscess, cannot be assessed",
    "ADC": "diffusion changes cannot be quantified",
    "SWI": "bleeding and calcium cannot be assessed",
}
MIN_LESION_MM3 = 60.0


def pack(**arrays) -> bytes:
    f = io.BytesIO()
    np.savez_compressed(f, **arrays)
    return f.getvalue()


def unpack(b: bytes) -> dict[str, np.ndarray]:
    with np.load(io.BytesIO(b), allow_pickle=False) as z:
        return {k: z[k] for k in z.files}


def spacing_of(aff) -> np.ndarray:
    return np.linalg.norm(np.asarray(aff)[:3, :3], axis=0)


def largest(m):
    lab, n = ndi.label(m)
    return m if n < 2 else lab == (np.argmax(np.bincount(lab.ravel())[1:]) + 1)


def head_mask(v: np.ndarray) -> np.ndarray:
    """Everything that is not empty background, whether the background is black or white."""
    v = np.asarray(v, np.float32)
    lo, hi = np.percentile(v, [1, 99.5])
    if hi - lo < 1e-6:
        return np.zeros(v.shape, bool)
    edge = np.concatenate([v[0], v[-1], v[:, 0], v[:, -1]])
    if np.median(edge) > lo + .9 * (hi - lo):  # a white page around the scan
        lab, _ = ndi.label(v > lo + .9 * (hi - lo))
        m = ~np.isin(lab, np.setdiff1d(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])), 0))
    else:
        m = v > lo + .08 * (hi - lo)
    m = ndi.binary_opening(m, iterations=max(1, min(v.shape) // 200))
    lab, n = ndi.label(m)
    if not n:
        return np.zeros(v.shape, bool)
    size = np.bincount(lab.ravel())
    size[0] = 0
    return ndi.binary_fill_holes(np.isin(lab, np.flatnonzero(size >= .1 * size.max())))


BRAIN_ML = (500, 2400)  # outside this, the brain outline cannot be a whole adult brain


def brain_mask(v: np.ndarray, sp, modality="MR") -> tuple[np.ndarray, str]:
    """Return (mask, method). `heuristic` methods are approximate and surfaced as a limitation."""
    if v.ndim == 2:
        return head_mask(v), "picture"
    empty = v == 0
    if empty.mean() > 0.35 and (v < 0).mean() < 0.01:  # resampling a stripped scan leaves a few values just below zero
        m = ndi.binary_fill_holes(largest(~empty))
        if m.sum() * float(np.prod(sp)) / 1000 < BRAIN_ML[1]:  # more than this is a whole head on a black background
            return m, "already_skull_stripped"
    if modality == "CT":
        soft = ndi.gaussian_filter(v, [1.0 / p for p in sp])  # noise would otherwise punch holes in the outline
        skull = ndi.binary_closing(np.pad(v > 250, 3), iterations=2)[3:-3, 3:-3, 3:-3]
        # the skull is open at the neck, so fill it slice by slice from above as well as in 3D
        filled = ndi.binary_fill_holes(skull) | np.stack([ndi.binary_fill_holes(skull[:, :, k]) for k in range(v.shape[2])], 2)
        inner = filled & ~skull & (soft > -10) & (soft < 100)
    else:
        inner = v > threshold_otsu(v[::2, ::2, ::2])
    it = max(1, int(round(4 / float(np.min(sp)))))
    m = largest(ndi.binary_erosion(inner, iterations=it))
    return ndi.binary_fill_holes(ndi.binary_dilation(m, iterations=it)), "heuristic"


def quality(v: np.ndarray, aff, modality: str, sequences: list[str], extra: list[str]) -> dict:
    issues = []
    add = lambda level, code, text: issues.append({"level": level, "code": code, "text": text})  # noqa: E731
    metrics: dict = {}
    if v.ndim == 2:
        add("warn", "2d_only", "This is a single picture. It has no depth and no scale, so no size in millimetres, no volume and no 3D view can be given.")
    else:
        sp = spacing_of(aff)
        ext = np.array(v.shape) * sp
        metrics |= {"dims": list(map(int, v.shape)), "spacing_mm": [round(float(x), 3) for x in sp], "extent_mm": [round(float(x), 1) for x in ext]}
        if v.shape[int(np.argmax(sp))] < 16 or min(v.shape) < 16:
            add("block", "too_few_slices", f"Only {min(v.shape)} slices were found. At least 16 are needed for volumetric analysis.")
        if sp.max() > 6:
            add("block", "thick_slices", f"Slice spacing is {sp.max():.1f} mm. Above 6 mm, volumes and 3D surfaces are unreliable.")
        elif sp.max() > 3:
            add("warn", "coarse_slices", f"Slice spacing is {sp.max():.1f} mm, so small lesions may be missed and volumes are approximate.")
        if ext.min() < 90:
            add("warn", "partial_coverage", f"Coverage is only {ext.min():.0f} mm in one direction. The whole brain may not be included.")
        blank = int((v.reshape(-1, v.shape[2]).std(0) == 0).sum())
        metrics["blank_slices"] = blank
        for e in extra:
            if e.startswith("incomplete_series"):
                add("block", "incomplete_series", e.split(": ", 1)[1].capitalize() + ".")
    if float(v.std()) < 1e-6:
        add("block", "blank", "The image has no contrast. It may be blank or corrupted.")
    else:
        fg = v[v > threshold_otsu(v)] if v.max() > v.min() else v.ravel()
        mid = v if v.ndim == 2 else v[:, :, v.shape[2] // 2]
        snr = float(fg.mean() / max(estimate_sigma(mid), 1e-6))
        metrics["snr_estimate"] = round(min(snr, 999), 1)
        if snr < 6:
            add("block" if snr < 3 else "warn", "noisy", f"The image is noisy (estimated signal-to-noise ratio {snr:.1f}).")
    missing = [s for s in EXPECTED_MR if s not in sequences] if modality == "MR" else []
    if modality == "MR" and "T1CE" not in sequences:
        add("warn", "no_contrast_t1", "No contrast-enhanced T1 series was identified.")
    rating = "insufficient" if any(i["level"] == "block" for i in issues) else "limited" if issues else "adequate"
    return {"rating": rating, "issues": issues, "metrics": metrics, "available": sequences, "missing": [{"sequence": s, "effect": MISSING_EFFECT[s]} for s in missing],
            "thresholds": "engineering defaults, not clinically validated"}


def max_diameter(mask: np.ndarray, aff) -> float:
    """Largest corner-to-corner distance between boundary voxels, in mm."""
    surf = np.argwhere(mask & ~ndi.binary_erosion(mask))
    if len(surf) < 2:
        return float(spacing_of(aff).max())
    pts = surf @ np.asarray(aff)[:3, :3].T
    if len(pts) > 40:
        try:
            pts = pts[ConvexHull(pts).vertices]
        except QhullError:
            pts = pts[:: max(1, len(pts) // 800)]
    return float(pdist(pts).max() + spacing_of(aff).mean())


def describe_location(c_mm, brain, aff) -> str:
    """Purely geometric description relative to the brain mask. No atlas labelling is claimed."""
    idx = np.argwhere(brain[::3, ::3, ::3]) * 3
    pts = idx @ np.asarray(aff)[:3, :3].T + np.asarray(aff)[:3, 3]
    lo, hi = np.percentile(pts, [1, 99], axis=0)
    f = (np.asarray(c_mm) - lo) / np.maximum(hi - lo, 1e-6)
    side = "near midline" if abs(f[0] - 0.5) < 0.06 else "right" if f[0] > 0.5 else "left"
    ap = "anterior third" if f[1] > 0.66 else "posterior third" if f[1] < 0.33 else "middle third"
    si = "superior" if f[2] > 0.66 else "inferior" if f[2] < 0.33 else "mid-height"
    return f"{side}, {ap}, {si}"


def appearance(v, mask, brain, sp) -> dict:
    """Rim and centre brightness. A sheet one voxel thick has no rim to compare, so its values are None, never NaN."""
    d = ndi.distance_transform_edt(np.pad(mask, 1), sampling=sp)[1:-1, 1:-1, 1:-1]
    r = float(d.max())
    mid = lambda m: float(np.median(v[m])) if m.any() else None  # noqa: E731
    over = lambda a, b: round(a / b, 2) if a is not None and b is not None and b > 0 else None  # noqa: E731
    ref, core = mid(brain & ~mask), mid(mask & (d > 0.6 * r))
    shells = [x for a in (0, .2, .4) if (x := mid(mask & (d > a * r) & (d <= (a + 0.2) * r))) is not None]
    peak = max(shells, default=None)
    ring = peak is not None and core is not None and core > 0 and peak / core > 1.3
    rim = mask & (v > (peak + core) / 2) if ring else None
    return {"rim_to_core": over(peak, core), "rim_to_brain": over(peak, ref), "core_to_brain": over(core, ref), "ring_like": ring,
            "rim_thickness_mm": round(float(d[rim].max()), 1) if ring and rim.any() else None}


def measure(lesion_mask: np.ndarray, v: np.ndarray, brain: np.ndarray, aff, prob=None, std=None, second=None) -> tuple[np.ndarray, list[dict]]:
    """Split into lesions (26-connected) and measure each in physical units."""
    aff = np.asarray(aff, float)
    sp = spacing_of(aff)
    vox = float(abs(np.linalg.det(aff[:3, :3])))
    lab, n = ndi.label(lesion_mask, np.ones((3, 3, 3)))
    boxes = ndi.find_objects(lab)
    rows = []
    for i, bx in enumerate(boxes, 1):
        cnt = int((lab[bx] == i).sum())
        if cnt * vox >= MIN_LESION_MM3:
            rows.append((cnt, i, bx))
    rows.sort(reverse=True)
    out, items = np.zeros(lab.shape, np.uint8), []
    for k, (cnt, i, bx) in enumerate(rows[:50], 1):
        bx = tuple(slice(max(s.start - 2, 0), s.stop + 2) for s in bx)
        m = lab[bx] == i
        out[bx][m] = k
        off = np.array([s.start for s in bx])
        c = np.argwhere(m).mean(0) + off
        mm = aff[:3, :3] @ c + aff[:3, 3]
        span = np.array([np.ptp(ix) + 1 for ix in np.nonzero(m)]) * sp
        unc = {}
        if prob is not None:
            unc["mean_score"] = round(float(prob[bx][m].mean()), 3)
            unc["pass_std"] = round(float(std[bx][m].mean()), 3) if std is not None else None
        if second is not None:
            reg = ndi.binary_dilation(m, iterations=2) & second[bx]
            unc["second_model_dice"] = round(float(2 * (reg & m).sum() / max(reg.sum() + m.sum(), 1)), 3)
        items.append({"label": k, "volume_ml": round(cnt * vox / 1000, 3), "max_diameter_mm": round(max_diameter(m, aff), 1), "extent_mm": [round(float(x), 1) for x in span],
                      "centroid_mm": [round(float(x), 1) for x in mm], "centroid_vox": [round(float(x), 1) for x in c], "location": describe_location(mm, brain, aff),
                      "features": appearance(v[bx], m, brain[bx], sp), "uncertainty": unc})
    return out, items
