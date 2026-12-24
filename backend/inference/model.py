"""Compact 3D segmentation networks for brain tumour MRI (research demonstration)."""
from itertools import product

import torch
from torch import nn
from torch.nn import functional as F


class Block(nn.Module):
    def __init__(self, i, o, drop=0.0, residual=False):
        super().__init__()
        self.net = nn.Sequential(nn.Conv3d(i, o, 3, padding=1, bias=False), nn.InstanceNorm3d(o, affine=True), nn.LeakyReLU(0.01),
                                 nn.Dropout3d(drop), nn.Conv3d(o, o, 3, padding=1, bias=False), nn.InstanceNorm3d(o, affine=True))
        self.skip = nn.Conv3d(i, o, 1) if residual else None

    def forward(self, x):
        y = self.net(x)
        return F.leaky_relu(y + self.skip(x) if self.skip else y, 0.01)


class Gate(nn.Module):
    """Additive attention gate (Attention U-Net)."""

    def __init__(self, c):
        super().__init__()
        self.a, self.b, self.p = nn.Conv3d(c, c // 2, 1), nn.Conv3d(c, c // 2, 1), nn.Conv3d(c // 2, 1, 1)

    def forward(self, skip, g):
        return skip * torch.sigmoid(self.p(F.relu(self.a(skip) + self.b(g))))


class UNet3D(nn.Module):
    def __init__(self, channels=(16, 32, 64, 96), classes=4, drop=0.1, attention=False, residual=False, inputs=4):
        super().__init__()
        c = list(channels)
        self.enc = nn.ModuleList([Block(inputs if i == 0 else c[i - 1], c[i], drop if i >= 2 else 0, residual) for i in range(len(c))])
        self.red = nn.ModuleList([nn.Conv3d(c[i + 1], c[i], 1) for i in range(len(c) - 1)])
        self.gates = nn.ModuleList([Gate(c[i]) for i in range(len(c) - 1)]) if attention else None
        self.dec = nn.ModuleList([Block(2 * c[i], c[i], drop if i >= 1 else 0, residual) for i in range(len(c) - 1)])
        self.head = nn.Conv3d(c[0], classes, 1)

    def forward(self, x):
        skips = []
        for i, e in enumerate(self.enc):
            x = e(x if i == 0 else F.max_pool3d(x, 2))
            skips.append(x)
        for i in reversed(range(len(self.dec))):
            g = F.interpolate(self.red[i](x), scale_factor=2, mode="nearest")
            s = self.gates[i](skips[i], g) if self.gates else skips[i]
            x = self.dec[i](torch.cat([s, g], 1))
        return self.head(x)


ARCH = {
    "unet3d": dict(channels=(16, 32, 64, 128)),
    "attn_res_unet3d": dict(channels=(12, 24, 48, 96), attention=True, residual=True),
}


def build(arch: str) -> UNet3D:
    return UNet3D(**ARCH[arch])


WINDOW = 64


def windows(shape, stride=32):
    """Overlapping window origins that cover the whole volume."""
    axes = [sorted({*range(0, g - WINDOW, stride), g - WINDOW}) for g in shape]
    return [tuple(slice(i, i + WINDOW) for i in o) for o in product(*axes)]


def sliding(net, x: torch.Tensor, batch: int = 4) -> torch.Tensor:
    """Softmax probabilities for a (series, D, H, W) volume, computed on the same window size used in training.

    Instance normalisation makes these networks sensitive to how much empty background a window holds:
    whole-volume inference produced large false-positive edema regions, so it must not be used.
    """
    dev = next(net.parameters()).device
    k = torch.hann_window(WINDOW + 2, periodic=False)[1:-1]
    w3 = k[:, None, None] * k[None, :, None] * k[None, None] + 1e-3
    out, wt = torch.zeros(net.head.out_channels, *x.shape[1:]), torch.zeros(x.shape[1:])
    seen = (x != 0).any(0)
    todo = [s for s in windows(x.shape[1:]) if seen[s].sum() > 500]
    for i in range(0, len(todo), batch):
        part = todo[i:i + batch]
        p = net(torch.stack([x[(slice(None), *s)] for s in part]).to(dev)).softmax(1).float().cpu()
        for s, q in zip(part, p, strict=True):
            out[(slice(None), *s)] += q * w3
            wt[s] += w3
    out /= wt.clamp_min(1e-9)
    out[0][wt == 0] = 1
    return out
