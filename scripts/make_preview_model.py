"""Builds the landing-page model from a public demo scan and its expert outline."""
import sys
from pathlib import Path

import nibabel as nib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from scipy import ndimage as ndi  # noqa: E402

from imaging.geometry import brain_mask  # noqa: E402
from reconstruction.mesh import surface  # noqa: E402

COLORS = {"brain": [176, 184, 192, 255], "edema": [240, 150, 60, 255], "lesion": [226, 60, 60, 255]}


def main():
    import trimesh

    d = ROOT / "demo/scans"
    img, truth = nib.load(d / "demo-a-t1ce.nii.gz"), nib.load(d / "demo-a-labels.nii.gz")
    v, m = np.asarray(img.dataobj, np.float32), np.asarray(truth.dataobj).astype(np.uint8)
    lab, _ = ndi.label(m >= 2)  # 1 is swelling, 2 and 3 are tumour
    big = [i for i, c in enumerate(np.bincount(lab.ravel())[1:], 1) if c >= 500]
    brain, _ = brain_mask(v, np.array(img.header.get_zooms()[:3], float), "MR")
    sc = trimesh.Scene()
    parts = [("brain", brain, 3, 12, 1.0), ("edema", m == 1, 2, 8, 0.8)] + [(f"lesion_{k}", lab == i, 1, 6, 0.6) for k, i in enumerate(big, 1)]
    for name, mask, step, smooth, blur in parts:
        s = surface(mask, img.affine, step, smooth, blur)
        if s is not None:
            s.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(name=name, baseColorFactor=COLORS[name.split("_")[0]], metallicFactor=0.0, roughnessFactor=0.75))
            sc.add_geometry(s, geom_name=name, node_name=name)
    out = ROOT / "frontend/public/demo-brain.glb"
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(sc.export(file_type="glb"))
    print({n: len(g.faces) for n, g in sc.geometry.items()}, out.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
