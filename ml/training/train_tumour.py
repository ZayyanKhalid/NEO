"""Train a tumour segmentation network on real glioma MRI. Usage: python -m ml.training.train_tumour ml/configs/unet3d_tumour.json

Validation scans choose the checkpoint. Test scans are never opened here.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from torch.nn import functional as F
from torch.utils.data import DataLoader, Dataset

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from inference.model import WINDOW, build, sliding  # noqa: E402

DATA = ROOT.parent / "tumour-data" / "grid"
T1CE, FLAIR = 0, 1  # positions in preprocess.SERIES


def scan(data: Path, cid: str):
    return np.load(data / f"{cid}.x.npy").astype(np.float32), np.load(data / f"{cid}.y.npy")


class Patches(Dataset):
    """One random 128 mm cube per item. Series are removed at random, because a clinic rarely has all four."""

    def __init__(self, data, ids, n, seed):
        self.data, self.ids, self.n, self.seed = data, ids, n, seed

    def __len__(self):
        return self.n

    def __getitem__(self, i):
        rng = np.random.default_rng([self.seed, i])
        cid = self.ids[rng.integers(len(self.ids))]
        x, y = np.load(self.data / f"{cid}.x.npy", mmap_mode="r"), np.load(self.data / f"{cid}.y.npy")
        k = rng.random()
        pool = np.argwhere(y >= 2) if k < .5 else np.argwhere(y == 1) if k < .65 else np.zeros((0, 3), int)
        if not len(pool):
            pool = np.argwhere(np.asarray(x[:, ::2, ::2, ::2]).any(0)) * 2
        c = pool[rng.integers(len(pool))] + rng.integers(-20, 21, 3)
        lo = np.clip(c - WINDOW // 2, 0, np.array(y.shape) - WINDOW)
        sl = tuple(slice(a, a + WINDOW) for a in lo)
        x, y = np.array(x[(slice(None), *sl)], np.float32), np.array(y[sl])
        for ax in range(3):
            if rng.random() < (.5 if ax == 0 else .15):
                x, y = np.flip(x, ax + 1), np.flip(y, ax)
        inside = x != 0
        for j in range(len(x)):  # scanners differ in contrast, brightness and noise
            x[j] = x[j] * rng.uniform(.8, 1.25) + rng.uniform(-.25, .25)
            if rng.random() < .3:
                x[j] += rng.normal(0, rng.uniform(.05, .25), x[j].shape)
        x = x * inside
        drop = rng.random(len(x)) < .3
        if drop[T1CE] and drop[FLAIR]:  # the app needs at least one of these two
            drop[rng.choice([T1CE, FLAIR])] = False
        x[drop] = 0
        return torch.from_numpy(np.ascontiguousarray(x, np.float32)), torch.from_numpy(np.ascontiguousarray(y)).long()


def loss_fn(logits, y):
    ce = F.cross_entropy(logits, y, weight=torch.tensor([.5, 1., 1.5, 1.5], device=y.device))
    p, t = logits.softmax(1), F.one_hot(y, 4).permute(0, 4, 1, 2, 3).float()
    regions = [(p[:, k:].sum(1), t[:, k:].sum(1)) for k in (1, 2, 3)]  # whole tumour, tumour core, enhancing: the usual glioma regions
    d = [(2 * (a * b).sum() + 1) / ((a + b).sum() + 1) for a, b in regions]
    return ce + 1 - sum(d) / 3


def validate(net, held):
    """Mean Dice for whole tumour, core and enhancing tissue."""
    net.eval()
    out = []
    with torch.inference_mode():
        for x, y in held:
            p = sliding(net, torch.from_numpy(x)).numpy()
            lab = p.argmax(0)
            out.append([2 * ((lab >= k) & (y >= k)).sum() / max((lab >= k).sum() + (y >= k).sum(), 1) if (y >= k).any() else np.nan for k in (1, 2, 3)])
    return np.nanmean(out, 0)


def main(path):
    cfg = json.loads(Path(path).read_text())
    data = Path(cfg.get("data", DATA))
    ids = json.loads((data / "manifest.json").read_text())["split"]
    torch.manual_seed(cfg["seed"])
    dev = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    net = build(cfg["arch"]).to(dev)
    dl = DataLoader(Patches(data, ids["train"], cfg["steps"] * cfg["batch"], cfg["seed"]), batch_size=cfg["batch"], num_workers=cfg["workers"], persistent_workers=True)
    held = [scan(data, c) for c in ids["val"][:cfg["val_cases"]]]
    opt = torch.optim.AdamW(net.parameters(), cfg["lr"], weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, cfg["lr"], cfg["steps"], pct_start=.1)
    out = Path(cfg.get("out", ROOT / "ml" / "checkpoints"))
    out.mkdir(exist_ok=True)
    last = out / f"{cfg['arch']}.last.pt"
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
            print(f"{cfg['arch']} {step}/{cfg['steps']} loss {np.mean(run[-4:]):.3f} {time.time() - t0:.0f}s", flush=True)
        if step % cfg["validate_every"] == 0 or step == cfg["steps"]:
            d = validate(net, held)
            log.append({"step": step, "loss": round(float(np.mean(run[-8:])), 4), "val_dice": {k: round(float(v), 3) for k, v in zip(("whole", "core", "enhancing"), d, strict=True)}})
            print("VAL", log[-1], flush=True)
            state = {k: v.cpu() for k, v in net.state_dict().items()}
            torch.save(state, last)
            if d.mean() > best:
                best = float(d.mean())
                torch.save(state, out / f"{cfg['arch']}.pt")
    (out / f"{cfg['arch']}.trainlog.json").write_text(json.dumps({"config": cfg, "device": dev, "seconds": round(time.time() - t0), "train_scans": len(ids["train"]), "best_val_mean_dice": round(best, 4), "log": log}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
