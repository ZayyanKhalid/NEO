"""Rigid registration of two studies and lesion-by-lesion change."""
import numpy as np
import SimpleITK as sitk
from scipy import ndimage as ndi
from scipy.optimize import linear_sum_assignment

STABLE_PCT = 20.0  # engineering default: smaller changes are reported as "within measurement tolerance"


def _itk(v, aff):
    aff = np.asarray(aff, float)
    sp = np.linalg.norm(aff[:3, :3], axis=0)
    im = sitk.GetImageFromArray(np.ascontiguousarray(v.transpose(2, 1, 0)))
    flip = np.diag([-1.0, -1.0, 1.0])
    im.SetSpacing([float(x) for x in sp])
    im.SetOrigin((flip @ aff[:3, 3]).tolist())
    im.SetDirection((flip @ (aff[:3, :3] / sp)).ravel().tolist())
    return im


# Measured on 38 pairs of real scans from the training patients (docs/09-testing-report.md): after alignment the brains of one patient overlapped
# by 0.974 or more and those of two patients by 0.953 or less. Similarity did not separate them, because contrast differs between scanners.
SAME_HEAD = 0.965


def register(fixed, faff, moving, maff, fixed_brain) -> tuple[sitk.Transform, dict]:
    f, m = _itk(fixed.astype(np.float32), faff), _itk(moving.astype(np.float32), maff)
    init = sitk.CenteredTransformInitializer(f, m, sitk.Euler3DTransform(), sitk.CenteredTransformInitializerFilter.MOMENTS)
    r = sitk.ImageRegistrationMethod()
    r.SetMetricAsMattesMutualInformation(40)
    r.SetMetricSamplingStrategy(r.REGULAR)
    r.SetMetricSamplingPercentage(0.08, 42)
    r.SetInterpolator(sitk.sitkLinear)
    r.SetOptimizerAsRegularStepGradientDescent(1.0, 1e-4, 120, relaxationFactor=0.6)
    r.SetOptimizerScalesFromPhysicalShift()
    r.SetShrinkFactorsPerLevel([4, 2])
    r.SetSmoothingSigmasPerLevel([2, 1])
    r.SetInitialTransform(init, inPlace=False)
    tx = r.Execute(f, m)
    warped = sitk.GetArrayFromImage(sitk.Resample(m, f, tx, sitk.sitkLinear, 0.0)).transpose(2, 1, 0)
    a, b = fixed[fixed_brain], warped[fixed_brain]
    ncc = float(np.corrcoef(a, b)[0, 1])
    mb = warped > 0.05 * np.percentile(warped, 99)
    dice = float(2 * (mb & fixed_brain).sum() / max(mb.sum() + fixed_brain.sum(), 1))
    return tx, {"similarity": round(ncc, 3), "brain_overlap": round(dice, 3), "acceptable": dice > SAME_HEAD or (ncc > 0.6 and dice > 0.85), "method": "rigid, mutual information"}


def warp(vol, vaff, like, laff, tx, labels=False):
    out = sitk.Resample(_itk(vol.astype(np.uint8 if labels else np.float32), vaff), _itk(like.astype(np.float32), laff), tx,
                        sitk.sitkNearestNeighbor if labels else sitk.sitkLinear, 0)
    return sitk.GetArrayFromImage(out).transpose(2, 1, 0)


def compare(base_lesions: list[dict], cur_lesions: list[dict], base_mask, cur_mask_on_base, aff) -> list[dict]:
    """Volumes come from each study's own grid; registration only decides which lesion is which."""
    sp = np.linalg.norm(np.asarray(aff)[:3, :3], axis=0)
    cost = np.full((len(base_lesions), len(cur_lesions)), 1e6)
    cents = {}
    for j, c in enumerate(cur_lesions):
        m = cur_mask_on_base == c["label"]
        cents[j] = np.array(ndi.center_of_mass(m)) if m.any() else None
    for i, b in enumerate(base_lesions):
        bm = base_mask == b["label"]
        for j, c in enumerate(cur_lesions):
            if cents[j] is None:
                continue
            dist = float(np.linalg.norm((cents[j] - np.array(b["centroid_vox"])) * sp))
            overlap = bool((bm & (cur_mask_on_base == c["label"])).any())
            if overlap or dist < 8:
                cost[i, j] = dist - (5 if overlap else 0) + 10
    rows, used = [], set()
    for i, j in zip(*linear_sum_assignment(cost), strict=True) if cost.size else []:
        if cost[i, j] >= 1e6:
            continue
        b, c = base_lesions[i], cur_lesions[j]
        used |= {("b", i), ("c", j)}
        pct = 100 * (c["volume_ml"] - b["volume_ml"]) / b["volume_ml"]
        rows.append({"status": "larger" if pct > STABLE_PCT else "smaller" if pct < -STABLE_PCT else "stable", "baseline_label": b["label"], "current_label": c["label"],
                     "baseline_ml": b["volume_ml"], "current_ml": c["volume_ml"], "change_pct": round(pct, 1),
                     "baseline_mm": b["max_diameter_mm"], "current_mm": c["max_diameter_mm"], "location": b["location"]})
    rows += [{"status": "not_seen", "baseline_label": b["label"], "current_label": None, "baseline_ml": b["volume_ml"], "current_ml": 0.0, "change_pct": -100.0,
              "baseline_mm": b["max_diameter_mm"], "current_mm": 0.0, "location": b["location"]} for i, b in enumerate(base_lesions) if ("b", i) not in used]
    rows += [{"status": "new", "baseline_label": None, "current_label": c["label"], "baseline_ml": 0.0, "current_ml": c["volume_ml"], "change_pct": None,
              "baseline_mm": 0.0, "current_mm": c["max_diameter_mm"], "location": c["location"]} for j, c in enumerate(cur_lesions) if ("c", j) not in used]
    return rows
