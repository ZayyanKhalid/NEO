"""Compare NEO's main network with a pretrained nnU-Net on scans from another hospital (LUMIERE, CC0).

NEO_ENV_WITH_NNUNET/bin/python ml/evaluation/compare_lumiere.py ../tumour-data/lumiere ../tumour-data/nnunet [first last]

Why LUMIERE: the nnU-Net was trained on every BraTS 2021 training case, which may include our own test patients.
What it cannot show: LUMIERE's outlines were made by HD-GLIO, itself an nnU-Net, not by experts. The scores below are agreement, not accuracy.
"""
import json
import sys
import time
from pathlib import Path

import nibabel as nib
import numpy as np
import torch
from nibabel.orientations import apply_orientation, axcodes2ornt, inv_ornt_aff, io_orientation, ornt_transform

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from imaging.geometry import brain_mask  # noqa: E402
from inference import engine  # noqa: E402

FILES = {"T1": "T1", "T1CE": "CT1", "T2": "T2", "FLAIR": "FLAIR"}
DEV = torch.device("mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu")


def dice(p, t):
    n = int(p.sum() + t.sum())
    return round(2 * int((p & t).sum()) / n, 4) if n else None


def scan(folder: Path):
    out, aff = {}, None
    for name, f in FILES.items():
        im = nib.load(folder / f"{f}_r2s_bet_reg.nii.gz")
        out[name], aff = np.asarray(im.dataobj, np.float32), im.affine
    lab = np.asarray(nib.load(folder / "segmentation.nii.gz").dataobj).round().astype(np.uint8)
    return out, lab, aff


def neo(series, aff):
    v = series["T1CE"]
    sp = np.linalg.norm(aff[:3, :3], axis=0)
    b, how = brain_mask(v, sp)
    r = engine.predict(series, b, sp)
    core = r["lesion"] > .5
    return {"whole": (core | (r["edema"] > .5)) & b, "enhancing": core & (r["enhancing"] * 2 > r["lesion"]) & b}, {"out_of_distribution": bool(r["ood"]["out_of_distribution"]), "agreement": r.get("agreement_dice"), "brain": how}


def nnunet(folder: Path):
    """The official inference code, with weights read as plain numbers (no code from the file is run)."""
    from nnunetv2.inference.predict_from_raw_data import nnUNetPredictor
    from nnunetv2.utilities.get_network_from_plans import get_network_from_plans
    from nnunetv2.utilities.label_handling.label_handling import determine_num_input_channels
    from nnunetv2.utilities.plans_handling.plans_handler import PlansManager

    try:
        from numpy._core.multiarray import scalar
    except ImportError:
        from numpy.core.multiarray import scalar
    kinds = [type(np.dtype(t)) for t in ("float64", "float32", "int64")]
    with torch.serialization.safe_globals([(scalar, "numpy.core.multiarray.scalar"), np.dtype, *kinds]):
        ck = torch.load(folder / "checkpoint_final.pth", map_location="cpu", weights_only=True)
    pm, dj = PlansManager(json.loads((folder / "plans.json").read_text())), json.loads((folder / "dataset.json").read_text())
    cm = pm.get_configuration("3d_fullres")
    net = get_network_from_plans(cm.network_arch_class_name, cm.network_arch_init_kwargs, cm.network_arch_init_kwargs_req_import,
                                 determine_num_input_channels(pm, cm, dj), pm.get_label_manager(dj).num_segmentation_heads, deep_supervision=False)
    p = nnUNetPredictor(tile_step_size=.5, use_gaussian=True, use_mirroring=False, perform_everything_on_device=False, device=DEV, verbose=False, verbose_preprocessing=False, allow_tqdm=False)
    p.manual_initialization(net, pm, cm, [ck["network_weights"]], dj, ck["trainer_name"], None)
    return p


def run_nnunet(p, series, aff):
    """The network learned from scans stored left, back, up."""
    o = ornt_transform(io_orientation(aff), axcodes2ornt("LPS"))
    any_ = series["T1CE"]
    x = np.stack([apply_orientation(series[k], o).transpose(2, 1, 0) for k in ("T1", "T1CE", "T2", "FLAIR")])
    sp = nib.affines.voxel_sizes(aff @ inv_ornt_aff(o, any_.shape))
    y = p.predict_single_npy_array(np.where(np.abs(x) > 0, x, 0).astype(np.float32), {"spacing": [float(s) for s in sp[::-1]]}, None, None, False)
    y = apply_orientation(y.transpose(2, 1, 0), ornt_transform(axcodes2ornt("LPS"), io_orientation(aff)))
    return {"whole": np.isin(y, (1, 2, 4)), "enhancing": y == 4}


def main(data, model, first=0, last=None):
    data = Path(data)
    picked = json.loads((data / "picked.json").read_text())
    todo = [(p, w, "before surgery") for p, w in picked["before_surgery"]]
    todo += [(p, w, "after surgery") for p, a, _, b, _ in picked["pairs"] for w in (a, b)]
    out = data / "results"
    out.mkdir(exist_ok=True)
    base = nnunet(Path(model))
    for p, w, when in todo[first:last]:
        dst, t = out / f"{p}_{w}.json", time.time()
        if dst.exists():
            continue
        s, lab, aff = scan(data / "scans" / p / w)
        ml = float(abs(np.linalg.det(aff[:3, :3]))) / 1000
        ref = {"whole": lab > 0, "enhancing": lab == 2}
        a, info = neo(s, aff)
        t1 = time.time()
        b = run_nnunet(base, s, aff)
        row = {"patient": p, "date": w, "when": when, "voxel_mm": [round(float(x), 2) for x in np.linalg.norm(aff[:3, :3], axis=0)], **info, "seconds": [round(t1 - t), round(time.time() - t1)]}
        for k in ref:
            row[k] = {"neo": dice(a[k], ref[k]), "nnunet": dice(b[k], ref[k]), "neo_and_nnunet": dice(a[k], b[k]),
                      "ml": {"neo": round(a[k].sum() * ml, 2), "nnunet": round(b[k].sum() * ml, 2), "hd_glio": round(ref[k].sum() * ml, 2)}}
        dst.write_text(json.dumps(row))
        print(row, flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], *map(int, sys.argv[3:5]))
