"""Shared by training and serving so the two can never drift apart."""
import numpy as np

GRID = (96, 112, 96)  # model grid at 2 mm isotropic
SPACING = 2.0
SERIES = ("T1CE", "FLAIR", "T1", "T2")  # input channels, in this order
EDEMA, CORE, ENHANCING = 1, 2, 3  # output labels; 0 is everything else


def normalise(v: np.ndarray, brain: np.ndarray) -> np.ndarray:
    """Robust z-score inside the brain; background stays 0."""
    vals = v[brain]
    if vals.size < 100:
        return np.zeros_like(v, np.float32)
    med = np.median(vals)
    iqr = np.subtract(*np.percentile(vals, [75, 25])) / 1.349
    return (np.clip((v - med) / max(iqr, 1e-6), -6, 8) * brain).astype(np.float32)
