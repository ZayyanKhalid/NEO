"""Copies four test scans out of the public archive into demo/scans, so the demo runs without the 7.6 GB download.

python demo/pick_public.py <Task01_BrainTumour.tar>
They were chosen by tumour size and type before any result was known, and they come from patients the networks never saw.
"""
import gzip
import sys
from pathlib import Path

import nibabel as nib
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from ml.preprocessing.tumour import index, load  # noqa: E402

PICK = {"demo-a": "BRATS_200", "demo-a-second": "BRATS_203", "demo-b": "BRATS_052", "demo-c": "BRATS_029"}


def write(v: np.ndarray, aff, name: str) -> None:
    im = nib.Nifti1Image(v, aff)
    im.header["descrip"] = b"MSD Task01 BrainTumour, CC-BY-SA 4.0"
    im.header.set_xyzt_units("mm")
    (ROOT / "demo" / "scans" / f"{name}.nii.gz").write_bytes(gzip.compress(im.to_bytes(), 9))


def main(tar: str):
    _, channels, codes, cases = index(tar)
    (ROOT / "demo" / "scans").mkdir(exist_ok=True)
    for name, cid in PICK.items():
        series, _, y, aff = load(tar, *cases[cid], channels, codes)
        for s, v in series.items():  # 500 grey levels keep the files small
            write(np.clip(v / np.percentile(v[v > 0], 99.9) * 500, 0, 600).round().astype(np.int16), aff, f"{name}-{s.lower()}")
        write(y, aff, f"{name}-labels")
        if name == "demo-a":  # one flat picture for showing the PNG upload: the axial slice with the most tumour, patient's right on the left
            k = int((y >= 2).sum((0, 1)).argmax())
            v = np.clip(series["T1CE"][:, :, k] / np.percentile(series["T1CE"][series["T1CE"] > 0], 99.7), 0, 1)
            im = Image.fromarray((np.rot90(v)[:, ::-1] * 255).astype(np.uint8))
            im.resize((im.width * 3, im.height * 3), Image.BICUBIC).save(ROOT / "demo" / "scans" / "demo-picture.png")


if __name__ == "__main__":
    main(sys.argv[1])
