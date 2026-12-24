"""Tumour outline on one flat picture (PNG or JPEG). A picture has no scale, so nothing here is measured in millimetres."""
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from imaging.geometry import head_mask

SIZE = 256


class Block(nn.Module):
    def __init__(self, i, o, drop=0.0):
        super().__init__()
        self.net = nn.Sequential(nn.Conv2d(i, o, 3, padding=1, bias=False), nn.GroupNorm(8, o), nn.LeakyReLU(0.01), nn.Dropout2d(drop),
                                 nn.Conv2d(o, o, 3, padding=1, bias=False), nn.GroupNorm(8, o))
        self.skip = nn.Conv2d(i, o, 1)

    def forward(self, x):
        return F.leaky_relu(self.net(x) + self.skip(x), 0.01)


class UNet2D(nn.Module):
    def __init__(self, channels=(24, 48, 96, 160, 224, 256)):
        super().__init__()
        c = list(channels)
        self.enc = nn.ModuleList([Block(1 if i == 0 else c[i - 1], c[i], .1 if i >= 3 else 0) for i in range(len(c))])
        self.dec = nn.ModuleList([Block(c[i] + c[i + 1], c[i], .1 if i >= 3 else 0) for i in range(len(c) - 1)])
        self.head = nn.Conv2d(c[0], 1, 1)

    def encode(self, x):
        skips = []
        for i, e in enumerate(self.enc):
            x = e(x if i == 0 else F.max_pool2d(x, 2))
            skips.append(x)
        return skips

    def forward(self, x):
        *skips, x = self.encode(x)
        for i in reversed(range(len(self.dec))):
            x = self.dec[i](torch.cat([skips[i], F.interpolate(x, scale_factor=2, mode="nearest")], 1))
        return self.head(x)[:, 0]

    def summary(self, x):
        """What the deepest layer saw, used to notice pictures that are not like the training pictures."""
        z = self.encode(x)[-1]
        return torch.cat([z.mean((2, 3)), z.amax((2, 3))], 1)


class Frame2D:
    """Cuts a picture to the head, makes it square, and maps results back to the original pixels."""

    def __init__(self, v: np.ndarray):
        v = np.asarray(v, np.float32)
        self.native, self.head = v.shape, head_mask(v)
        if self.head.mean() < .02:
            raise ValueError("No head was found in the picture.")
        r, c = np.nonzero(self.head)
        side = int(np.ceil(max(np.ptp(r), np.ptp(c)) * 1.06)) + 1
        self.start = [int((a.min() + a.max() + 1) // 2 - side // 2) for a in (r, c)]
        self.side = side
        self.x = normalise(self.fit(np.where(self.head, v, v[self.head].min())), self.fit(self.head.astype(np.float32)) > .5)

    def _cut(self):
        src = tuple(slice(max(s, 0), min(s + self.side, n)) for s, n in zip(self.start, self.native, strict=True))
        return src, tuple(slice(q.start - s, q.stop - s) for q, s in zip(src, self.start, strict=True))

    def fit(self, a):
        src, dst = self._cut()
        full = np.zeros((self.side, self.side), np.float32)
        full[dst] = a[src]
        return resize2(full, (SIZE, SIZE))

    def back(self, a):
        src, dst = self._cut()
        out = np.zeros(self.native, np.float32)
        out[src] = resize2(a, (self.side, self.side))[dst]
        return out


def resize2(a, shape):
    t = torch.from_numpy(np.ascontiguousarray(a, np.float32))[None, None]
    small = shape[0] < a.shape[0]
    return F.interpolate(t, shape, mode="bilinear", align_corners=False, antialias=small)[0, 0].numpy()


def normalise(v, m):
    """Zero is the average brightness of the head. Background is set to the lowest value."""
    lo, hi = np.percentile(v[m], [1, 99.5])
    v = np.clip((v - lo) / max(hi - lo, 1e-6), 0, 1)
    return np.where(m, (v - v[m].mean()) / max(float(v[m].std()), 1e-3), -2.0).astype(np.float32)
