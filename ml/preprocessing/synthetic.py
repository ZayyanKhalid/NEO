"""Synthetic lesion generator.

SYNTHETIC DATA ONLY. Base anatomy is the ICBM152 2009a *average* T1 template that ships
with nilearn: it is not a patient. Ring-shaped "lesions" and surrounding "edema" are
painted in procedurally. Used only by the software tests. No model
in the product is trained on it.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

import nibabel as nib
import numpy as np
from scipy import ndimage as ndi

EDEMA, LESION = 1, 2


@dataclass
class Lesion:
    center_mm: tuple[float, float, float]  # MNI/RAS mm, before patient motion
    radius_mm: float
    kind: str = "ring"  # ring | solid
    edema_mm: float = 6.0
    rim_gain: float = 1.45
    core_gain: float = 0.5
    seed: int = 0


@dataclass
class Case:
    image: np.ndarray
    labels: np.ndarray
    affine: np.ndarray
    lesions: list[Lesion] = field(default_factory=list)

    def meta(self) -> dict:
        return {"synthetic": True, "lesions": [asdict(x) for x in self.lesions]}


def _template_path(name: str) -> Path:
    import nilearn

    return Path(nilearn.__file__).parent / "datasets" / "data" / f"mni_icbm152_{name}_tal_nlin_sym_09a_converted.nii.gz"


@lru_cache(maxsize=4)
def load_template(spacing: float = 1.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (t1, white-matter probability, affine) at isotropic `spacing` mm."""
    if spacing != int(spacing) or spacing < 1:
        raise ValueError("spacing must be a whole number of millimetres, because the template is block-averaged")
    im = nib.load(_template_path("t1"))
    t1 = np.asarray(im.dataobj, np.float32) / 255.0
    wm = np.asarray(nib.load(_template_path("wm")).dataobj, np.float32) / 255.0
    aff = im.affine.copy()
    if spacing != 1.0:
        s = int(round(spacing))
        t1 = ndi.uniform_filter(t1, s)[::s, ::s, ::s]
        wm = ndi.uniform_filter(wm, s)[::s, ::s, ::s]
        aff = aff @ np.diag([s, s, s, 1.0])
    return t1, wm, aff


def _smooth_noise(rng, shape, cells: int) -> np.ndarray:
    small = rng.standard_normal((cells,) * 3).astype(np.float32)
    z = ndi.zoom(small, [s / cells for s in shape], order=1, mode="nearest", grid_mode=True)
    return z[: shape[0], : shape[1], : shape[2]]


def _world(shape, aff):
    g = np.meshgrid(*[np.arange(s, dtype=np.float32) for s in shape], indexing="ij", sparse=True)
    return [g[i] * aff[i, i] + aff[i, 3] for i in range(3)]


def paint(image, labels, wm, aff, les: Lesion, brain) -> None:
    """Paint one lesion in place, working in a local box in physical millimetres."""
    rng = np.random.default_rng(les.seed)
    sp = aff[0, 0]
    c = (np.array(les.center_mm) - aff[:3, 3]) / np.diag(aff)[:3]
    half = int(np.ceil((les.radius_mm * 1.5 + les.edema_mm * 1.6) / sp)) + 2
    lo = np.maximum(np.floor(c - half).astype(int), 0)
    hi = np.minimum(np.ceil(c + half).astype(int) + 1, image.shape)
    if (hi - lo < 3).any():
        return
    box = tuple(slice(a, b) for a, b in zip(lo, hi, strict=True))
    g = np.meshgrid(*[np.arange(a, b, dtype=np.float32) for a, b in zip(lo, hi, strict=True)], indexing="ij", sparse=True)
    squash = rng.uniform(0.85, 1.15, 3)
    r = np.sqrt(sum(((g[i] - c[i]) * sp / squash[i]) ** 2 for i in range(3)))
    wob = _smooth_noise(rng, r.shape, 5)
    r = r + wob * les.radius_mm * 0.08
    b = brain[box]
    inside = (r <= les.radius_mm) & b
    ed = (r <= les.radius_mm + les.edema_mm * (0.55 + 0.9 * wm[box]) + wob * 1.5) & b & ~inside if les.edema_mm > 0 else np.zeros_like(inside)
    img, lab = image[box], labels[box]
    ref = 0.80
    soft = np.clip((les.radius_mm - r) / max(sp, 1.0) + 0.5, 0, 1) * b
    if les.edema_mm > 0:
        img[ed] = img[ed] * 0.72
    if les.kind == "ring":
        rim_w = max(2.0, les.radius_mm * 0.28)
        w = 1 / (1 + np.exp((les.radius_mm - rim_w - r) / 0.6))  # 1 at rim, 0 in core
        tex = ref * (les.core_gain * (1 - w) + les.rim_gain * w)
    else:
        tex = np.full_like(r, ref * les.rim_gain) * (1 + 0.05 * wob)
    img[:] = img * (1 - soft) + tex * soft
    lab[ed & (lab != LESION)] = EDEMA
    lab[inside] = LESION


def random_lesions(rng, wm, brain, aff, n: int) -> list[Lesion]:
    sp = aff[0, 0]
    out: list[Lesion] = []
    cand = np.argwhere(ndi.binary_erosion(brain, iterations=max(1, int(8 / sp))))
    for _ in range(n * 12):
        if len(out) == n:
            break
        c = cand[rng.integers(len(cand))] * np.diag(aff)[:3] + aff[:3, 3]
        rad = float(rng.uniform(4, 13))
        if any(np.linalg.norm(c - np.array(o.center_mm)) < rad + o.radius_mm + 8 for o in out):
            continue
        out.append(Lesion(tuple(map(float, c)), rad, "ring" if rng.random() < 0.75 else "solid",
                          float(rng.uniform(0, 10)) if rng.random() < 0.85 else 0.0,
                          float(rng.uniform(1.2, 1.7)), float(rng.uniform(0.3, 0.8)), int(rng.integers(1 << 30))))
    return out


def rigid_matrix(rot_deg, trans_mm) -> np.ndarray:
    a, b, c = np.deg2rad(rot_deg)
    rx = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
    ry = np.array([[np.cos(b), 0, np.sin(b)], [0, 1, 0], [-np.sin(b), 0, np.cos(b)]])
    rz = np.array([[np.cos(c), -np.sin(c), 0], [np.sin(c), np.cos(c), 0], [0, 0, 1]])
    m = np.eye(4)
    m[:3, :3] = rz @ ry @ rx
    m[:3, 3] = trans_mm
    return m


def make_case(seed: int, spacing: float = 2.0, lesions: list[Lesion] | None = None, *, anatomy_seed: int | None = None,
              deform_mm: float = 5.0, motion: np.ndarray | None = None, noise: float | None = None) -> Case:
    """Build a synthetic study. `motion` maps scanner-space mm to anatomy-space mm (rigid)."""
    rng = np.random.default_rng(seed)
    arng = np.random.default_rng(seed if anatomy_seed is None else anatomy_seed)
    t1, wm, aff = load_template(spacing)
    shape = t1.shape
    w = _world(shape, aff)
    m = np.eye(4)
    m[:3, :3] = np.diag(arng.uniform(0.92, 1.08, 3))
    if lesions is None and motion is None:  # training-time pose jitter
        m = m @ rigid_matrix(arng.uniform(-10, 10, 3), arng.uniform(-4, 4, 3))

    def resample(vol, mat, disp=None):
        xyz = [mat[i, 0] * w[0] + mat[i, 1] * w[1] + mat[i, 2] * w[2] + mat[i, 3] for i in range(3)]
        if disp is not None:
            xyz = [x + d for x, d in zip(xyz, disp, strict=True)]
        idx = [(x - aff[i, 3]) / aff[i, i] for i, x in enumerate(xyz)]
        return ndi.map_coordinates(vol, np.broadcast_arrays(*idx), order=1, mode="constant")

    disp = [_smooth_noise(arng, shape, 6) * deform_mm / 2.5 for _ in range(3)]
    img, wmd = resample(t1, m, disp), resample(wm, m, disp)
    brain = img > 0.12
    brain = ndi.binary_fill_holes(brain)
    labels = np.zeros(shape, np.uint8)
    if lesions is None:
        lesions = random_lesions(rng, wmd, brain, aff, int(rng.choice([0, 1, 2, 3, 4, 5], p=[.1, .25, .25, .2, .1, .1])))
    for les in lesions:
        paint(img, labels, wmd, aff, les, brain)
    if motion is not None:
        img = resample(img, motion)
        labels = np.where(resample((labels == LESION).astype(np.float32), motion) > .5, LESION,
                          np.where(resample((labels > 0).astype(np.float32), motion) > .5, EDEMA, 0)).astype(np.uint8)
        brain = resample(brain.astype(np.float32), motion) > .5
    gamma = rng.uniform(0.8, 1.25)
    img = np.clip(img, 0, None) ** gamma * (1 + 0.08 * _smooth_noise(rng, shape, 3))
    sd = float(rng.uniform(0.01, 0.045)) if noise is None else noise
    img = np.abs(img + rng.standard_normal(shape).astype(np.float32) * sd) * brain
    return Case(img.astype(np.float32), labels, aff.copy(), lesions)
