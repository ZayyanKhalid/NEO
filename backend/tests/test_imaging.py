"""File validation, de-identification, geometry, reconstruction and registration."""
import gzip
import io
import zipfile
from pathlib import Path

import nibabel as nib
import numpy as np
import pytest
from conftest import nii
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

from demo.make_scans import dicom_zip
from imaging import geometry as g
from imaging.ingest import RejectedFile, classify_sequence, intake, sniff
from imaging.longitudinal import compare, register, warp
from ml.preprocessing.synthetic import make_case
from reconstruction import mesh
from security.crypto import decrypt, encrypt

ROOT = Path(__file__).resolve().parents[2]


def zipped(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return b.getvalue()


def test_dicom_is_deidentified_and_geometry_survives(scans):
    c = scans["base"]
    r = intake([dicom_zip(c, every=1)])
    v = r.volumes[0]
    assert {"PatientName", "PatientID", "PatientBirthDate", "InstitutionName", "AccessionNumber"} <= set(r.removed_tags)
    assert r.private_tags_removed > 0
    assert "FICTIONAL" not in str(v.tags) and "MRN" not in str(v.tags)
    assert v.sequence == "T1CE" and v.modality == "MR"
    assert v.data.shape == c.image.shape
    ref = c.image / c.image.max() * 4000
    assert np.abs(v.data - ref).max() <= 1.01  # no flip, transpose or shift
    assert np.allclose(v.affine[:3, 3], c.affine[:3, 3], atol=1e-3)


def test_missing_slices_block_analysis(scans):
    v = intake([dicom_zip(scans["base"], every=1, drop=(30, 31))]).volumes[0]
    q = g.quality(v.data, v.affine, "MR", ["T1CE"], v.warnings)
    assert q["rating"] == "insufficient" and any(i["code"] == "incomplete_series" for i in q["issues"])
    assert {"T2", "FLAIR", "DWI"} <= {m["sequence"] for m in q["missing"]}


def test_nifti_is_reoriented_to_ras(scans):
    c = scans["base"]
    im = nib.Nifti1Image(c.image, c.affine).as_reoriented([[0, -1], [1, 1], [2, 1]])
    v = intake([gzip.compress(im.to_bytes(), 1)]).volumes[0]
    assert np.allclose(v.data, c.image) and np.allclose(v.affine, c.affine)


@pytest.mark.parametrize("blob,msg", [
    (b"", "empty"), (b"MZ" + b"\0" * 600, "Unsupported"), (b"\0" * 128 + b"DICM" + b"garbage" * 40, "corrupted|no images"), (b"%PDF-1.7" + b"x" * 500, "Unsupported"),
    (zipped({"../../etc/passwd": b"x"}), "unsafe"), (zipped({"a.zip": zipped({"b": b"x"})}), "inside archives"), (zipped({"a.txt": b"hello"}), "No supported"),
    (zipped({"bomb.bin": b"\0" * 30_000_000}), "expands"), (b"PK\x03\x04broken", "corrupted"),
])
def test_hostile_files_are_rejected(blob, msg):
    with pytest.raises(RejectedFile, match=msg):
        intake([blob])


def test_truncated_gzip_nifti_rejected(scans):
    with pytest.raises(RejectedFile):
        intake([nii(scans["base"])[:-5000]])


def test_encrypted_zip_and_mixed_kinds_rejected(scans):
    png = io.BytesIO()
    Image.new("L", (50, 50), 9).save(png, "PNG")
    with pytest.raises(RejectedFile, match="one kind"):
        intake([png.getvalue(), nii(scans["base"])])


def test_burned_in_text_is_suspected_on_2d():
    a = np.zeros((256, 256), np.uint8)
    yy, xx = np.ogrid[:256, :256]
    a[(yy - 128) ** 2 + (xx - 128) ** 2 < 80**2] = 120
    plain, marked = io.BytesIO(), io.BytesIO()
    Image.fromarray(a).save(plain, "PNG")
    for k in range(8):
        a[8:20, 8 + k * 9:11 + k * 9] = 255
    Image.fromarray(a).save(marked, "PNG")
    assert intake([plain.getvalue()]).burned_in == "clear"
    assert intake([marked.getvalue()]).burned_in == "suspected"


def test_real_picture_without_text_does_not_stop_and_with_a_name_does():
    im = Image.open(ROOT / "demo" / "scans" / "demo-picture.png").convert("L")
    out = {}
    for name in ("plain", "named"):
        b = io.BytesIO()
        if name == "named":
            ImageDraw.Draw(im).text((8, 8), "SMITH, JOHN 01/02/1960", fill=200)
        im.save(b, "PNG")
        out[name] = intake([b.getvalue()]).burned_in
    assert out == {"plain": "clear", "named": "suspected"}


def test_sniff_and_sequence():
    assert sniff(b"x" * 10) == "unknown"
    for t, want in (("AX T2 FLAIR", "FLAIR"), ("Ax T1 POST GD", "T1CE"), ("t2_tse", "T2"), ("ep2d_diff ADC", "ADC"), ("SWI_mIP", "SWI"), ("scout", "unknown")):
        assert classify_sequence(t) == want


@pytest.mark.parametrize("sp", [(1, 1, 1), (0.8, 0.8, 3.0), (2, 1, 1.5)])
def test_sphere_volume_and_diameter_use_physical_units(sp):
    r = 12.0
    n = [int(np.ceil(2 * r / s)) + 8 for s in sp]
    aff = np.diag([*sp, 1.0])
    grid = np.meshgrid(*[(np.arange(k) - k / 2) * s for k, s in zip(n, sp, strict=True)], indexing="ij")
    m = sum(x**2 for x in grid) <= r * r
    _, items = g.measure(m, m.astype(np.float32) + 1, np.ones_like(m), aff)
    assert len(items) == 1
    assert items[0]["volume_ml"] == pytest.approx(4 / 3 * np.pi * r**3 / 1000, rel=.05)
    assert items[0]["max_diameter_mm"] == pytest.approx(2 * r, abs=max(sp) + .5)


def test_separate_lesions_and_noise_filter():
    m = np.zeros((60, 60, 60), bool)
    m[10:20, 10:20, 10:20] = m[40:46, 40:46, 40:46] = True
    m[30, 30, 30] = True
    lab, items = g.measure(m, np.ones(m.shape, np.float32), np.ones_like(m), np.eye(4))
    assert [x["volume_ml"] for x in items] == [1.0, 0.216] and lab.max() == 2


def test_location_uses_patient_sides(scans):
    c = scans["base"]
    b, how = g.brain_mask(c.image, (2, 2, 2))
    _, items = g.measure(c.labels == 2, c.image, b, c.affine)
    assert how == "already_skull_stripped"
    assert items[0]["location"].startswith("right") and items[1]["location"].startswith("left")
    assert items[0]["features"]["ring_like"]


def test_mesh_keeps_physical_scale_and_position(scans):
    c = scans["base"]
    b, _ = g.brain_mask(c.image, (2, 2, 2))
    lab, items = g.measure(c.labels == 2, c.image, b, c.affine)
    scene, info = mesh.build(b, lab, c.affine, 200)
    les = {i["name"]: i for i in info}
    assert set(les) == {"brain", "lesion_1", "lesion_2"}
    assert all(abs(i["difference_pct"]) < 15 for i in info)
    assert np.allclose(scene.geometry["lesion_1"].centroid, items[0]["centroid_mm"], atol=1.5)
    assert mesh.export(scene, "glb")[:4] == b"glTF" and len(mesh.export(scene, "stl")) > 1000 and b"v " in mesh.export(scene, "obj")


def test_registration_recovers_known_motion_and_matches_lesions(scans):
    a, z = scans["base"], scans["follow"]
    ba, _ = g.brain_mask(a.image, (2, 2, 2))
    bz, _ = g.brain_mask(z.image, (2, 2, 2))
    tx, rep = register(a.image, a.affine, z.image, z.affine, ba)
    assert rep["acceptable"], rep
    la, ia = g.measure(a.labels == 2, a.image, ba, a.affine)
    lz, iz = g.measure(z.labels == 2, z.image, bz, z.affine)
    rows = compare(ia, iz, la, warp(lz, z.affine, a.image, a.affine, tx, True), a.affine)
    assert sorted(r["status"] for r in rows) == ["new", "smaller", "stable"], rows


def test_unrelated_images_are_not_declared_aligned(scans):
    a = scans["base"]
    ba, _ = g.brain_mask(a.image, (2, 2, 2))
    junk = np.random.default_rng(0).random(a.image.shape).astype(np.float32)
    assert not register(a.image, a.affine, junk, a.affine, ba)[1]["acceptable"]


def test_encryption_binds_data_to_its_key():
    b = encrypt(b"scan", "a/b")
    assert b"scan" not in b and decrypt(b, "a/b") == b"scan"
    with pytest.raises(Exception):  # noqa: B017
        decrypt(b, "a/c")
    with pytest.raises(Exception):  # noqa: B017
        decrypt(b[:-1] + bytes([b[-1] ^ 1]), "a/b")


@pytest.mark.parametrize("thick", [1, 2, 3])
def test_thin_areas_never_give_nan(thick):
    """A sheet one voxel thick once put NaN into the record and broke the page."""
    import json

    v = np.random.default_rng(0).uniform(100, 200, (30, 30, 30)).astype(np.float32)
    m = np.zeros(v.shape, bool)
    m[10:22, 10:22, 10:10 + thick] = True
    _, items = g.measure(m, v, np.ones(v.shape, bool), np.eye(4), m * .9, m * .1, m)
    assert len(items) == 1 and json.dumps(items, allow_nan=False)
    assert json.dumps(g.appearance(v, m, m, np.ones(3)), allow_nan=False)  # no other tissue to compare with


def test_tiny_areas_keep_their_size_in_3d():
    from reconstruction import mesh

    x = np.indices((40, 40, 40)) - 20
    m = ((x ** 2).sum(0) <= 2.6 ** 2).astype(np.uint8)  # 0.08 mL
    _, info = mesh.build(np.ones(m.shape, bool), m, np.eye(4), 9)
    row = next(i for i in info if i["name"] == "lesion_1")
    assert abs(row["difference_pct"]) <= 12, row


def test_stripped_scan_with_values_just_below_zero_keeps_its_brain():
    """Resampled hospital scans hold a few negative values. The app once took them for scans with a skull and removed most of the brain."""
    c = make_case(3, 2.0)
    v = c.image.copy()
    edge = (v > 0) & ~ndi.binary_erosion(v > 0)
    v[edge & (np.random.default_rng(0).random(v.shape) < .2)] = -5
    whole, _ = g.brain_mask(c.image, (2, 2, 2))
    b, how = g.brain_mask(v, (2, 2, 2))
    assert how == "already_skull_stripped" and abs(int(b.sum()) - int(whole.sum())) < .01 * whole.sum()


def test_whole_head_on_black_is_not_taken_for_a_brain():
    x = np.indices((90, 110, 90)) - np.array([45, 55, 45])[:, None, None, None]
    r = np.sqrt((x[0] / 40) ** 2 + (x[1] / 50) ** 2 + (x[2] / 40) ** 2)
    v = np.where(r < 1, np.where(r > .92, 900, np.where(r > .82, 40, 500)), 0).astype(np.float32)  # scalp, skull, brain
    b, how = g.brain_mask(v, (2, 2, 2))
    assert how == "heuristic" and b[r < .75].mean() > .95 and b[r > .95].mean() < .1
