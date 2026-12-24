"""Collects the LUMIERE comparison into ml/evaluation/results_lumiere.json: python -m ml.evaluation.summarise_lumiere ../tumour-data/lumiere"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
data = Path(sys.argv[1])
rows = [json.loads(f.read_text()) for f in sorted((data / "results").glob("*.json"))]
pick = json.loads((data / "picked.json").read_text())
out = {"reference": "HD-GLIO outlines supplied with LUMIERE. Made by software, not by experts, so these are agreement scores", "selection": pick["rule"], "groups": {}, "pairs": [], "rows": rows}
for when in ("before surgery", "after surgery"):
    rs = [r for r in rows if r["when"] == when]
    g = {"scans": len(rs), "networks_disagree": sum(r["agreement"] < .6 for r in rs)}
    for k in ("whole", "enhancing"):
        for n in ("neo", "nnunet"):
            v = [r[k][n] for r in rs if r[k]["neo"] is not None and r[k]["nnunet"] is not None]
            g[f"{k}_{n}"] = {"mean": round(float(np.mean(v)), 4), "median": round(float(np.median(v)), 4), "scans": len(v)}
        g[f"{k}_nnunet_higher"] = sum(r[k]["nnunet"] > r[k]["neo"] for r in rs if r[k]["neo"] is not None and r[k]["nnunet"] is not None)
    out["groups"][when] = g
by = {(r["patient"], r["date"]): r for r in rows}
for p, a, _, b, rating in pick["pairs"]:
    x, y = by[p, a]["enhancing"]["ml"], by[p, b]["enhancing"]["ml"]
    out["pairs"].append({"patient": p, "dates": [a, b], "expert_rating": rating, **{n: [x[n], y[n]] for n in ("neo", "nnunet", "hd_glio")}})
(HERE / "results_lumiere.json").write_text(json.dumps(out, indent=1))
print(json.dumps({**out, "rows": len(rows)}, indent=1))
