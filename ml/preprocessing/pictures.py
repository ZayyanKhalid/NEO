"""Prepares single pictures with tumour outlines for the picture network.

python -m ml.preprocessing.pictures <folder with cheng/ and brisc/> <Task01_BrainTumour.tar> <output folder>
Needs h5py. The archives are read in place and never unpacked. Three sources:
  cheng   T1 after contrast, 233 numbered patients with glioma, meningioma or pituitary tumour (doi.org/10.6084/m9.figshare.1512427)
  brisc   only what is not already in cheng: brains without a tumour and some extra tumours (doi.org/10.6084/m9.figshare.30533120)
  slices  single slices cut from the 3D scans, in all four series, keeping the 3D split by patient
"""
import io
import json
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from scipy.sparse.csgraph import connected_components

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from inference.picture import Frame2D  # noqa: E402
from inference.preprocess import SERIES  # noqa: E402
from ml.preprocessing.tumour import index, load  # noqa: E402

KIND = {1: "meningioma", 2: "glioma", 3: "pituitary"}
SEED, TEST, VAL = 2027, .2, .1


def prepared(im, mask):
    f = Frame2D(im)
    return f.x.astype(np.float16), f.fit(mask.astype(np.float32)) > .5


def cheng(job):
    import h5py

    path, names = job
    out = []
    with zipfile.ZipFile(path) as z:
        for n in names:
            with h5py.File(io.BytesIO(z.read(n)), "r") as h:
                c = h["cjdata"]
                im, m = np.array(c["image"], np.float32).T, np.array(c["tumorMask"]).T > 0
                pid, kind = "".join(chr(int(x)) for x in np.array(c["PID"]).ravel()), KIND[int(np.array(c["label"]).ravel()[0])]
            out.append(({"id": f"cheng-{Path(n).stem}", "source": "cheng", "patient": f"cheng-{pid}", "kind": kind}, *prepared(im, m)))
    return out


def brisc(job):
    path, names = job
    out = []
    with zipfile.ZipFile(path) as z:
        for n, mk in names:
            im = np.asarray(Image.open(io.BytesIO(z.read(n))).convert("L"), np.float32)
            m = np.asarray(Image.open(io.BytesIO(z.read(mk))).convert("L").resize(im.shape[::-1], Image.NEAREST)) > 127 if mk else np.zeros(im.shape, bool)
            out.append(({"id": f"brisc-{Path(n).stem}", "source": "brisc", "patient": None, "kind": Path(n).parent.name}, *prepared(im, m)))
    return out


def slices(job):
    """Six slices of one scan, each in one random series, turned the way a viewer shows them."""
    cid, patient, split, args = job
    s, _, y, _ = load(*args)
    rng, out = np.random.default_rng([SEED, int(cid.split("_")[1])]), []
    for k in range(6):
        ax = 2 if k < 4 else k - 4
        seq = SERIES[rng.integers(4)]
        lab = y >= (1 if seq in ("FLAIR", "T2") else 2)  # what can be seen: swelling is bright on FLAIR and T2
        n = lab.sum(tuple(a for a in range(3) if a != ax))
        head = (s[seq] > 0).sum(tuple(a for a in range(3) if a != ax))
        pool = np.flatnonzero((n == 0) & (head > 3000)) if k == 3 else np.flatnonzero((n > 60) & (head > 3000))
        if not len(pool):
            continue
        i = int(rng.choice(pool))
        im, m = (np.rot90(np.take(a, i, ax)[::-1] if ax else np.take(a, i, ax)) for a in (s[seq], lab))
        out.append(({"id": f"{cid}-{'xyz'[ax]}{i}-{seq}", "source": "slices", "patient": f"msd-{patient}", "kind": "glioma" if m.any() else "no_tumor", "series": seq, "split": split}, *prepared(im, m)))
    return out


def unit(a):
    a = a.reshape(len(a), 64, 4, 64, 4).mean((2, 4)).astype(np.float32).reshape(len(a), -1)
    a = a - a.mean(1, keepdims=True)
    return a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-6)


def main(pics, tar, out):
    pics, out = Path(pics), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    cut = lambda v, k: [v[i:i + k] for i in range(0, len(v), k)]  # noqa: E731
    jobs = [(p, part) for p in sorted((pics / "cheng").glob("*.zip")) for part in cut([n for n in zipfile.ZipFile(p).namelist() if n.endswith(".mat")], 64)]
    bz = pics / "brisc" / "brisc2025.zip"
    names = zipfile.ZipFile(bz).namelist()
    masks = {Path(n).stem: n for n in names if "/masks/" in n}
    pairs = [(n, masks.get(Path(n).stem)) for n in names if "/classification_task/" in f"/{n}" and n.endswith(".jpg")]
    man = json.loads((ROOT.parent / "tumour-data" / "grid" / "manifest.json").read_text())
    _, ch, codes, cases = index(tar)
    scans = [(c, man["patient"][c], sp, (tar, *cases[c], ch, codes)) for sp in ("train", "val", "test") for c in man["split"][sp]]
    with ProcessPoolExecutor(6, initializer=torch.set_num_threads, initargs=(1,)) as ex:
        a = [x for r in ex.map(cheng, jobs) for x in r]
        b = [x for r in ex.map(brisc, [(bz, p) for p in cut(pairs, 100)]) for x in r]
        s = [x for r in ex.map(slices, scans) for x in r]
    # BRISC repeats most of the cheng pictures, some mirrored. Those are dropped, because their patients may be in the test.
    base, new = np.stack([x[1] for x in a]), np.stack([x[1] for x in b])
    u = unit(new)
    best = np.max([(u @ unit(np.rot90(base, k, (1, 2))[:, :, ::f]).T).max(1) for k in range(4) for f in (1, -1)], 0)
    b = [x for x, m in zip(b, best, strict=True) if m < .9]
    u = unit(np.stack([x[1] for x in b]))
    _, group = connected_components(np.maximum(u @ u.T, u @ unit(np.stack([x[1][:, ::-1] for x in b])).T) > .85)
    for (meta, _, _), g in zip(b, group, strict=True):
        meta["patient"] = f"brisc-{g}"  # look-alike pictures stay together. The real patients are not known
    rng, split = np.random.default_rng(SEED), {}
    kinds = {}
    for meta, _, _ in a + [x for x in b if x[0]["kind"] == "no_tumor"]:
        kinds.setdefault((meta["source"], meta["kind"]), set()).add(meta["patient"])
    for k in sorted(kinds):
        ids = sorted(kinds[k] - set(split))
        rng.shuffle(ids)
        t, v = round(TEST * len(ids)), round(VAL * len(ids))
        split |= dict.fromkeys(ids[:t], "test") | dict.fromkeys(ids[t:t + v], "val") | dict.fromkeys(ids[t + v:], "train")
    rows = a + b + s
    for meta, _, m in rows:
        extra = meta["source"] == "brisc" and meta["kind"] != "no_tumor"  # these have no patient number, so they only train
        if "split" not in meta:
            meta["split"] = "train" if extra else split[meta["patient"]]
        meta["share"] = round(float(m.mean()), 4)
    np.save(out / "x.npy", np.stack([r[1] for r in rows]))
    np.save(out / "y.npy", np.stack([r[2] for r in rows]))
    (out / "manifest.json").write_text(json.dumps([r[0] for r in rows]))
    for sp in ("train", "val", "test"):
        t = [r[0] for r in rows if r[0]["split"] == sp]
        print(sp, len(t), "pictures", {f"{q}/{k}": (len([1 for m in t if (m["source"], m["kind"]) == (q, k)]), len({m["patient"] for m in t if (m["source"], m["kind"]) == (q, k)})) for q, k in sorted({(m["source"], m["kind"]) for m in t})})
    print("BRISC pictures dropped as copies:", int((best >= .9).sum()))


if __name__ == "__main__":
    main(*sys.argv[1:4])
