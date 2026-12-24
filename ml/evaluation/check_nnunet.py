"""Convert the published nnU-Net for NEO, and check NEO's copy against the official code on LUMIERE scans.

env/bin/python ml/evaluation/check_nnunet.py ../tumour-data/lumiere ../tumour-data/nnunet [first last]      (env needs nnunetv2)
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from imaging.geometry import brain_mask  # noqa: E402
from inference import engine, nnunet  # noqa: E402
from ml.evaluation.compare_lumiere import dice, run_nnunet, scan  # noqa: E402
from ml.evaluation.compare_lumiere import nnunet as official  # noqa: E402
from ml.evaluation.registry import CK, update  # noqa: E402

NAME = "nnunet_brats21"


def convert(p):
    small = nnunet.shrink(p.list_of_parameters[0])
    nnunet.NNUNet().load_state_dict(small)
    torch.save(small, CK / f"{NAME}.pt")
    sha = hashlib.sha256((CK / f"{NAME}.pt").read_bytes()).hexdigest()
    update(**{NAME: {"version": f"zenodo-11582627-fold0+{sha[:8]}", "sha256": sha, "licence": "CC BY 4.0, BAMF Health, https://zenodo.org/records/11582627",
                     "training_data": "BraTS 2021 training set, 1,251 glioma patients. Trained by BAMF Health, not by us. It may include patients of the Medical Segmentation Decathlon, so also our test patients",
                     "metrics": {}}})


def main(data, model, first=0, last=4):
    p = official(Path(model))
    if not (CK / f"{NAME}.pt").exists():
        convert(p)
    engine.load.cache_clear()
    net, rows = engine.load(NAME), []
    picked = json.loads((Path(data) / "picked.json").read_text())["before_surgery"][first:last]
    for who, when in picked:
        s, lab, aff = scan(Path(data) / "scans" / who / when)
        sp = np.linalg.norm(aff[:3, :3], axis=0)
        b, _ = brain_mask(s["T1CE"], sp)
        with torch.inference_mode():
            q = nnunet.predict(net, s, b, sp)
        off = run_nnunet(p, s, aff)
        mine = {"whole": q.sum(0) > .5, "enhancing": (q[1] + q[2] > .5) & (q[2] > q[1])}
        rows.append({"patient": who, "voxel_mm": sp.round(2).tolist(), **{k: {"copy_and_official": dice(mine[k], off[k]), "copy_and_reference": dice(mine[k], r), "official_and_reference": dice(off[k], r)} for k, r in (("whole", lab > 0), ("enhancing", lab == 2))}})
        print(rows[-1], flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], *map(int, sys.argv[3:5]))
