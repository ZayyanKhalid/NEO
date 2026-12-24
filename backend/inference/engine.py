"""Volumetric inference with two networks, Monte Carlo dropout, HiResCAM and an input-distribution check."""
import hashlib
import json
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
from torch.nn import functional as F

from app.config import ROOT, settings
from inference import nnunet
from inference.model import build, sliding, windows
from inference.picture import Frame2D, UNet2D
from inference.preprocess import GRID, SERIES, SPACING, normalise

CKPT = ROOT / "ml" / "checkpoints"
# The main network was chosen on the validation patients, before looking at how the choice changes the test results (MODEL_CARD.md).
# The second opinion is a published nnU-Net. SPARE takes over when a series is missing, because the nnU-Net needs all four.
PRIMARY, SECOND, SPARE, PICTURE = "attn_res_unet3d", "nnunet_brats21", "unet3d", "picture_unet2d"
# Below this overlap of the whole outlined area (tumour plus swelling) the two models disagree. Chosen on the 30 validation patients.
# Not the tumour alone: the nnU-Net learned a narrower definition of it, which raised false alarms (MODEL_CARD.md).
AGREE = .75
_gpu = threading.Lock()


class ModelUnavailable(RuntimeError):
    pass


def device() -> str:
    d = settings().device
    if d != "auto":
        return d
    return "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"


def registry() -> dict:
    p = CKPT / "registry.json"
    return json.loads(p.read_text()) if p.exists() else {}


@lru_cache(maxsize=4)
def load(name: str):
    p: Path = CKPT / f"{name}.pt"
    meta = registry().get(name)
    if not p.exists() or not meta:
        raise ModelUnavailable(f"No registered checkpoint for {name}.")
    if hashlib.sha256(p.read_bytes()).hexdigest() != meta["sha256"]:
        raise ModelUnavailable(f"Checkpoint {name} failed its integrity check and was not loaded.")
    net = UNet2D() if name == PICTURE else nnunet.NNUNet() if name == SECOND else build(name)
    net.load_state_dict(torch.load(p, map_location="cpu", weights_only=True))
    return net.to(device()).eval()


def resize(v: np.ndarray, shape) -> np.ndarray:
    """Trilinear, half-voxel aligned, so down/up sampling does not shift lesions."""
    t = torch.from_numpy(np.ascontiguousarray(v, np.float32))[None, None]
    return F.interpolate(t, tuple(int(s) for s in shape), mode="trilinear", align_corners=False)[0, 0].numpy()


class Frame:
    """Maps between native voxels and the padded 2 mm model grid centred on the brain.

    `series` maps a sequence name to a volume. All volumes share one voxel grid. A series that was not acquired stays 0.
    """

    def __init__(self, series: dict[str, np.ndarray], brain: np.ndarray, sp):
        from scipy import ndimage as ndi

        self.native = brain.shape
        self.small = tuple(max(8, int(round(s * p / SPACING))) for s, p in zip(brain.shape, sp, strict=True))
        sig = [max(0.0, (SPACING / p - 1) * 0.5) for p in sp]
        b = resize(brain.astype(np.float32), self.small) > 0.5
        idx = np.argwhere(b)
        lo, hi = idx.min(0), idx.max(0) + 1
        self.grid = tuple(int(max(g, np.ceil((h - a + 4) / 8) * 8)) for g, a, h in zip(GRID, lo, hi, strict=True))
        start = [int((a + h) // 2 - g // 2) for a, h, g in zip(lo, hi, self.grid, strict=True)]
        self.src = tuple(slice(max(s, 0), min(s + g, n)) for s, g, n in zip(start, self.grid, self.small, strict=True))
        self.dst = tuple(slice(sl.start - s, sl.stop - s) for sl, s in zip(self.src, start, strict=True))
        self.x = np.zeros((len(SERIES), *self.grid), np.float32)
        self.brain = np.zeros(self.grid, bool)
        self.brain[self.dst] = b[self.src]
        for i, name in enumerate(SERIES):
            if name in series:
                v = series[name] * brain
                low = resize(ndi.gaussian_filter(v, sig) if max(sig) > 0 else v, self.small)
                self.x[(i, *self.dst)] = normalise(low, b)[self.src]

    def back(self, a: np.ndarray) -> np.ndarray:
        full = np.zeros(self.small, np.float32)
        full[self.src] = a[self.dst]
        return resize(full, self.native)


def input_features(x: np.ndarray) -> np.ndarray:
    """Intensity, sharpness and shape summary of a scan on the model grid."""
    m = x != 0
    if m.sum() < 1000:  # a constant scan has nothing left after normalisation
        return np.zeros(26)

    def change(ax, lag):
        a, b = np.moveaxis(x, ax, 0)[lag:], np.moveaxis(x, ax, 0)[:-lag]
        k = (a != 0) & (b != 0)
        return np.abs(a[k] - b[k]).mean() + 1e-3 if k.any() else 1e-3

    v = x[m]
    out = [m.sum() * SPACING**3 / 1000, *np.percentile(v, [2, 10, 90, 98])]  # the median is always 0 after normalisation
    for ax in range(3):
        near, mid, far = (change(ax, n) for n in (1, 2, 5))
        out += [np.log(near), np.log(near / far), np.log(mid / far)]  # the ratios show blur and noise whatever the contrast
        where = np.argwhere(m)[:, ax]
        part = np.clip((where - where.min()) * 5 // max(np.ptp(where) + 1, 1), 0, 4)
        out += [(part == t).mean() for t in (0, 1, 3, 4)] if ax else [(part == 0).mean() + (part == 4).mean()]
        if ax:
            out += [v[part <= 1].mean() - v[part >= 3].mean()]
    lo, hi = v[v < 0], v[v > 0]
    return np.array([*out, np.log(len(hi) and hi.mean() / max(-lo.mean(), 1e-3)) if len(lo) and len(hi) else 0.0], float)


def input_distance(f: np.ndarray, s: dict) -> float:
    z = (f - np.array(s["mean"])) / np.array(s["scale"])  # without scaling, brain volume drowns out every other feature
    return float(np.sqrt(max(z @ np.array(s["precision"]) @ z, 0)))


def ood(x: np.ndarray) -> dict:
    """Checks the first series the scan has, against training scans of the same kind."""
    stats = registry().get("input_stats") or {}
    k = next((i for i, n in enumerate(SERIES) if n in stats and x[i].any()), None)
    if k is None:
        return {"checked": False}
    s = stats[SERIES[k]]
    dist = input_distance(input_features(x[k]), s)
    return {"checked": True, "distance": round(dist, 2), "threshold": s["threshold"], "series": SERIES[k], "out_of_distribution": dist > s["threshold"]}


def _run(net, x: torch.Tensor) -> np.ndarray:
    return sliding(net, x)[1:].numpy()


def mirrored(net, x: torch.Tensor) -> np.ndarray:
    """The mean answer for the scan and its mirror image. Both networks were trained on mirrored scans too."""
    return (_run(net, x) + _run(net, x.flip(1))[:, ::-1]) / 2


def second_model(series) -> str:
    """The nnU-Net, or our own second network when a series is missing or the nnU-Net cannot be loaded."""
    if all(k in series for k in nnunet.INPUTS):
        try:
            load(SECOND)
            return SECOND
        except ModelUnavailable:
            pass
    return SPARE


def predict(series: dict[str, np.ndarray], brain: np.ndarray, sp, second_opinion=True, thorough=False) -> dict:
    """`thorough` is the second look: each network reads the scan twice, and the outline is the mean of all answers.

    `lesion` is the tumour without its swelling. `enhancing` is the part of it that is bright after contrast."""
    fr = Frame(series, brain, sp)
    net, other, alt = load(PRIMARY), second_model(series) if second_opinion else None, None
    with _gpu, torch.inference_mode():
        x = torch.from_numpy(fr.x)
        base = mirrored(net, x) if thorough else _run(net, x)
        for m in net.modules():
            if isinstance(m, torch.nn.Dropout3d):
                m.train()
        try:
            mc = np.stack([_run(net, x)[1:].sum(0) for _ in range(settings().mc_passes)])
        finally:
            net.eval()
        if other == SECOND:
            alt = nnunet.predict(load(SECOND), series, brain, sp, mirror=thorough)
        elif other:
            alt = np.stack([fr.back(p) for p in (mirrored if thorough else _run)(load(other), x)])
    base = np.stack([fr.back(p) for p in base])  # both answers are compared on the scan's own voxels
    res = {"ood": ood(fr.x), "std": fr.back(mc.std(0)), "frame": fr, "second_name": other}
    if alt is not None:
        res["second"] = alt.sum(0)  # tumour plus swelling
        a, b = base.sum(0) > .5, res["second"] > .5
        tot = int(a.sum() + b.sum())
        res["agreement_dice"] = round(float(2 * (a & b).sum() / tot), 3) if tot else 1.0
        if thorough:
            base = (base + alt) / 2
    return res | {"edema": base[0], "lesion": base[1] + base[2], "enhancing": base[2]}


def attention_map(fr: Frame, lesion_prob: np.ndarray, limit: int = 6) -> np.ndarray | None:
    """HiResCAM for the summed tumour logits at the second decoder stage (4 mm grid), merged over the windows that hold lesions.

    Plain Grad-CAM averages gradients over a window, which here put the heat outside the lesions (see test_models.py).
    """
    small = np.zeros(fr.grid, np.float32)
    small[fr.dst] = resize(lesion_prob, fr.small)[fr.src]
    x = torch.from_numpy(fr.x)
    cand = sorted(((float((small[s] > .5).sum()), i, s) for i, s in enumerate(windows(fr.grid))), reverse=True)
    net, out, keep = load(PRIMARY), np.zeros(fr.grid, np.float32), {}
    covered = np.zeros(fr.grid, bool)
    h = net.dec[1].register_forward_hook(lambda _m, _i, o: (o.retain_grad(), keep.update(a=o))[0])
    try:
        with _gpu, torch.enable_grad():
            for n, _, s in cand:
                if n == 0 or limit == 0 or not ((small[s] > .5) & ~covered[s]).any():
                    continue
                limit -= 1
                covered[s] = True
                y = net(x[(slice(None), *s)][None].to(device()).requires_grad_(True))
                p = y.softmax(1)
                sel = p[:, 2:].sum(1) > .5
                if not sel.any():
                    continue
                y[:, 2:].sum(1)[sel].sum().backward()
                a = keep["a"]
                cam = F.relu((a.grad * a).sum(1, keepdim=True))
                cam = F.interpolate(cam, y.shape[2:], mode="trilinear", align_corners=False)[0, 0].detach().cpu().numpy()
                net.zero_grad(set_to_none=True)
                if cam.max() > 0:
                    out[s] = np.maximum(out[s], cam / cam.max())
    finally:
        h.remove()
    return fr.back(out) if out.max() > 0 else None


def picture_distance(net: UNet2D, x: torch.Tensor) -> float:
    """How far a picture is from the training pictures, as the network's deepest layer sees them. 1 is the limit."""
    s = registry()[PICTURE]["input_stats"]
    z = (net.summary(x)[0].float().cpu().numpy() - np.array(s["mean"])) / np.array(s["scale"])
    part = np.array(s["axes"]) @ z
    rest = float(((z - part @ np.array(s["axes"])) ** 2).mean() / s["rest"])
    return max(float(np.sqrt((part**2 / np.array(s["var"])).mean())) / s["limit"], rest / s["rest_limit"])


def predict_picture(v: np.ndarray, passes: int = 5) -> dict:
    """Tumour outline on one flat picture. The spread comes from passes with dropout on, half of them mirrored."""
    net = load(PICTURE)
    fr = Frame2D(v)
    x = torch.from_numpy(fr.x)[None, None].to(device())
    with _gpu, torch.inference_mode():
        far = picture_distance(net, x)
        p = ((net(x).sigmoid() + net(x.flip(-1)).sigmoid().flip(-1)) / 2)[0].cpu().numpy()
        torch.manual_seed(0)
        drops = [m for m in net.modules() if isinstance(m, torch.nn.Dropout2d)]
        try:
            for m in drops:
                m.train()
            runs = [(net(x.flip(-1)).sigmoid().flip(-1) if k % 2 else net(x).sigmoid())[0].cpu().numpy() for k in range(passes)]
        finally:
            for m in drops:
                m.eval()
    return {"lesion": fr.back(p) * fr.head, "std": fr.back(np.std(runs, 0)), "head": fr.head, "ood": {"checked": True, "distance": round(far, 2), "threshold": 1.0, "out_of_distribution": far > 1}}
