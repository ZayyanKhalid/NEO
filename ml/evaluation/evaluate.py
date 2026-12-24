"""Measure both networks on the held-out tumour scans, at full resolution and through the same code the app uses, and write the model registry.

python -m ml.evaluation.evaluate <Task01_BrainTumour.tar> [number of scans]
The test scans, one each from 60 patients who are in no other set, were set aside before training (ml/preprocessing/tumour.py) and are read only here.
"""
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
from nibabel.affines import voxel_sizes
from scipy import ndimage as ndi

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from imaging.geometry import MIN_LESION_MM3  # noqa: E402
from inference import findings  # noqa: E402
from inference.engine import PRIMARY, Frame  # noqa: E402
from inference.model import build, sliding  # noqa: E402
from inference.preprocess import SERIES  # noqa: E402
from ml.evaluation.registry import CK, update  # noqa: E402
from ml.preprocessing.tumour import index, load  # noqa: E402
from ml.training.train_tumour import DATA as DATA_DIR  # noqa: E402

SETS = {"all four series": SERIES, "T1CE and FLAIR": ("T1CE", "FLAIR"), "T1CE only": ("T1CE",), "FLAIR only": ("FLAIR",)}
DATA = "Medical Segmentation Decathlon Task01 (gliomas, real patients)"


def prepare(job):
    torch.set_num_threads(1)
    cid, args = job
    series, brain, y, aff = load(*args)
    return cid, Frame(series, brain, voxel_sizes(aff)), brain, y, aff


def hd95(a, b, sp):
    if not a.any() or not b.any():
        return None
    bx = findings.crop(a | b, 2)
    a, b = a[bx], b[bx]
    ea, eb = a & ~ndi.binary_erosion(a), b & ~ndi.binary_erosion(b)
    return float(np.percentile(np.r_[ndi.distance_transform_edt(~eb, sampling=sp)[ea], ndi.distance_transform_edt(~ea, sampling=sp)[eb]], 95))


def dice(p, t):
    s = int(p.sum() + t.sum())
    return 2 * int((p & t).sum()) / s if s else None


def states(core, enh, swell, brain, aff, used):
    return {k: a["state"] for k, a in findings.answers(findings.measure(core, enh, swell, brain, aff)[0], list(used), True).items()}


def score(job):
    """Compares one prediction with the expert outline at the scan's own resolution."""
    torch.set_num_threads(1)
    fr, prob, brain, y, aff, used = job
    sp, vox = voxel_sizes(aff), float(np.prod(voxel_sizes(aff)))
    swell, core_p, enh = (fr.back(a) for a in (prob[1], prob[2] + prob[3], prob[3]))
    core = (core_p > .5) & brain
    enh, swell = core & (enh * 2 > core_p), (swell > .5) & brain & ~core
    t = y >= 2
    lab, n = ndi.label(core, np.ones((3, 3, 3)))
    big = [i for i, c in enumerate(np.bincount(lab.ravel())[1:], 1) if c * vox >= MIN_LESION_MM3]
    lt, nt = ndi.label(t, np.ones((3, 3, 3)))
    real = [i for i, c in enumerate(np.bincount(lt.ravel())[1:], 1) if c * vox >= findings.PART_ML * 1000]
    sel = core_p > .05
    b = np.clip((core_p[sel] * 10).astype(int), 0, 9)
    return {"whole": dice(core | swell, y > 0), "core": dice(core, t), "enhancing": dice(enh, y == 3), "swelling": dice(swell, y == 1), "hd95": hd95(core, t, sp),
            "ml": float(core.sum()) * vox / 1000, "true_ml": float(t.sum()) * vox / 1000, "found": sum(bool(core[lt == i].any()) for i in real), "areas": len(real), "false_areas": sum(not t[lab == i].any() for i in big),
            "ai": states(core, enh, swell, brain, aff, used), "expert": states(t, y == 3, y == 1, brain, aff, used),
            "cal": [[int((b == i).sum()), float(core_p[sel][b == i].sum()), int(t[sel][b == i].sum())] for i in range(10)]}


def agreement(rows, key):
    """How often a firm AI answer matches the same rule applied to the expert outline."""
    both = [(r["ai"][key], r["expert"][key]) for r in rows]
    pos, neg = [a for a, e in both if e == "seen"], [a for a, e in both if e == "not_seen"]
    return {"found": f"{pos.count('seen')} of {len(pos)}", "missed": pos.count("not_seen"), "false_alarms": f"{neg.count('seen')} of {len(neg)}", "unclear": sum(a == "unclear" for a, e in both if e in ("seen", "not_seen"))}


def summary(rows):
    got = lambda k: [r[k] for r in rows if r[k] is not None]  # noqa: E731
    mean = lambda v: round(float(np.mean(v)), 3) if len(v) else None  # noqa: E731
    return {"dice_whole_tumor": mean(got("whole")), "dice_tumor_core": mean(got("core")), "dice_tumor_core_median": round(float(np.median(got("core"))), 3), "dice_tumor_core_p10": round(float(np.percentile(got("core"), 10)), 3),
            "dice_enhancing": mean(got("enhancing")), "dice_swelling": mean(got("swelling"))}


def main(tar, n=60):
    dev = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
    _, channels, codes, cases = index(tar)
    ids = json.loads((DATA_DIR / "manifest.json").read_text())["split"]["test"][:n]
    nets = {}
    for name in ("unet3d", "attn_res_unet3d"):
        net = build(name)
        net.load_state_dict(torch.load(CK / f"{name}.pt", weights_only=True))
        nets[name] = net.to(dev).eval()
    jobs = {name: {} for name in nets}
    with ProcessPoolExecutor(6) as ex:
        for _cid, fr, brain, y, aff in ex.map(prepare, [(c, (tar, *cases[c], channels, codes)) for c in ids]):
            for name, net in nets.items():
                for label, used in SETS.items() if name == PRIMARY else [("all four series", SERIES)]:
                    x = fr.x.copy()
                    x[[i for i, s in enumerate(SERIES) if s not in used]] = 0
                    with torch.inference_mode():
                        prob = sliding(net, torch.from_numpy(x)).numpy()
                    jobs[name].setdefault(label, []).append(ex.submit(score, (fr, prob, brain, y, aff, used)))
        res = {name: {label: [f.result() for f in fs] for label, fs in d.items()} for name, d in jobs.items()}
    reg = {}
    for name, d in res.items():
        rows = d["all four series"]
        c = np.sum([r["cal"] for r in rows], 0)
        met = {"test_cases": len(rows), "test_data": f"{DATA}, {len(rows)} patients kept out of training", **summary(rows), "core_hd95_mm_median": round(float(np.median([r["hd95"] for r in rows if r["hd95"] is not None])), 1),
               "tumor_areas_found": f"{sum(r['found'] for r in rows)} of {sum(r['areas'] for r in rows)}", "scans_with_tumor_missed": sum(r["areas"] > 0 and r["found"] == 0 for r in rows),
               "false_areas_per_scan": round(float(np.mean([r["false_areas"] for r in rows])), 2), "core_volume_error_ml_median": round(float(np.median([abs(r["ml"] - r["true_ml"]) for r in rows])), 2),
               "voxel_calibration_error": round(float(sum(abs(p - t) for _, p, t in c) / max(sum(k for k, _, _ in c), 1)), 3)}
        if name == PRIMARY:
            met |= {"findings_vs_expert_outline": {k: agreement(rows, k) for k in findings.KEYS}, "by_series_available": {label: summary(r) for label, r in d.items()}}
        sha = hashlib.sha256((CK / f"{name}.pt").read_bytes()).hexdigest()
        reg[name] = {"version": f"0.2.0+{sha[:8]}", "sha256": sha, "training_data": DATA, "metrics": met}
        print(name, json.dumps(met, indent=1), flush=True)
    (ROOT / "ml" / "evaluation" / "results.json").write_text(json.dumps({"scans": ids, "metrics": {k: v["metrics"] for k, v in reg.items()}, "rows": res}))
    if n >= 60:
        update(**reg)


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 60)
