"""Creates the demonstration scans in data/demo_scans.

Tumour scans: six public research scans of four patients in demo/scans (see demo/scans/README.md). Scan without a tumour: the ICBM152 average
template. Names, dates, histories and hospital numbers are all invented.
"""
import gzip
import io
import json
import sys
import zipfile
from pathlib import Path

import nibabel as nib
import numpy as np
import pydicom
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, MRImageStorage, generate_uid

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from ml.preprocessing.synthetic import make_case  # noqa: E402

PUBLIC = ROOT / "demo" / "scans"
NAMES = ("T1CE", "FLAIR", "T1", "T2")
# series description, contrast agent, repetition, echo and inversion time: typical values, invented for the demo files
HEADERS = {"T1CE": ("AX T1 MPRAGE POST GD", "invented", 1900, 2.5, 900), "T1": ("AX T1 MPRAGE", "", 1900, 2.5, 900), "T2": ("AX T2 TSE", "", 5000, 95, 0), "FLAIR": ("AX T2 FLAIR", "", 9000, 120, 2500)}


def nifti(v: np.ndarray, aff, note: bytes) -> bytes:
    im = nib.Nifti1Image((v / v.max() * 4000).astype(np.int16), aff)
    im.header["descrip"] = note
    im.header.set_xyzt_units("mm")
    return gzip.compress(im.to_bytes(), 6)


def dicom_zip(c, every: int = 2, drop: tuple = ()) -> bytes:
    """One series from a synthetic case."""
    return dicom_study({"T1CE": c.image}, c.affine, every, drop)


def dicom_study(series: dict[str, np.ndarray], affine, every: int = 1, drop: tuple = ()) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, n, d in dicom_images(series, affine, every, drop):
            f = io.BytesIO()
            pydicom.dcmwrite(f, d, enforce_file_format=True)
            z.writestr(f"{name}/IM{n:04d}.dcm", f.getvalue())
    return buf.getvalue()


def dicom_images(series: dict[str, np.ndarray], affine, every: int = 1, drop: tuple = (), patient: str = "MRN-000000", day: str = "20260110"):
    """Axial DICOM series with fictional identifiers, so the de-identification step has something to remove."""
    study, frame = generate_uid(), generate_uid()
    for name, image in series.items():
        v, uid = (image / image.max() * 4000).astype(np.int16), generate_uid()
        sp = [float(affine[i, i]) for i in range(3)]
        text, agent, tr, te, ti = HEADERS[name]
        for n, k in enumerate(range(0, v.shape[2], every)):
            if n in drop:
                continue
            m = FileMetaDataset()
            m.MediaStorageSOPClassUID, m.MediaStorageSOPInstanceUID, m.TransferSyntaxUID = MRImageStorage, generate_uid(), ExplicitVRLittleEndian
            d = FileDataset(None, {}, file_meta=m, preamble=b"\0" * 128)
            d.SOPClassUID, d.SOPInstanceUID, d.StudyInstanceUID, d.SeriesInstanceUID, d.FrameOfReferenceUID = MRImageStorage, m.MediaStorageSOPInstanceUID, study, uid, frame
            d.PatientName, d.PatientID, d.PatientBirthDate, d.InstitutionName, d.ReferringPhysicianName = "FICTIONAL^DEMO", patient, "19900101", "Fictional Hospital", "NOBODY^DR"
            d.StudyDate, d.AccessionNumber, d.Modality, d.SeriesDescription, d.ContrastBolusAgent = day, "ACC-0", "MR", text, agent
            d.RepetitionTime, d.EchoTime, d.InversionTime, d.MagneticFieldStrength, d.SliceThickness, d.InstanceNumber = tr, te, ti, 3, every * sp[2], n + 1
            d.add_new((0x0009, 0x0010), "LO", "FICTIONAL PRIVATE")
            d.add_new((0x0009, 0x1001), "LO", "private value")
            # RAS array to LPS slice: columns run to patient left, rows to posterior.
            px = v[::-1, ::-1, k].T
            d.Rows, d.Columns = px.shape
            d.PixelSpacing, d.ImageOrientationPatient = [sp[1], sp[0]], [1, 0, 0, 0, 1, 0]
            x = affine @ [v.shape[0] - 1, v.shape[1] - 1, k, 1]
            d.ImagePositionPatient = [float(-x[0]), float(-x[1]), float(x[2])]
            d.SamplesPerPixel, d.PhotometricInterpretation, d.BitsAllocated, d.BitsStored, d.HighBit, d.PixelRepresentation = 1, "MONOCHROME2", 16, 16, 15, 1
            d.PixelData = px.tobytes()
            yield name, n, d


def public(name: str) -> tuple[dict[str, np.ndarray], np.ndarray, np.ndarray]:
    """Series, expert labels (1 swelling, 2 non-enhancing tumour, 3 enhancing tumour) and affine of one bundled scan."""
    ims = {n: nib.load(PUBLIC / f"{name}-{n.lower()}.nii.gz") for n in NAMES}
    return {n: np.asarray(i.dataobj, np.float32) for n, i in ims.items()}, np.asarray(nib.load(PUBLIC / f"{name}-labels.nii.gz").dataobj).astype(np.uint8), ims["T1CE"].affine


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    note, truth = b"MSD Task01, CC-BY-SA 4.0, demo copy", {}
    for name in sorted(p.name.removesuffix("-t1ce.nii.gz") for p in PUBLIC.glob("*-t1ce.nii.gz")):
        s, y, aff = public(name)
        for n, v in s.items():
            (out / f"{name}-{n.lower()}.nii.gz").write_bytes(nifti(v, aff, note))
        truth[name] = {"tumor_ml": round(float((y >= 2).sum()) / 1000, 2), "enhancing_ml": round(float((y == 3).sum()) / 1000, 2), "swelling_ml": round(float((y == 1).sum()) / 1000, 2)}
        if name == "demo-a":
            (out / "demo-a-dicom.zip").write_bytes(dicom_study(s, aff))
            (out / "demo-incomplete-dicom.zip").write_bytes(dicom_study({"T1CE": s["T1CE"]}, aff, drop=(60, 61, 62, 90)))
    for f in (PUBLIC / "lumiere").glob("*.nii.gz"):  # two dated scans of one patient, for the comparison
        (out / f.name).write_bytes(f.read_bytes())
    (out / "demo-picture.png").write_bytes((PUBLIC / "demo-picture.png").read_bytes())
    c = make_case(91, 1.0, [], anatomy_seed=90, noise=.018, deform_mm=4.0)
    (out / "demo-no-tumor.nii.gz").write_bytes(nifti(c.image, c.affine, b"SYNTHETIC demo from ICBM152 template"))
    (out / "truth.json").write_text(json.dumps(truth, indent=1))
    print("wrote", sorted(p.name for p in out.iterdir()))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "demo_scans")
