"""Turn the Medical Segmentation Decathlon brain tumour archive into model-grid arrays, using the same code the app uses to serve scans.

The archive is only read as image data and never unpacked to disk.
Usage: python -m ml.preprocessing.tumour <Task01_BrainTumour.tar> <output folder>
"""
import gzip
import hashlib
import json
import sys
import tarfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import nibabel as nib
import numpy as np
import torch
from scipy.sparse.csgraph import connected_components

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from imaging.geometry import brain_mask  # noqa: E402
from inference.engine import Frame, resize  # noqa: E402
from inference.preprocess import CORE, EDEMA, ENHANCING  # noqa: E402

FILE_SERIES = {"FLAIR": "FLAIR", "T1w": "T1", "t1gd": "T1CE", "T2w": "T2"}  # names used in dataset.json
FILE_LABELS = {"edema": EDEMA, "non-enhancing tumor": CORE, "enhancing tumour": ENHANCING}
SPLIT_SEED, N_TEST, N_VAL = 2026, 60, 30  # counted in patients
SAME_PATIENT, SAME_SCAN = .99, .999  # overlap of the brain outline; correlation of the images


def groups(out: Path, ids: list[str]) -> tuple[dict[str, int], dict[str, str]]:
    """The archive gives no patient numbers, holds many scans twice under different names, and has several patients scanned more than once.

    All scans of one patient were cut out with the same brain outline, while no two outlines of different patients come close
    (99% of pairs overlap by less than 0.96), so the outline identifies the patient. Returns the patient of every scan, and for each exact copy the scan it repeats.
    """
    ids = sorted(ids)
    x = [np.load(out / f"{c}.x.npy", mmap_mode="r") for c in ids]
    b = np.stack([(v[2, ::2, ::2, ::2] != 0).ravel() for v in x]).astype(np.float32)
    small = [v[:, ::3, ::3, ::3].astype(np.float32) for v in x]
    small = np.stack([((v - v.mean((1, 2, 3), keepdims=True)) / v.std((1, 2, 3), keepdims=True)).ravel() for v in small])
    size = b.sum(1)
    n, who = connected_components(2 * (b @ b.T) / (size[:, None] + size[None]) > SAME_PATIENT)
    small /= np.linalg.norm(small.astype(np.float64), axis=1, keepdims=True)
    alike = (small @ small.T > SAME_SCAN) | np.eye(len(ids), dtype=bool)
    first = {c: ids[int(np.argmax(alike[i]))] for i, c in enumerate(ids)}
    return {c: int(w) for c, w in zip(ids, who, strict=True)}, {c: f for c, f in first.items() if f != c}


def split(patient: dict[str, int], copies: dict[str, str]) -> dict[str, list[str]]:
    """Fixed split by patient, without exact copies. Validation and test use one scan per patient. The test scans are never used to train or to choose a checkpoint."""
    order = np.random.default_rng(SPLIT_SEED).permutation(max(patient.values()) + 1).tolist()
    scans: dict[int, list[str]] = {}
    for c in sorted(patient):
        if c not in copies:
            scans.setdefault(patient[c], []).append(c)
    test, val, train = order[:N_TEST], order[N_TEST:N_TEST + N_VAL], order[N_TEST + N_VAL:]
    return {"test": sorted(scans[g][0] for g in test), "val": sorted(scans[g][0] for g in val), "train": sorted(c for g in train for c in scans[g]), "test_repeat_scans": sorted(c for g in test for c in scans[g][1:])}


def read(tar: str, where: tuple[int, int]) -> nib.Nifti1Image:
    with open(tar, "rb") as f:
        f.seek(where[0])
        return nib.as_closest_canonical(nib.Nifti1Image.from_bytes(gzip.decompress(f.read(where[1]))))


def load(tar: str, image, label, channels: list[str], codes: dict[int, int]):
    """One scan at its own resolution: series by name, brain, labels in this project's codes, affine."""
    im, lb = read(tar, image), read(tar, label)
    if im.shape[:3] != lb.shape or not np.allclose(im.affine, lb.affine, atol=1e-3):
        raise ValueError("image and label do not line up")
    v = np.asarray(im.dataobj, np.float32)
    raw = np.asarray(lb.dataobj).astype(np.int16)
    if set(np.unique(raw)) - {0, *codes}:
        raise ValueError("unknown label value")
    y = np.zeros(raw.shape, np.uint8)
    for a, b in codes.items():
        y[raw == a] = b
    series = {name: v[..., i] for i, name in enumerate(channels)}
    return series, brain_mask(series["T1CE"], nib.affines.voxel_sizes(im.affine))[0], y, im.affine


def to_grid(fr: Frame, y: np.ndarray) -> np.ndarray:
    """Labels on the model grid: the class with the largest share of each 2 mm voxel."""
    share = np.zeros((4, *fr.grid), np.float32)
    share[0] = 1
    small = [resize((y == k).astype(np.float32), fr.small)[fr.src] for k in (1, 2, 3)]
    for k, s in enumerate(small, 1):
        share[(k, *fr.dst)] = s
    share[(0, *fr.dst)] = 1 - sum(small)
    return share.argmax(0).astype(np.uint8)


def convert(job):
    tar, cid, image, label, channels, codes, out = job
    torch.set_num_threads(1)
    f = Path(out) / f"{cid}.npz"
    try:
        series, brain, y, aff = load(tar, image, label, channels, codes)
        sp = nib.affines.voxel_sizes(aff)
        fr = Frame(series, brain, sp)
        g = to_grid(fr, y)
        np.save(Path(out) / f"{cid}.x.npy", fr.x.astype(np.float16))
        np.save(Path(out) / f"{cid}.y.npy", g)
        vox = float(np.prod(sp)) / 1000
        return cid, {"grid": list(fr.grid), "spacing": [round(float(s), 3) for s in sp], "brain_ml": round(float(brain.sum()) * vox), "outside_brain": round(float((y[~brain] > 0).sum()) * vox, 2),
                     "ml": [round(float((y == k).sum()) * vox, 2) for k in (1, 2, 3)], "grid_ml": [round(float((g == k).sum()) * .008, 2) for k in (1, 2, 3)]}
    except Exception as e:  # reported and counted by the caller, never silently dropped
        return cid, {"error": f"{type(e).__name__}: {e}", "file": f.name}


def index(tar: str):
    """Where each training image and its label sit inside the archive, and what the channels and labels mean."""
    with tarfile.open(tar, "r:") as t:
        files = {m.name: (m.offset_data, m.size) for m in t if m.isfile() and not Path(m.name).name.startswith("._")}
    top = next(n for n in files if n.endswith("/dataset.json"))
    with open(tar, "rb") as f:
        f.seek(files[top][0])
        info = json.loads(f.read(files[top][1]))
    base = top.rsplit("/", 1)[0]
    channels = [FILE_SERIES[info["modality"][str(i)]] for i in range(4)]
    codes = {int(k): FILE_LABELS[v] for k, v in info["labels"].items() if k != "0"}
    cases = {Path(c["image"]).name.split(".")[0]: (files[f"{base}/{c['image'].removeprefix('./')}"], files[f"{base}/{c['label'].removeprefix('./')}"]) for c in info["training"]}
    return info, channels, codes, cases


def main(tar, out):
    Path(out).mkdir(parents=True, exist_ok=True)
    info, channels, codes, cases = index(tar)
    print({k: info[k] for k in ("name", "description", "licence", "release", "numTraining", "numTest") if k in info}, channels, codes, flush=True)
    with ProcessPoolExecutor(7) as ex:
        got = dict(ex.map(convert, [(tar, c, i, lb, channels, codes, out) for c, (i, lb) in cases.items()], chunksize=4))
    bad = {c: g for c, g in got.items() if "error" in g}
    who, copies = groups(Path(out), [c for c in got if c not in bad])
    sp = split(who, copies)
    man = {"source": "Medical Segmentation Decathlon, Task01_BrainTumour", "licence": "CC-BY-SA 4.0", "info": {k: v for k, v in info.items() if k not in ("training", "test")}, "channels_in_file": channels, "split_seed": SPLIT_SEED,
           "split": sp, "patient": who, "copies": copies, "failed": bad, "cases": got}
    (Path(out) / "manifest.json").write_text(json.dumps(man))
    print("converted", len(got) - len(bad), "failed", bad, "patients", len(set(who.values())), "exact copies", len(copies), {k: len(v) for k, v in sp.items()}, "split hash", hashlib.sha256(json.dumps(sp).encode()).hexdigest()[:12])


if __name__ == "__main__":
    main(*sys.argv[1:3])
