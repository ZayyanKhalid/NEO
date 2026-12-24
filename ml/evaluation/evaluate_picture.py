"""Measure the picture network on patients kept out of training, set its "unlike the training pictures" check, and register it.

python -m ml.evaluation.evaluate_picture
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import torch
from scipy import ndimage as ndi

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from imaging.picture import MIN_SHARE  # noqa: E402
from inference.picture import Frame2D, UNet2D  # noqa: E402
from ml.evaluation.registry import CK, update  # noqa: E402
from ml.training.train_picture import DATA, by_patient, dice, group, predict  # noqa: E402

NAME = "picture_unet2d"
SOURCE = "Public pictures: Cheng 2017 (glioma, meningioma, pituitary tumour), BRISC 2025 (brains without a tumour), and slices of Medical Segmentation Decathlon Task01"


def clean(p, x):
    """Drops specks, with the same limit the app uses."""
    out = np.zeros_like(p)
    for i in np.flatnonzero(p.any((1, 2))):
        lab, _ = ndi.label(p[i], np.ones((3, 3)))
        size = np.bincount(lab.ravel())
        size[0] = 0
        out[i] = np.isin(lab, np.flatnonzero(size / max((x[i] > -1.99).sum(), 1) * 100 >= MIN_SHARE))
    return out


def score(p, t, who):
    d, hit = dice(p, t), (p & t).any((1, 2))
    extra = []
    for a, b in zip(p, t, strict=True):
        lab, n = ndi.label(a, np.ones((3, 3)))
        extra.append(n - len(np.setdiff1d(np.unique(lab[b]), 0)))
    return {"patients": len(np.unique(who)), "pictures": len(p), "dice_mean_by_patient": round(by_patient(d, who), 3), "dice_median": round(float(np.median(d)), 3), "tumor_touched": f"{int(hit.sum())} of {len(p)}",
            "nothing_marked": int((~p.any((1, 2))).sum()), "false_areas_per_picture": round(float(np.mean(extra)), 2)}


def features(net, x, batch=32):
    dev = next(net.parameters()).device
    with torch.inference_mode():
        return np.concatenate([net.summary(torch.from_numpy(np.asarray(x[i:i + batch], np.float32))[:, None].to(dev)).float().cpu().numpy() for i in range(0, len(x), batch)])


def distances(z, s):
    part = z @ s["axes"].T
    return np.sqrt((part**2 / s["var"]).mean(1)), ((z - part @ s["axes"]) ** 2).mean(1) / s["rest"]


def strangers():
    """Pictures that are not brain scans, from the examples that come with scikit-image."""
    from skimage import color, data

    out = {}
    for n in ("astronaut", "camera", "coffee", "coins", "brick", "grass", "gravel", "chelsea", "clock", "page", "text", "moon", "rocket", "horse", "hubble_deep_field", "immunohistochemistry", "retina", "checkerboard"):
        try:
            a = np.asarray(getattr(data, n)(), np.float32)
            out[n] = Frame2D(color.rgb2gray(a[..., :3] / 255) * 255 if a.ndim == 3 else a).x
        except Exception as e:  # some examples need a download
            print("not used:", n, type(e).__name__)
    return out


def main():
    dev = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
    net = UNet2D()
    net.load_state_dict(torch.load(CK / f"{NAME}.pt", weights_only=True))
    net = net.to(dev).eval()
    rows = json.loads((DATA / "manifest.json").read_text())
    X, Y = np.load(DATA / "x.npy", mmap_mode="r"), np.load(DATA / "y.npy", mmap_mode="r")
    pick = lambda f: np.array([i for i, m in enumerate(rows) if f(m)])  # noqa: E731
    who = np.array([m["patient"] for m in rows])

    test = pick(lambda m: m["split"] == "test")
    x, y = X[test], Y[test]
    p, src = clean(predict(net, x) > .5, x), np.array([group(rows[i]) for i in test])
    kind, series = np.array([rows[i]["kind"] for i in test]), np.array([rows[i].get("series", "") for i in test])
    full, met = y.any((1, 2)), {}
    for label, k in [("pictures_with_skull", (src == "cheng")), *((f"pictures_with_skull_{n}", (src == "cheng") & (kind == n)) for n in ("glioma", "meningioma", "pituitary")),
                     *((f"skull_removed_{n}", (src == "slices") & full & (series == n)) for n in ("T1CE", "FLAIR", "T2", "T1"))]:
        met[label] = score(p[k], y[k], who[test][k])
    for label, k in (("no_tumor_with_skull", src == "brisc_no_tumor"), ("no_tumor_skull_removed", (src == "slices") & ~full)):
        met[label] = {"pictures": int(k.sum()), "wrongly_marked": f"{int(p[k].any((1, 2)).sum())} of {int(k.sum())}"}

    a, b = features(net, X[pick(lambda m: m["split"] == "train")]), features(net, X[pick(lambda m: m["split"] == "val")])
    mu, sd = a.mean(0), a.std(0) + 1e-6
    a, b = (a - mu) / sd, (b - mu) / sd
    _, sv, vt = np.linalg.svd(a, full_matrices=False)
    s = {"axes": vt[:32], "var": sv[:32] ** 2 / len(a)}
    s["rest"] = float(((a - a @ s["axes"].T @ s["axes"]) ** 2).mean())
    d, r = distances(b, s)
    s |= {"limit": float(np.percentile(d, 99.5)), "rest_limit": float(np.percentile(r, 99.5))}
    far = lambda x: np.maximum(*(q / s[k] for q, k in zip(distances((features(net, x) - mu) / sd, s), ("limit", "rest_limit"), strict=True))) > 1  # noqa: E731
    odd = strangers()
    f = far(np.stack(list(odd.values())))
    met["warning_on_test_pictures"] = f"{int(far(x).sum())} of {len(x)}"
    met["warning_on_pictures_that_are_not_brains"] = f"{int(f.sum())} of {len(odd)}"
    met["not_noticed"] = [n for n, v in zip(odd, f, strict=True) if not v]
    print(json.dumps(met, indent=1))
    lst = lambda v: [float(f"{q:.5g}") for q in np.ravel(v)]  # noqa: E731
    stats = {"mean": lst(mu), "scale": lst(sd), "axes": [lst(v) for v in s["axes"]], "var": lst(s["var"]), "rest": s["rest"], "limit": s["limit"], "rest_limit": s["rest_limit"]}
    sha = hashlib.sha256((CK / f"{NAME}.pt").read_bytes()).hexdigest()
    update(**{NAME: {"version": f"0.1.0+{sha[:8]}", "sha256": sha, "training_data": SOURCE, "metrics": met, "input_stats": stats}})
    (ROOT / "ml" / "evaluation" / "results_picture.json").write_text(json.dumps(met, indent=1))


if __name__ == "__main__":
    main()
