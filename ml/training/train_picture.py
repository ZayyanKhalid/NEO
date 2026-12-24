"""Train the network for single pictures. Usage: python -m ml.training.train_picture ml/configs/picture.json

Validation patients choose the checkpoint. Test patients are never opened here.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from scipy import ndimage as ndi
from torch.nn import functional as F
from torch.utils.data import DataLoader, Dataset

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from inference.picture import SIZE, UNet2D  # noqa: E402

DATA = ROOT.parent / "tumour-data" / "picture-grid"
MIX = {"cheng": .5, "slices": .22, "brisc_tumor": .06, "brisc_no_tumor": .22}


def group(m):
    return m["source"] if m["source"] != "brisc" else "brisc_no_tumor" if m["kind"] == "no_tumor" else "brisc_tumor"


class Pictures(Dataset):
    """Pictures from the web differ in size, turn, brightness, sharpness and compression, so each one is changed at random."""

    def __init__(self, data, n, seed):
        self.data, self.n, self.seed, self.x = Path(data), n, seed, None
        rows = json.loads((self.data / "manifest.json").read_text())
        self.pool = {g: {} for g in MIX}
        for i, m in enumerate(rows):
            if m["split"] == "train":
                self.pool[group(m)].setdefault(m["patient"], []).append(i)
        self.pool = {g: list(p.values()) for g, p in self.pool.items()}

    def __len__(self):
        return self.n

    def __getitem__(self, k):
        if self.x is None:
            self.x, self.y = np.load(self.data / "x.npy", mmap_mode="r"), np.load(self.data / "y.npy", mmap_mode="r")
        rng = np.random.default_rng([self.seed, k])
        p = self.pool[rng.choice(list(MIX), p=list(MIX.values()))]
        who = p[rng.integers(len(p))]  # every patient counts the same, however many pictures they have
        i = who[rng.integers(len(who))]
        x, y = np.array(self.x[i], np.float32), np.array(self.y[i], np.float32)
        a, s = np.deg2rad(rng.normal(0, 12)), rng.uniform(.8, 1.35)
        m = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]) * [[s], [s * rng.uniform(.88, 1.12)]]
        off = SIZE / 2 - m @ np.full(2, SIZE / 2) + rng.uniform(-14, 14, 2)
        x = ndi.affine_transform(x, m, off, order=1, cval=-2)
        y = ndi.affine_transform(y, m, off, order=1) > .5
        if rng.random() < .5:
            x, y = x[:, ::-1], y[:, ::-1]
        if rng.random() < .1:
            x, y = x[::-1], y[::-1]
        head = x > -1.99
        if rng.random() < .3:
            x = ndi.gaussian_filter(x, rng.uniform(.4, 1.4))
        if rng.random() < .6:  # contrast curve
            lo, hi = x[head].min(), x[head].max()
            x = ((x - lo) / max(hi - lo, 1e-3)).clip(0, 1) ** np.exp(rng.normal(0, .3)) * (hi - lo) + lo
        if rng.random() < .3:
            x = x + ndi.gaussian_filter(rng.normal(0, 1, x.shape), rng.choice([0, 0, 1])) * rng.uniform(.05, .3)
        v = x[head]
        x = np.where(head, (x - v.mean()) / max(v.std(), 1e-3), -2)
        return torch.from_numpy(np.ascontiguousarray(x, np.float32))[None], torch.from_numpy(np.ascontiguousarray(y, np.float32))


def loss_fn(logits, y):
    p = logits.sigmoid()
    bce = F.binary_cross_entropy_with_logits(logits, y, pos_weight=torch.tensor(2.0, device=y.device))
    has = y.flatten(1).any(1)
    d = 1 - (2 * (p * y).sum((1, 2)) + 1) / ((p + y).sum((1, 2)) + 1)
    return bce + d[has].mean() + .5 * p[~has].mean() * 10 if has.any() and (~has).any() else bce + d[has].mean() if has.any() else bce


def predict(net, x, batch=32):
    """Average over the picture and its mirror image, as the app does."""
    dev = next(net.parameters()).device
    out = []
    with torch.inference_mode():
        for i in range(0, len(x), batch):
            t = torch.from_numpy(np.asarray(x[i:i + batch], np.float32))[:, None].to(dev)
            out.append(((net(t).sigmoid() + net(t.flip(-1)).sigmoid().flip(-1)) / 2).cpu().numpy())
    return np.concatenate(out)


def dice(p, t):
    return 2 * (p & t).sum((1, 2)) / np.maximum(p.sum((1, 2)) + t.sum((1, 2)), 1)


def by_patient(v, who):
    return float(np.mean([np.mean(v[who == w]) for w in np.unique(who)]))


def main(path):
    cfg = json.loads(Path(path).read_text())
    data = Path(cfg.get("data", DATA))
    torch.manual_seed(cfg["seed"])
    dev = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    net = UNet2D().to(dev)
    print("parameters", sum(p.numel() for p in net.parameters()), flush=True)
    rows = json.loads((data / "manifest.json").read_text())
    val = [i for i, m in enumerate(rows) if m["split"] == "val"]
    vx, vy = np.load(data / "x.npy", mmap_mode="r")[val], np.load(data / "y.npy", mmap_mode="r")[val]
    who, src = np.array([rows[i]["patient"] for i in val]), np.array([group(rows[i]) for i in val])
    full = vy.any((1, 2))
    dl = DataLoader(Pictures(data, cfg["steps"] * cfg["batch"], cfg["seed"]), batch_size=cfg["batch"], num_workers=cfg["workers"], persistent_workers=True)
    opt = torch.optim.AdamW(net.parameters(), cfg["lr"], weight_decay=1e-3)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, cfg["lr"], cfg["steps"], pct_start=.1)
    out = Path(cfg.get("out", ROOT / "ml" / "checkpoints"))
    log, best, t0, run = [], -1.0, time.time(), []
    for step, (x, y) in enumerate(dl, 1):
        net.train()
        loss = loss_fn(net(x.to(dev)), y.to(dev))
        opt.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
        opt.step()
        sched.step()
        if step % 25 == 0:
            run.append(loss.item())
            if not np.isfinite(run[-1]):
                raise SystemExit("The loss is no longer a number.")
        if step % 100 == 0:
            print(f"picture {step}/{cfg['steps']} loss {np.mean(run[-4:]):.3f} {time.time() - t0:.0f}s", flush=True)
        if step % cfg["validate_every"] == 0 or step == cfg["steps"]:
            net.eval()
            p = predict(net, vx) > .5
            d = dice(p, vy)
            r = {s: round(by_patient(d[k], who[k]), 3) for s in ("cheng", "slices") if (k := full & (src == s)).any()}
            r["no_tumor_marked"] = round(float((p[~full].mean((1, 2)) > .002).mean()), 3)
            log.append({"step": step, "loss": round(float(np.mean(run[-8:])), 4), "val": r})
            print("VAL", log[-1], flush=True)
            state = {k: v.cpu() for k, v in net.state_dict().items()}
            score = r["cheng"] * .7 + r["slices"] * .3 - .3 * r["no_tumor_marked"]
            if score > best:
                best = score
                torch.save(state, out / "picture_unet2d.pt")
    (out / "picture_unet2d.trainlog.json").write_text(json.dumps({"config": cfg, "device": dev, "seconds": round(time.time() - t0), "best_val_score": round(best, 4), "log": log}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
