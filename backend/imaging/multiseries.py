"""Bring the series of one MRI study onto the voxel grid of its main series, using scanner coordinates."""
import numpy as np
from scipy import ndimage as ndi
from skimage.filters import threshold_otsu

MIN_OVERLAP = 0.8  # head outlines that overlap less than this are not trusted to line up; engineering default


def head(v: np.ndarray) -> np.ndarray:
    return v > (threshold_otsu(v[::2, ::2, ::2]) * .5 if v.max() > v.min() else 0)


def onto(v: np.ndarray, aff, shape, ref) -> np.ndarray:
    """Resample `v` to the grid (shape, ref)."""
    m = np.linalg.inv(np.asarray(aff, float)) @ np.asarray(ref, float)
    if tuple(v.shape) == tuple(shape) and np.allclose(m, np.eye(4), atol=1e-3):
        return v
    return ndi.affine_transform(v, m[:3, :3], m[:3, 3], output_shape=tuple(shape), order=1, mode="constant", cval=0.0, prefilter=False)


def align(main: np.ndarray, aff, others: dict[str, tuple[np.ndarray, np.ndarray]]) -> tuple[dict[str, np.ndarray], list[str]]:
    """Returns the series that line up with the main one, and a sentence for each that was left out."""
    got, skipped, h = {}, [], head(main)
    for name, (v, a) in others.items():
        w = onto(v, a, main.shape, aff)
        k = head(w)
        overlap = 2 * float((h & k).sum()) / max(float(h.sum() + k.sum()), 1.0)
        if overlap < MIN_OVERLAP:
            skipped.append(f"The {name} series does not line up with the main scan, so the AI did not use it.")
        else:
            got[name] = w
    return got, skipped
