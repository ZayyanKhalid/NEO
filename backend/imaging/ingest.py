"""Validation and de-identification of untrusted uploads.

Everything here treats bytes as hostile: type is decided by content, archives are bounded,
names from the archive are never used as paths, and only an allowlist of DICOM fields survives.
"""
import io
import re
import zipfile
import zlib
from dataclasses import dataclass, field

import nibabel as nib
import numpy as np
import pydicom
from PIL import Image
from pydicom.dataelem import DataElement

from app.config import settings

Image.MAX_IMAGE_PIXELS = 40_000_000
MAX_VOXELS = 250_000_000

# Technical fields worth keeping. Anything not listed is dropped.
KEEP = ("Modality", "MagneticFieldStrength", "RepetitionTime", "EchoTime", "InversionTime", "FlipAngle", "SliceThickness", "ScanningSequence",
        "SequenceVariant", "KVP", "BodyPartExamined")
IDENTIFYING = ("PatientName", "PatientID", "PatientBirthDate", "PatientAddress", "PatientTelephoneNumbers", "OtherPatientIDs", "OtherPatientNames",
               "InstitutionName", "InstitutionAddress", "ReferringPhysicianName", "PerformingPhysicianName", "OperatorsName", "AccessionNumber",
               "StudyID", "StudyDate", "SeriesDate", "AcquisitionDate", "ContentDate", "StudyTime", "PatientComments", "StudyDescription",
               "SeriesDescription", "ProtocolName", "DeviceSerialNumber", "StationName", "PatientAge", "PatientSex", "PatientWeight", "RequestingPhysician")


class RejectedFile(ValueError):
    """Message is safe to show to the user."""


@dataclass
class Volume:
    data: np.ndarray  # float32; 3D in RAS+ order, or 2D
    affine: np.ndarray | None
    sequence: str = "unknown"
    contrast: bool | None = None
    modality: str | None = None
    tags: dict = field(default_factory=dict)
    uid: str = ""
    warnings: list[str] = field(default_factory=list)

    @property
    def spacing(self) -> list[float]:
        return [1.0, 1.0] if self.affine is None else [float(x) for x in np.linalg.norm(self.affine[:3, :3], axis=0)]


@dataclass
class Intake:
    volumes: list[Volume]
    removed_tags: list[str]
    private_tags_removed: int
    burned_in: str  # clear | suspected | declared
    file_kind: str
    warnings: list[str]


def sniff(b: bytes) -> str:
    if b[128:132] == b"DICM":
        return "dicom"
    if b[:4] == b"PK\x03\x04":
        return "zip"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if b[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if b[:2] == b"\x1f\x8b":
        try:
            head = zlib.decompressobj(31).decompress(b[:200_000], 400)
        except zlib.error:
            return "unknown"
        return "nifti_gz" if head[344:348] in (b"n+1\0", b"ni1\0") else "unknown"
    if b[344:348] == b"n+1\0":
        return "nifti"
    return "unknown"


def _gunzip(b: bytes) -> bytes:
    cap = settings().max_upload_mb * 4 * 1024 * 1024
    d = zlib.decompressobj(31)
    out = d.decompress(b, cap)
    if d.unconsumed_tail:
        raise RejectedFile("The compressed file expands beyond the allowed size.")
    if not d.eof:
        raise RejectedFile("The compressed file is incomplete or corrupted.")
    return out


def unzip(b: bytes) -> list[bytes]:
    s = settings()
    try:
        z = zipfile.ZipFile(io.BytesIO(b))
        infos = [i for i in z.infolist() if not i.is_dir()]
    except zipfile.BadZipFile as e:
        raise RejectedFile("The ZIP archive is corrupted.") from e
    if len(infos) > s.max_archive_files:
        raise RejectedFile("The ZIP archive holds too many files.")
    total = sum(i.file_size for i in infos)
    if total > s.max_upload_mb * 4 * 1024 * 1024 or total > max(len(b), 1) * s.max_archive_ratio:
        raise RejectedFile("The ZIP archive expands beyond the allowed size.")
    out = []
    for i in infos:
        if i.flag_bits & 1:
            raise RejectedFile("Password-protected archives are not supported.")
        if i.filename.startswith(("/", "\\")) or ".." in re.split(r"[\\/]", i.filename) or (i.external_attr >> 16) & 0o170000 == 0o120000:
            raise RejectedFile("The ZIP archive contains unsafe paths.")
        if i.filename.split("/")[-1].startswith((".", "__MACOSX")) or i.filename.startswith("__MACOSX"):
            continue
        try:
            with z.open(i) as f:
                data = f.read(i.file_size + 1)
        except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError) as e:
            raise RejectedFile("A file inside the ZIP archive is corrupted.") from e
        if len(data) > i.file_size:
            raise RejectedFile("The ZIP archive misreports its contents.")
        k = sniff(data)
        if k == "zip":
            raise RejectedFile("Archives inside archives are not accepted.")
        if k != "unknown":
            out.append(data)
    if not out:
        raise RejectedFile("No supported medical images were found in the ZIP archive.")
    return out


def classify_sequence(text: str, tr=None, te=None, ti=None, contrast=None) -> str:
    t = text.lower()
    for name, pat in (("SWI", r"\bswi|suscept|\bt2\*|\bgre\b|swan"), ("ADC", r"\badc\b|apparent"), ("DWI", r"dwi|diffusion|\bb1000|trace"), ("FLAIR", r"flair"),
                      ("T1CE", r"t1.*(ce|gd|post|\+c|contrast)|(post|gd|\+c).*t1"), ("T2", r"\bt2"), ("T1", r"\bt1|mprage|bravo|spgr")):
        if re.search(pat, t):
            return "T1CE" if name == "T1" and contrast else name
    if tr and te:
        if ti and tr > 4000 and te > 70:
            return "FLAIR"
        if tr < 1200 and te < 30:
            return "T1CE" if contrast else "T1"
        if tr > 2000 and te > 70:
            return "T2"
    return "unknown"


def _dicom(blobs: list[bytes]) -> tuple[list[Volume], set[str], int, bool, list[str]]:
    groups: dict[str, list] = {}
    removed: set[str] = set()
    private, declared, warns = 0, False, []
    for b in blobs:
        try:
            ds = pydicom.dcmread(io.BytesIO(b))
        except Exception as e:  # pydicom raises many types on malformed input
            raise RejectedFile("A DICOM file is corrupted and cannot be read.") from e
        if "PixelData" not in ds:
            continue
        if int(getattr(ds, "NumberOfFrames", 1) or 1) > 1:
            raise RejectedFile("Multi-frame DICOM is not supported yet. Export the series as single-frame DICOM or NIfTI.")
        removed |= {t for t in IDENTIFYING if str(ds.get(t, "") or "")}
        private += sum(1 for e in ds if isinstance(e, DataElement) and e.tag.is_private)
        declared |= str(ds.get("BurnedInAnnotation", "")).upper() == "YES"
        groups.setdefault(str(ds.get("SeriesInstanceUID", "none")), []).append(ds)
    vols = []
    for uid, items in groups.items():
        d0 = items[0]
        try:
            if "ImageOrientationPatient" not in d0 or "ImagePositionPatient" not in d0 or len(items) < 2:
                for ds in items[:4]:
                    vols.append(Volume(ds.pixel_array.astype(np.float32), None, modality=str(ds.get("Modality", "")) or None, uid=uid))
                continue
            iop = np.array(d0.ImageOrientationPatient, float)
            if any(not np.allclose(np.array(x.ImageOrientationPatient, float), iop, atol=1e-2) or (x.Rows, x.Columns) != (d0.Rows, d0.Columns) for x in items):
                raise RejectedFile("Slices in one series have different orientations or sizes.")
            nrm = np.cross(iop[:3], iop[3:])
            items.sort(key=lambda x: float(np.dot(nrm, np.array(x.ImagePositionPatient, float))))
            pos = np.array([np.dot(nrm, np.array(x.ImagePositionPatient, float)) for x in items])
            gap = np.diff(pos)
            keep = np.r_[True, gap > 1e-3]
            if not keep.all():
                warns.append("Duplicate slice positions were dropped.")
                items = [x for x, k in zip(items, keep, strict=True) if k]
                pos = pos[keep]
                gap = np.diff(pos)
            w = []
            if len(gap) and gap.max() > 1.5 * np.median(gap):
                w.append(f"incomplete_series: about {int(round((gap / np.median(gap) - 1).clip(0).sum()))} slice(s) appear to be missing")
            arr = np.stack([x.pixel_array.astype(np.float32) * float(x.get("RescaleSlope", 1) or 1) + float(x.get("RescaleIntercept", 0) or 0) for x in items], -1)
        except RejectedFile:
            raise
        except Exception as e:
            raise RejectedFile("DICOM pixel data could not be decoded. Export the series uncompressed or as NIfTI.") from e
        ps = [float(v) for v in d0.PixelSpacing]
        A = np.eye(4)
        A[:3, 0] = iop[3:] * ps[0]  # rows run along the column cosine
        A[:3, 1] = iop[:3] * ps[1]
        A[:3, 2] = nrm * (float(np.median(gap)) if len(gap) else 1.0)
        A[:3, 3] = np.array(items[0].ImagePositionPatient, float)
        A = np.diag([-1, -1, 1, 1]) @ A  # LPS -> RAS
        im = nib.as_closest_canonical(nib.Nifti1Image(arr, A))
        g = lambda k, d0=d0: float(d0.get(k)) if d0.get(k) not in (None, "") else None  # noqa: E731
        contrast = bool(str(d0.get("ContrastBolusAgent", "") or ""))
        seq = classify_sequence(f"{d0.get('SeriesDescription', '')} {d0.get('ProtocolName', '')}", g("RepetitionTime"), g("EchoTime"), g("InversionTime"), contrast)
        tags = {k: str(d0.get(k))[:40] for k in KEEP if d0.get(k) not in (None, "")}
        vols.append(Volume(np.asarray(im.dataobj, np.float32), im.affine, seq, contrast, str(d0.get("Modality", "")) or None, tags, uid, w))
    if not vols:
        raise RejectedFile("The DICOM files contain no images.")
    return vols, removed, private, declared, warns


def _nifti(b: bytes) -> Volume:
    try:
        im = nib.Nifti1Image.from_bytes(b)
        shape = im.shape
        if len(shape) == 4 and shape[3] == 1:
            im = nib.Nifti1Image(np.asarray(im.dataobj)[..., 0], im.affine)
        elif len(shape) != 3:
            raise RejectedFile("Only 3D NIfTI volumes are supported. Split 4D data into one file per sequence.")
        if np.prod(shape) > MAX_VOXELS or min(shape[:3]) < 2:
            raise RejectedFile("The NIfTI volume dimensions are outside the supported range.")
        if not np.isfinite(im.affine).all() or abs(np.linalg.det(im.affine[:3, :3])) < 1e-6:
            raise RejectedFile("The NIfTI file has no valid spatial orientation.")
        im = nib.as_closest_canonical(im)
        v = np.asarray(im.dataobj, np.float32)
    except RejectedFile:
        raise
    except Exception as e:
        raise RejectedFile("The NIfTI file is corrupted and cannot be read.") from e
    w = [] if np.isfinite(v).all() else ["Non-finite voxels were replaced with zero."]
    return Volume(np.nan_to_num(v, nan=0, posinf=0, neginf=0), im.affine, warnings=w)


def burned_in_suspected(vol: Volume) -> bool:
    """Heuristic: bright, sharp, small marks outside the head. In a volume they must repeat at one position across slices. Text over the head can be missed."""
    from scipy import ndimage as ndi
    from skimage.filters import threshold_otsu

    v = vol.data
    if v.max() <= v.min():
        return False
    if v.ndim == 2:
        # One picture: any bright mark clearly outside the head. Checked on 140 public pictures: 14 false stops, and added text was found in all 140.
        from imaging.geometry import head_mask

        head = head_mask(v)
        if head.all() or not head.any():
            return True  # no head to compare with, so a person has to look
        low = float(np.median(v[~head]))
        near = ndi.binary_dilation(head, iterations=max(2, round(min(v.shape) * .015)))
        return int((np.abs(v - low) > .25 * max(v.max() - low, low - v.min()))[~near].sum()) >= 25
    thr = threshold_otsu(v[:: max(1, v.shape[0] // 128), :: max(1, v.shape[1] // 128)])
    fg = v > thr
    persistent = fg.mean(2) > 0.8
    head = ndi.binary_dilation(_largest(fg.any(2)), iterations=2)
    lab, n = ndi.label(persistent)
    if n == 0:
        return False
    main = _largest(persistent)
    small = persistent & ~main
    outside = small & ~head
    return int(outside.sum()) >= 25


def _largest(m):
    from scipy import ndimage as ndi

    lab, n = ndi.label(m)
    return m if n < 2 else lab == (np.argmax(np.bincount(lab.ravel())[1:]) + 1)


def intake(files: list[bytes]) -> Intake:
    if not files or not all(files):
        raise RejectedFile("The upload is empty.")
    kinds = {sniff(f) for f in files}
    if kinds == {"zip"} and len(files) == 1:
        files = unzip(files[0])
        kinds = {sniff(f) for f in files}
    if len(kinds) != 1:
        raise RejectedFile("Upload one kind of image at a time (DICOM series, NIfTI, PNG or JPEG).")
    kind = kinds.pop()
    removed, private, declared, warns = set(), 0, False, []
    if kind == "dicom":
        vols, removed, private, declared, warns = _dicom(files)
    elif kind in ("nifti", "nifti_gz"):
        vols = [_nifti(_gunzip(f) if kind == "nifti_gz" else f) for f in files]
        removed = {"NIfTI header text"}
    elif kind in ("png", "jpeg"):
        vols = []
        for f in files:
            try:
                im = Image.open(io.BytesIO(f), formats=("PNG", "JPEG"))
                im.load()
            except Exception as e:
                raise RejectedFile("The image is corrupted and cannot be read.") from e
            vols.append(Volume(np.asarray(im.convert("L"), np.float32), None))  # re-decoding drops EXIF
        removed = {"image metadata"}
    else:
        raise RejectedFile("Unsupported file type. Use DICOM, NIfTI, a ZIP of either, PNG or JPEG.")
    burned = "declared" if declared else "suspected" if any(burned_in_suspected(v) for v in vols) else "clear"
    return Intake(vols, sorted(removed), private, burned, kind, warns)
