"""How the rule for 'the two models disagree' was chosen, on the 30 validation patients. Writes results_agreement_rule.json.

python -m ml.evaluation.agreement_rule   (the scans must be in ../tumour-data)
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

R = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(R), str(R / "backend")]
import numpy as np
import torch

from imaging.geometry import measure
from inference import engine, nnunet
from ml.preprocessing.tumour import index, load
from ml.training.train_tumour import DATA

tar = str(R.parent / "tumour-data/download/Task01_BrainTumour.tar")
_, ch, codes, cases = index(tar)
split = json.loads((DATA / "manifest.json").read_text())["split"]
ids = split["val"]
print({k: len(v) for k, v in split.items()}, flush=True)
def d(p, t):
    return round(float(2 * (p & t).sum() / max(p.sum() + t.sum(), 1)), 3) if (p.sum() + t.sum()) else None
net, spare, rows, t0 = engine.load(engine.SECOND), engine.load(engine.SPARE), [], time.time()
with ThreadPoolExecutor(2) as ex:
    fs = [ex.submit(load, tar, *cases[c], ch, codes) for c in ids[:3]]
    for i, c in enumerate(ids):
        s, b, y, aff = fs.pop(0).result()
        if i + 3 < len(ids):
            fs.append(ex.submit(load, tar, *cases[ids[i + 3]], ch, codes))
        sp = np.linalg.norm(aff[:3, :3], axis=0)
        r = engine.predict(s, b, sp, second_opinion=False)
        with torch.inference_mode():
            q = nnunet.predict(net, s, b, sp)
            o = np.stack([r["frame"].back(p) for p in engine._run(spare, torch.from_numpy(r["frame"].x))])
        m = np.stack([r["edema"], r["lesion"] - r["enhancing"], r["enhancing"]])
        def part(p):
            return {"core": p[1] + p[2] > .5, "whole": p.sum(0) > .5, "enh": p[2] > .5}
        mine, big_net, spare_net, expert = part(m), part(q), part(o), {"core": y >= 2, "whole": y > 0, "enh": y == 3}
        _, items = measure(mine["core"] & b, s["T1CE"], b, aff, r["lesion"], r["std"], big_net["core"])
        big = max(items, key=lambda x: x["volume_ml"], default=None)
        rows.append({"id": c, "main_expert": {k: d(mine[k], expert[k]) for k in expert}, "nn_expert": {k: d(big_net[k], expert[k]) for k in expert}, "nn_main": {k: d(big_net[k], mine[k]) for k in expert}, "old_main": {k: d(spare_net[k], mine[k]) for k in expert},
                     "enh_ml": round(float((y == 3).sum() * np.prod(sp) / 1000), 1), "unc": big and big["uncertainty"]})
        Path(__file__).with_name("results_agreement_rule.json").write_text(json.dumps(rows))
        print(len(rows), round(time.time() - t0), rows[-1], flush=True)
