"""How the app behaves with its second opinion: early stops, and what the mean of both outlines would score.

python -m ml.evaluation.second_opinion lumiere ../tumour-data/lumiere
python -m ml.evaluation.second_opinion test ../tumour-data/download/Task01_BrainTumour.tar

The nnU-Net may have learned from patients in `test`, so only `lumiere` gives a fair picture of its outlines. The outlines there were made by software.
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from agents.nodes import doubtful  # noqa: E402
from app.models import Lesion  # noqa: E402
from imaging.geometry import brain_mask, measure  # noqa: E402
from inference import engine  # noqa: E402
from ml.evaluation.compare_lumiere import dice, scan  # noqa: E402


def lumiere(data):
    pick = json.loads((Path(data) / "picked.json").read_text())
    todo = [(p, w, "before surgery") for p, w in pick["before_surgery"]] + [(p, w, "after surgery") for p, a, _, b, _ in pick["pairs"] for w in (a, b)]

    def get(t):
        s, lab, aff = scan(Path(data) / "scans" / t[0] / t[1])
        sp = np.linalg.norm(aff[:3, :3], axis=0)
        return {"id": f"{t[0]} {t[1]}", "group": t[2]}, s, brain_mask(s["T1CE"], sp)[0], aff, lab > 0, lab == 2
    return todo, get


def test(tar):
    from ml.preprocessing.tumour import index, load
    from ml.training.train_tumour import DATA

    _, ch, codes, cases = index(tar)
    ids = json.loads((DATA / "manifest.json").read_text())["split"]["test"]

    def get(c):
        s, b, y, aff = load(tar, *cases[c], ch, codes)
        return {"id": c, "group": "test"}, s, b, aff, y > 0, y == 3
    return ids, get


def parts(r, b):
    core = (r["lesion"] > .5) & b
    return core | ((r["edema"] > .5) & b), core & (r["enhancing"] * 2 > r["lesion"])


def unsure(r, s, b, aff):
    """The same rules as backend/agents: the networks disagree, or the largest area is doubtful."""
    _, items = measure((r["lesion"] > .5) & b, s["T1CE"], b, aff, r["lesion"], r["std"], r["second"] > .5)
    big = max(items, key=lambda x: x["volume_ml"], default=None)
    return bool(r["agreement_dice"] < engine.AGREE or (big and doubtful(Lesion(uncertainty=big["uncertainty"]))))


def main(kind, path):
    todo, get = {"lumiere": lumiere, "test": test}[kind](path)
    rows, t = [], time.time()
    with ThreadPoolExecutor(2) as ex:
        waiting = [ex.submit(get, x) for x in todo[:3]]
        for i in range(len(todo)):
            row, s, b, aff, whole, enh = waiting.pop(0).result()
            if i + 3 < len(todo):
                waiting.append(ex.submit(get, todo[i + 3]))
            sp, t1 = np.linalg.norm(aff[:3, :3], axis=0), time.time()
            r = engine.predict(s, b, sp)
            row |= {"second": r["second_name"], "agreement": r["agreement_dice"], "unusual": bool(r["ood"]["out_of_distribution"]), "seconds": round(time.time() - t1, 1)}
            w, e = parts(r, b)
            row["main"] = [dice(w, whole), dice(e, enh)]
            row["second_look"] = unsure(r, s, b, aff)
            if row["second_look"]:
                r = engine.predict(s, b, sp, thorough=True)
                w, e = parts(r, b)
                row["agreement_again"] = r["agreement_dice"]
            row["app"] = [dice(w, whole), dice(e, enh)]
            row["stops"] = row["unusual"] or (row["second_look"] and unsure(r, s, b, aff))
            rows.append(row)
            print(len(rows), round(time.time() - t), row, flush=True)
    out = {"what": __doc__.strip().split("\n")[0], "groups": {}, "rows": rows}
    for g in dict.fromkeys(r["group"] for r in rows):
        q = [r for r in rows if r["group"] == g]
        m = lambda k, i, q=q: round(float(np.mean([r[k][i] for r in q if r[k][i] is not None])), 4)  # noqa: E731
        out["groups"][g] = {"scans": len(q), "second_look": sum(r["second_look"] for r in q), "stops": sum(r["stops"] for r in q), "unusual": sum(r["unusual"] for r in q),
                            "whole": {k: m(k, 0) for k in ("main", "app")}, "enhancing": {k: m(k, 1) for k in ("main", "app")},
                            "seconds_median": float(np.median([r["seconds"] for r in q]))}
    (ROOT / "ml" / "evaluation" / f"results_second_opinion_{kind}.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out["groups"], indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
