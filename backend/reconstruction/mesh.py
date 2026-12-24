"""Surfaces from voxels. Only structures that exist in the image or the mask are ever meshed."""
import numpy as np
import trimesh
from scipy import ndimage as ndi
from skimage.measure import marching_cubes

COLORS = {"brain": [176, 184, 192, 90], "edema": [240, 150, 60, 120], "lesion": [226, 60, 60, 255]}


def surface(mask: np.ndarray, aff, step: int = 1, smooth: int = 10, blur: float = 0.6) -> trimesh.Trimesh | None:
    idx = np.argwhere(mask)
    if len(idx) < 8:
        return None
    lo = np.maximum(idx.min(0) - 3, 0)
    hi = np.minimum(idx.max(0) + 4, mask.shape)
    f = np.pad(mask[tuple(slice(a, b) for a, b in zip(lo, hi, strict=True))].astype(np.float32), 3)
    v, faces, _, _ = marching_cubes(ndi.gaussian_filter(f, blur), 0.5, step_size=step)
    aff = np.asarray(aff, float)
    m = trimesh.Trimesh((v - 3 + lo) @ aff[:3, :3].T + aff[:3, 3], faces, process=True)
    if smooth:
        trimesh.smoothing.filter_taubin(m, lamb=0.5, nu=0.53, iterations=smooth)
    if m.volume < 0:
        m.invert()
    return m


def build(brain: np.ndarray, mask: np.ndarray, aff, edema_value: int) -> tuple[trimesh.Scene, list[dict]]:
    """Scene units are millimetres in patient RAS space."""
    from imaging.geometry import spacing_of

    vox = float(abs(np.linalg.det(np.asarray(aff)[:3, :3])))
    step = max(1, int(round(2.5 / float(spacing_of(aff).mean()))))
    parts, info = [("brain", brain, step, 12, 1.2)], []
    parts += [(f"lesion_{i}", mask == i, 1, 6, 0.6) for i in np.unique(mask) if 0 < i < edema_value]
    parts.append(("edema", mask == edema_value, 1, 8, 0.8))
    sc = trimesh.Scene()
    for name, m, st, sm, bl in parts:
        vv = float(m.sum()) * vox / 1000
        s = surface(m, aff, st, sm, bl)
        if s is None:
            continue
        for b in (bl / 2, 0):  # smoothing eats a tiny area, so smooth it less
            if abs(abs(s.volume) / 1000 - vv) <= .1 * vv:
                break
            s = surface(m, aff, 1, 0, b)
        s.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
            name=name, baseColorFactor=COLORS[name.split("_")[0]], metallicFactor=0.0, roughnessFactor=0.75))
        sc.add_geometry(s, geom_name=name, node_name=name)
        mv = abs(float(s.volume)) / 1000
        info.append({"name": name, "faces": int(len(s.faces)), "mesh_ml": round(mv, 3), "voxel_ml": round(vv, 3), "difference_pct": round(100 * (mv - vv) / vv, 1)})
    return sc, info


def export(scene: trimesh.Scene, fmt: str) -> bytes:
    if fmt == "glb":
        return scene.export(file_type="glb")
    solid = trimesh.util.concatenate([g for n, g in scene.geometry.items()])
    out = solid.export(file_type=fmt)
    return out.encode() if isinstance(out, str) else out


def snapshot(brain: np.ndarray, mask: np.ndarray, aff, edema_value: int, axis: int, size=420) -> np.ndarray:
    """Orthographic render straight from voxels, used in the PDF. RGB uint8, superior up."""
    from imaging.geometry import spacing_of

    sp = spacing_of(aff)
    iso = 1.5
    z = [s / iso for s in sp]
    b = ndi.gaussian_filter(ndi.zoom(brain.astype(np.float32), z, order=1), 1.0)
    les = ndi.zoom(((mask > 0) & (mask < edema_value)).astype(np.float32), z, order=1) > .5
    ed = ndi.zoom((mask == edema_value).astype(np.float32), z, order=1) > .5
    mv = lambda a: np.moveaxis(a, axis, 0)[::-1]  # noqa: E731  look from +axis

    def shade(vol, blur):
        vol = mv(vol)
        hit = vol > .5
        any_ = hit.any(0)
        depth = ndi.gaussian_filter(np.where(any_, hit.argmax(0), vol.shape[0]).astype(np.float32), blur)
        gy, gx = np.gradient(depth)
        n = 1 / np.sqrt(1 + gx**2 + gy**2)
        return any_, 0.25 + 0.75 * n * (0.8 + 0.2 * np.clip(-gx * n + gy * n, -1, 1))

    img = np.full((*mv(b).shape[1:], 3), 1.0, np.float32)
    for vol, col, alpha, bl in ((b, (.62, .66, .70), .75, .7), (ed.astype(np.float32), (.94, .59, .24), .45, .7), (les.astype(np.float32), (.88, .20, .20), .9, .7)):
        a, s = shade(vol, bl)
        img[a] = img[a] * (1 - alpha) + alpha * (np.array(col) * s[a][:, None])
    img = np.transpose(img, (1, 0, 2))[::-1]
    if axis == 1:  # seen from the front, the patient's right is on the viewer's left
        img = img[:, ::-1]
    k = size / max(img.shape[:2])
    return (np.clip(ndi.zoom(img, (k, k, 1), order=1), 0, 1) * 255).astype(np.uint8)
