"""Runs the two trained networks on the bundled demo scans, whose patients were kept out of training. Four scans test the software, not the accuracy: see MODEL_CARD.md."""
import numpy as np
import pytest
import torch
from scipy import ndimage as ndi

from demo.make_scans import NAMES, public
from imaging.geometry import brain_mask
from inference import engine, findings, nnunet
from ml.preprocessing.synthetic import make_case

pytestmark = pytest.mark.slow
if engine.PRIMARY not in engine.registry():
    pytest.skip("The model registry has not been built", allow_module_level=True)
SP = np.ones(3)


def dice(p, t):
    return 2 * (p & t).sum() / max(p.sum() + t.sum(), 1)


@pytest.fixture(scope="module")
def runs():
    out = {}

    def get(name):
        if name not in out:
            s, y, aff = public(name)
            b, _ = brain_mask(s["T1CE"], SP)
            out[name] = (s, y, aff, b, engine.predict(s, b, SP))
        return out[name]
    return get


@pytest.mark.parametrize("name,least", [("demo-a", .6), ("demo-b", .6), ("demo-c", .4)])  # demo-c does not enhance, a known weak spot and the hardest of the 60 test patients
def test_outlines_the_tumour(runs, name, least):
    _, y, _, b, r = runs(name)
    assert dice(r["lesion"] > .5, y >= 2) > .5 and dice((r["lesion"] > .5) | (r["edema"] > .5), y > 0) > least
    assert r["std"].shape == y.shape and not r["ood"]["out_of_distribution"]


def test_output_does_not_shift(runs):
    _, y, _, _, r = runs("demo-a")
    p, t = np.argwhere(r["lesion"] > .5).mean(0), np.argwhere(y >= 2).mean(0)
    assert np.abs(p - t).max() < 4  # mm


def test_enhancement_is_told_apart(runs):
    """One scan enhances strongly and one does not, by the experts' outline."""
    got = {}
    for n in ("demo-a", "demo-c"):
        s, _, aff, b, r = runs(n)
        core = r["lesion"] > .5
        got[n] = findings.analyse(core, core & (r["enhancing"] * 2 > r["lesion"]), r["edema"] > .5, b, aff, list(s), True)[0]["answers"]["enhancement"]["state"]
    assert got["demo-a"] == "seen" and got["demo-c"] != "seen", got


def test_second_opinion_is_the_nnunet_when_all_series_are_there(runs):
    """These patients may be in the nnU-Net's training data, so this checks orientation and scale, not accuracy."""
    _, y, _, _, r = runs("demo-a")
    assert r["second_name"] == engine.SECOND and dice(r["second"] > .5, y > 0) > .8 and r["agreement_dice"] > engine.AGREE


@pytest.mark.parametrize("name,part,least", [("demo-a", 1, .8), ("demo-a", 3, .8), ("demo-c", 2, .7)])
def test_nnunet_labels_mean_what_we_think(runs, name, part, least):
    """Its published label list has two names swapped. Expert labels: 1 swelling, 2 non-enhancing tumour, 3 enhancing tumour."""
    s, y, _, b, _ = runs(name)
    with torch.inference_mode():
        q = nnunet.predict(engine.load(engine.SECOND), s, b, SP)
    assert dice(q[part - 1] > .5, y == part) > least


def test_our_second_network_takes_over_when_a_series_or_the_nnunet_is_missing(runs, monkeypatch):
    s, _, _, b, _ = runs("demo-a")
    r = engine.predict({k: s[k] for k in ("T1CE", "FLAIR")}, b, SP)
    assert r["second_name"] == engine.SPARE and r["agreement_dice"] > .5
    real = engine.load

    def load(name):
        if name == engine.SECOND:
            raise engine.ModelUnavailable("not installed")
        return real(name)
    monkeypatch.setattr(engine, "load", load)
    assert engine.second_model(s) == engine.SPARE


def test_nnunet_puts_its_answer_back_in_place():
    """An off-centre bright block goes in, and a stand-in that marks bright voxels must give it back where it was."""
    class Bright(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.w = torch.nn.Parameter(torch.zeros(1))

        def forward(self, x):
            y = torch.zeros(len(x), 5, *x.shape[2:])
            y[:, 4] = torch.where(x[:, 1] > 2, 20., -20.)
            return y

    v = np.random.default_rng(0).normal(100, 5, (120, 150, 60)).astype(np.float32)
    v[80:100, 30:60, 35:45] = 300
    b = np.zeros(v.shape, bool)
    b[10:110, 10:140, 5:55] = True
    q = nnunet.predict(Bright(), dict.fromkeys(nnunet.INPUTS, v), b, (1.0, 1.0, 2.0))
    want = np.zeros(v.shape, bool)
    want[80:100, 30:60, 35:45] = True
    assert dice(q[2] > .5, want) > .93 and q[2][~b].max() == 0


def test_second_look_keeps_the_outline_in_place(runs):
    s, y, _, b, first = runs("demo-a")
    r = engine.predict(s, b, SP, thorough=True)
    p, t = np.argwhere(r["lesion"] > .5).mean(0), np.argwhere(y >= 2).mean(0)
    assert np.abs(p - t).max() < 4 and dice(r["lesion"] > .5, y >= 2) > dice(first["lesion"] > .5, y >= 2) - .05 and r["agreement_dice"] > .6


@pytest.mark.parametrize("keep", [("T1CE",), ("FLAIR",), ("T1CE", "FLAIR")])
def test_works_when_series_are_missing(runs, keep):
    s, y, _, b, _ = runs("demo-a")
    r = engine.predict({k: s[k] for k in keep}, b, SP, second_opinion=False)
    assert dice((r["lesion"] > .5) | (r["edema"] > .5), y > 0) > .4


@pytest.mark.parametrize("damage", ["noise", "blur", "front_to_back", "half", "constant"])
def test_scans_unlike_the_training_data_are_flagged(damage):
    v = public("demo-b")[0]["T1CE"]
    b, r = v > 0, np.random.default_rng(0)
    v = {"noise": r.uniform(100, 1000, v.shape) * b, "blur": ndi.gaussian_filter(v, 6) * b, "front_to_back": v[:, ::-1],
         "half": v * (np.arange(v.shape[0]) < v.shape[0] // 2)[:, None, None], "constant": b * 500.0}[damage].astype(np.float32).copy()
    assert engine.ood(engine.Frame({"T1CE": v}, brain_mask(v, SP)[0], SP).x)["out_of_distribution"]


def test_attention_map_points_at_the_tumour(runs):
    _, y, _, _, r = runs("demo-a")
    h = engine.attention_map(r["frame"], r["lesion"])
    assert h is not None and h[y >= 2].mean() > 4 * h[y == 0].mean()


def test_checksum_mismatch_is_refused(monkeypatch):
    engine.load.cache_clear()
    reg = {k: dict(v) for k, v in engine.registry().items()}
    reg["unet3d"]["sha256"] = "0" * 64
    monkeypatch.setattr(engine, "registry", lambda: reg)
    with pytest.raises(engine.ModelUnavailable):
        engine.load("unet3d")
    engine.load.cache_clear()


def test_demo_scans_are_complete():
    for n in ("demo-a", "demo-a-second", "demo-b", "demo-c"):
        s, y, aff = public(n)
        assert set(s) == set(NAMES) and all(v.shape == y.shape for v in s.values()) and set(np.unique(y)) <= {0, 1, 2, 3} and np.allclose(aff, np.eye(4))


def test_fractional_spacing_is_refused():
    with pytest.raises(ValueError):
        make_case(1, 1.5)


@pytest.mark.skipif(engine.PICTURE not in engine.registry(), reason="The picture network has not been trained")
@pytest.mark.parametrize("name", ["demo-a", "demo-b"])
def test_single_picture_outline_is_in_the_right_place(name):
    """The slice with the most tumour, saved the way a person would export it. This checks the place, not the size: see MODEL_CARD.md."""
    s, y, _ = public(name)
    k = int((y >= 2).sum((0, 1)).argmax())
    v = s["T1CE"][:, :, k]
    r = engine.predict_picture((v / np.percentile(v, 99.8) * 255).clip(0, 255).round().astype(np.float32))
    t = y[:, :, k] >= 2
    assert r["lesion"].shape == t.shape and (r["lesion"] > .5)[t].any() and t[r["lesion"] > .5].mean() > .8 and not r["ood"]["out_of_distribution"]
