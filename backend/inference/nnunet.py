"""The second opinion: a published nnU-Net for gliomas (BAMF Health, Zenodo 11582627, CC BY 4.0), one of its five models.

The network and its preparation steps are rebuilt here from the published plan, so NEO needs no extra package. `ml/evaluation/check_nnunet.py`
compares this with the official nnU-Net code. It needs all four MRI series. It learned from BraTS 2021, not from our training set.
"""
from itertools import product

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

FEATURES, STRIDES = (32, 64, 128, 256, 320, 320), ((1, 1, 1), (2, 2, 2), (2, 2, 2), (2, 2, 2), (2, 2, 2), (2, 2, 1))
PATCH, INPUTS = (128, 160, 112), ("T1", "T1CE", "T2", "FLAIR")  # both in the order the network learned: up, back, left
# Its labels. The published dataset.json names 1 "edema" and 2 "nonenhancing", but the network answers the other way round, as BraTS does:
# on our demo scans label 2 matches the experts' swelling and label 1 the non-enhancing tumour (test_models.py). 3 was never used.
SWELLING, OTHER, ENHANCING = 2, 1, 4


class Conv(nn.Module):
    def __init__(self, i, o, stride=(1, 1, 1)):
        super().__init__()
        self.conv, self.norm = nn.Conv3d(i, o, 3, stride, 1), nn.InstanceNorm3d(o, 1e-5, affine=True)

    def forward(self, x):
        return F.leaky_relu(self.norm(self.conv(x)), 0.01)


class Pair(nn.Module):
    def __init__(self, i, o, stride=(1, 1, 1)):
        super().__init__()
        self.convs = nn.Sequential(Conv(i, o, stride), Conv(o, o))

    def forward(self, x):
        return self.convs(x)


class NNUNet(nn.Module):
    def __init__(self, inputs=4, classes=5):
        super().__init__()
        f = FEATURES
        self.encoder, self.decoder = nn.Module(), nn.Module()
        self.encoder.stages = nn.ModuleList([nn.Sequential(Pair(inputs if i == 0 else f[i - 1], f[i], s)) for i, s in enumerate(STRIDES)])
        up = [(f[i], f[i - 1], STRIDES[i]) for i in range(len(f) - 1, 0, -1)]
        self.decoder.transpconvs = nn.ModuleList([nn.ConvTranspose3d(a, b, s, s) for a, b, s in up])
        self.decoder.stages = nn.ModuleList([Pair(2 * b, b) for _, b, _ in up])
        self.decoder.seg_layers = nn.ModuleList([nn.Conv3d(up[-1][1], classes, 1)])  # only the full-size answer is used

    def forward(self, x):
        skips = []
        for s in self.encoder.stages:
            x = s(x)
            skips.append(x)
        skips.pop()
        for t, s in zip(self.decoder.transpconvs, self.decoder.stages, strict=True):
            x = s(torch.cat([t(x), skips.pop()], 1))
        return self.decoder.seg_layers[0](x)


def shrink(weights: dict) -> dict:
    """Keeps only what is needed: no duplicates, no training-only answers, half precision."""
    out = {k: v.half() for k, v in weights.items() if "all_modules" not in k and not k.startswith("decoder.encoder") and not k.startswith("decoder.seg_layers")}
    return out | {f"decoder.seg_layers.0.{n}": weights[f"decoder.seg_layers.4.{n}"].half() for n in ("weight", "bias")}


def _resize(a: np.ndarray, shape) -> torch.Tensor:
    return F.interpolate(torch.from_numpy(np.ascontiguousarray(a, np.float32))[None], tuple(shape), mode="trilinear", align_corners=False)[0]


def prepare(series: dict[str, np.ndarray], brain: np.ndarray, sp):
    """Crop to the brain, z-score inside it, then go to 1 mm. Volumes run right, front, up; the network wants up, back, left."""
    idx = np.argwhere(brain)
    box = tuple(slice(a, b + 1) for a, b in zip(idx.min(0), idx.max(0), strict=True))
    turn = lambda v: v[box][::-1, ::-1].transpose(2, 1, 0)  # noqa: E731
    m, x = turn(brain), []
    for k in INPUTS:
        v = turn(series[k]).astype(np.float32)
        x.append(np.where(m, (v - v[m].mean()) / max(float(v[m].std()), 1e-8), 0))
    size = [max(1, round(n * float(s))) for n, s in zip(m.shape, np.asarray(sp)[::-1], strict=True)]
    return _resize(np.stack(x), size), box


def windows(shape):
    axes = []
    for n, p in zip(shape, PATCH, strict=True):
        k = int(np.ceil((n - p) / (p / 2))) + 1
        axes.append([round((n - p) / max(k - 1, 1) * i) for i in range(k)])
    return [tuple(slice(o, o + p) for o, p in zip(at, PATCH, strict=True)) for at in product(*axes)]


def run(net, x: torch.Tensor, mirror: bool = False) -> torch.Tensor:
    """Mean answer of overlapping windows, weighted towards their centres."""
    dev = next(net.parameters()).device
    pad = [max(p - n, 0) for n, p in zip(x.shape[1:], PATCH, strict=True)]
    full = F.pad(x, [v for p in pad[::-1] for v in (p // 2, p - p // 2)])
    g = [torch.exp(-.5 * ((torch.arange(p) - p // 2) / (p / 8)) ** 2) for p in PATCH]
    w = (g[0][:, None, None] * g[1][None, :, None] * g[2][None, None]).clamp_min(1e-4)
    out, wt = torch.zeros(5, *full.shape[1:]), torch.zeros(full.shape[1:])
    for s in windows(full.shape[1:]):
        part = full[(slice(None), *s)][None].to(dev)
        y = net(part)
        if mirror:
            y = (y + net(part.flip(-1)).flip(-1)) / 2
        out[(slice(None), *s)] += y[0].float().cpu() * w
        wt[s] += w
    out /= wt
    return out[(slice(None), *(slice(p // 2, p // 2 + n) for p, n in zip(pad, x.shape[1:], strict=True)))]


def predict(net, series, brain, sp, mirror: bool = False) -> np.ndarray:
    """Probabilities on the scan's own voxels: swelling, other tumour, enhancing tumour."""
    x, box = prepare(series, brain, sp)
    small = [s.stop - s.start for s in box]
    p = _resize(run(net, x, mirror).numpy(), small[::-1]).softmax(0).numpy()[[SWELLING, OTHER, ENHANCING]]
    out = np.zeros((3, *brain.shape), np.float32)
    out[(slice(None), *box)] = p.transpose(0, 3, 2, 1)[:, ::-1, ::-1]
    return out * brain
