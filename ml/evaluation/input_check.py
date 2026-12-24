"""Sets and tests the "unlike the training data" check for T1CE and FLAIR.

python -m ml.evaluation.input_check [folder with the prepared scans]

The reference values come from the training scans, the threshold from the validation scans, and the false-alarm rate from
the test scans. Writes `input_stats` in ml/checkpoints/registry.json.
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from inference.engine import input_distance, input_features  # noqa: E402
from inference.preprocess import SERIES, normalise  # noqa: E402
from ml.training.train_tumour import DATA  # noqa: E402

CHECKED = ("T1CE", "FLAIR")


def scan(f, i):
    return np.load(f, mmap_mode="r")[i].astype(np.float32)


def features(job):
    return input_features(scan(*job))


def odd(job):
    """The same scan damaged in ways the check should notice."""
    x = scan(*job)
    b, r = x != 0, np.random.default_rng(3)
    v = (x - x.min() + .1) * b
    half = v.copy()
    half[v.shape[0] // 2:] = 0
    bad = {"random noise": r.uniform(.1, 1, v.shape) * b, "blurred noise": (ndi.gaussian_filter(r.standard_normal(v.shape), 2) * 5 + 3).clip(.1) * b, "inverted contrast": (v.max() * 1.05 - v) * b,
           "upside down": v[:, :, ::-1], "front to back": v[:, ::-1], "half missing": half, "constant": b * 5.0, "heavy noise": np.abs(v + r.standard_normal(v.shape) * .3 * v.max()) * b, "heavy blur": ndi.gaussian_filter(v, 3) * b}
    return {k: input_features(normalise(a.astype(np.float32), a > 0)) for k, a in bad.items()}


def main(data=DATA):
    data = Path(data)
    ids, out = json.loads((data / "manifest.json").read_text())["split"], {}
    with ProcessPoolExecutor(6) as ex:
        for name in CHECKED:
            i = SERIES.index(name)
            jobs = lambda k, i=i: [(data / f"{c}.x.npy", i) for c in ids[k]]  # noqa: E731
            ref, val, test = (np.stack(list(ex.map(features, jobs(k), chunksize=8))) for k in ("train", "val", "test"))
            bad = list(ex.map(odd, jobs("val")[:20]))
            mu, sd = ref.mean(0), ref.std(0) + 1e-6
            z = (ref - mu) / sd
            s = {"mean": mu.tolist(), "scale": sd.tolist(), "precision": np.linalg.inv(np.cov(z.T) + np.eye(z.shape[1]) * .05).tolist()}
            dist = lambda fs, s=s: np.array([input_distance(f, s) for f in fs])  # noqa: E731
            s["threshold"] = round(float(max(np.percentile(dist(ref), 99.5), dist(val).max())), 2)
            s["held_out_flagged"] = f"{int((dist(test) > s['threshold']).sum())} of {len(test)}"
            s["damaged_flagged"] = {k: f"{int((dist([b[k] for b in bad]) > s['threshold']).sum())} of {len(bad)}" for k in bad[0]}
            out[name] = s
            print(name, json.dumps({k: s[k] for k in ("threshold", "held_out_flagged", "damaged_flagged")}, indent=1), flush=True)
    from ml.evaluation.registry import update
    update(input_stats=out)


if __name__ == "__main__":
    main(*sys.argv[1:2])
