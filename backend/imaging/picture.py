"""Measures marked areas on a flat picture. A picture has no scale, so an area is given as a share of the head that is visible in it."""
import numpy as np
from scipy import ndimage as ndi

MIN_SHARE = .2  # percent of the head


def measure_picture(mask, head, prob=None, std=None) -> tuple[np.ndarray, list[dict]]:
    lab, n = ndi.label(mask, np.ones((3, 3)))
    total = max(int(head.sum()), 1)
    size = np.bincount(lab.ravel())[1:]
    rows = sorted(((int(c), i) for i, c in enumerate(size, 1) if c / total * 100 >= MIN_SHARE), reverse=True)[:50]
    out, items = np.zeros(mask.shape, np.uint8), []
    r, c = np.nonzero(head) if head.any() else (np.array([0, mask.shape[0]]), np.array([0, mask.shape[1]]))
    for k, (cnt, i) in enumerate(rows, 1):
        m = lab == i
        out[m] = k
        y, x = np.argwhere(m).mean(0)
        fy, fx = (y - r.min()) / max(np.ptp(r), 1), (x - c.min()) / max(np.ptp(c), 1)
        up = "upper" if fy < .4 else "lower" if fy > .6 else "middle"
        side = "left" if fx < .4 else "right" if fx > .6 else "center"
        unc = {"mean_score": round(float(prob[m].mean()), 3), "pass_std": round(float(std[m].mean()), 3) if std is not None else None} if prob is not None else {}
        items.append({"label": k, "volume_ml": 0.0, "max_diameter_mm": 0.0, "extent_mm": [], "centroid_mm": [], "centroid_vox": [round(float(y), 1), round(float(x), 1), 0],
                      "location": "center of the picture" if (up, side) == ("middle", "center") else f"{up} {side} of the picture", "features": {"picture": True, "share_pct": round(cnt / total * 100, 1)}, "uncertainty": unc})
    return out, items
