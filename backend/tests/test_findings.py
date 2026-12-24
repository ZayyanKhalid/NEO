"""The AI's answers for the five tumour findings, how several MRI series are combined, and what the clinician does with them. Networks are stubbed here."""
import gzip

import numpy as np
import pytest
from conftest import analyse, correct, drain, go_on, new_case, nii, upload
from scipy import ndimage as ndi

from imaging.multiseries import align
from inference import findings

AFF = np.diag([1.0, 1, 1, 1])
SIZE = (80, 90, 70)


def ball(c, r):
    g = np.indices(SIZE)
    return sum((g[i] - c[i]) ** 2 for i in range(3)) <= r * r


BRAIN = np.zeros(SIZE, bool)
BRAIN[5:75, 5:85, 5:65] = True


def ask(core, enh=None, swell=None, series=("T1CE", "FLAIR"), ran=True, ood=False):
    none = np.zeros(SIZE, bool)
    r, shown = findings.analyse(core, none if enh is None else enh, none if swell is None else swell, BRAIN, AFF, list(series), ran, ood)
    return {k: a["state"] for k, a in r["answers"].items()}, r, shown


def test_ring_with_dark_centre_is_measured():
    core = ball((22, 45, 35), 12)
    rim = core & ~ball((22, 45, 35), 8)
    st, r, shown = ask(core, rim, ball((22, 45, 35), 16) & ~core)
    assert st == {"enhancement": "seen", "dark_centre": "seen", "swelling": "seen", "midline": "not_seen", "multifocal": "not_seen"}
    assert r["numbers"]["dark_centre_ml"] == pytest.approx((core & ~rim).sum() / 1000, rel=.02)
    assert set(np.unique(shown)) == {0, 1, 2}
    for k in ("enhancement", "dark_centre"):
        assert shown[tuple(r["answers"][k]["at"])] == r["answers"][k]["overlay"]


def test_solid_tumour_has_no_dark_centre():
    core = ball((22, 45, 35), 10)
    assert ask(core, core)[0]["dark_centre"] == "not_seen"
    st = ask(core)[0]  # nothing enhances, so a tumour without contrast is not called necrosis
    assert st["enhancement"] == "not_seen" and st["dark_centre"] == "not_seen"


def test_non_enhancing_tissue_outside_the_rim_is_not_a_centre():
    core = ball((22, 30, 35), 9) | ball((22, 48, 35), 9)
    r = ask(core, ball((22, 30, 35), 9))[1]
    assert r["answers"]["dark_centre"]["state"] == "not_seen" and r["numbers"]["enhancing_ml"] < r["numbers"]["tumour_ml"]


def test_midline_and_separate_areas():
    assert ask(ball((40, 45, 35), 12))[0]["midline"] == "seen"
    st = ask(ball((22, 25, 35), 8) | ball((22, 60, 35), 8))[0]
    assert st["multifocal"] == "seen" and st["midline"] == "not_seen"
    assert ask(ball((22, 25, 35), 8) | ball((22, 60, 35), 2))[0]["multifocal"] == "not_seen"  # a speck is not a second tumour
    flipped = findings.measure(ball((40, 45, 35), 12), np.zeros(SIZE, bool), np.zeros(SIZE, bool), BRAIN, np.array([[-1.0, 0, 0, 90], [0, 1, 0, 3], [0, 0, 1, 7], [0, 0, 0, 1]]))[0]
    assert flipped["across_midline_ml"] > 1  # where the scan sits in space does not matter


def test_answers_need_the_right_series_and_give_way_on_unusual_scans():
    core = ball((22, 45, 35), 12)
    assert {ask(core, core, series=["FLAIR"])[0][k] for k in ("enhancement", "dark_centre")} == {"not_assessable"}
    assert ask(core, core, core, series=["T1CE"])[0]["swelling"] == "not_assessable"
    assert set(ask(core, core, ood=True)[0].values()) == {"unclear"}
    by_hand = ask(core, ran=False, series=[])[0]
    assert by_hand["midline"] == "not_seen" and by_hand["enhancement"] == by_hand["swelling"] == "not_assessable"
    assert "seen" not in ask(np.zeros(SIZE, bool))[0].values()


def test_reasons_never_claim_a_diagnosis():
    core = ball((22, 45, 35), 12)
    a = ask(core, core & ~ball((22, 45, 35), 8))[1]["answers"]["dark_centre"]
    assert "can look the same" in a["reason"]


def test_series_are_aligned_by_scanner_position():
    v = ndi.gaussian_filter(BRAIN.astype(np.float32), 1) * 100 + ball((22, 45, 35), 8) * 80
    half, aff = v[::2, ::2, ::2], np.diag([2.0, 2, 2, 1])
    got, skipped = align(v, AFF, {"FLAIR": (half, aff), "T2": (v, np.array([[1.0, 0, 0, 60], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]))})
    assert list(got) == ["FLAIR"] and got["FLAIR"].shape == v.shape and np.abs(got["FLAIR"] - v)[10:70, 10:80, 10:60].mean() < 3
    assert len(skipped) == 1 and "T2" in skipped[0]


def found(doc, scans, cid=None, names=("t1ce", "flair", "t1", "t2"), **kw):
    blobs = [nii(scans["base"])] * len(names)
    if len(names) > 1:
        kw = {"files": [{"name": n, "size": len(b)} for n, b in zip(names, blobs, strict=True)], "sequence": "auto", **kw}
    return analyse(doc, upload(doc, cid or new_case(doc), blobs, **kw)["id"])


def test_all_series_of_a_study_reach_the_networks(doc, scans, stub_models):
    j = found(doc, scans)
    assert stub_models["series"] == ["FLAIR", "T1", "T1CE", "T2"] and j["result"]["detection"]["series"] == ["T1CE", "FLAIR", "T1", "T2"]
    assert next(s for s in doc("GET", f"/studies/{j['study_id']}")["series"] if s["is_primary"])["sequence"] == "T1CE"


def test_a_study_without_the_needed_series_is_left_to_the_clinician(doc, scans, stub_models):
    j = found(doc, scans, names=("x",), sequence="T2")
    assert j["mode"] == "manual" and "FLAIR" in j["mode_reason"] and j["gate"] == "quality_review" and "signs" not in j["result"]


def test_ai_answers_are_in_the_draft_and_marked_as_the_ais(doc, scans, stub_models):
    j = found(doc, scans)
    s = j["result"]["signs"]
    assert s["available"] and {k: a["state"] for k, a in s["answers"].items()} == {"enhancement": "seen", "dark_centre": "seen", "swelling": "seen", "midline": "seen", "multifocal": "seen"}  # one drawn on each side
    v = doc("GET", f"/studies/{j['study_id']}/overlay/signs")
    assert set(np.unique(np.frombuffer(v.content, np.uint8))) == {0, 1, 2}
    got = doc("GET", f"/reports/{j['report_id']}")["content"]["findings"]["imaging_signs"]
    assert {x["ai"] for x in got} == {"seen"} and {x["clinician"] for x in got} == {None} and not any(x["changed"] for x in got)
    assert any(i["severity"] == "urgent" for i in doc("GET", f"/jobs/{j['id']}/support")["safety"]["issues"])


def test_the_doctors_answer_replaces_the_ais(doc, scans, stub_models):
    j = correct(doc, found(doc, scans, names=("t1ce",), sequence="T1CE"), findings={"dark_centre": False})
    r = doc("GET", f"/reports/{j['report_id']}")
    got = {x["key"]: x for x in r["content"]["findings"]["imaging_signs"]}
    assert got["dark_centre"]["ai"] == "seen" and got["dark_centre"]["clinician"] is False and got["dark_centre"]["changed"] and got["enhancement"]["clinician"] is None
    assert "dark centre" not in " ".join(r["content"]["assessment"]["observations"]) and r["version"] == 2
    assert any("used only T1CE" in x for x in r["content"]["imaging"]["limitations"])
    assert doc("GET", f"/reports/{j['report_id']}/pdf").content[:5] == b"%PDF-"
    j = correct(doc, j, reset=["dark_centre"])
    assert "dark centre" in " ".join(j["result"]["assessment"]["observations"])


def test_corrected_outline_updates_the_answers(doc, scans, stub_models):
    j = found(doc, scans)
    n = int(np.prod(scans["base"].image.shape))
    put = lambda m: (doc("PUT", f"/studies/{j['study_id']}/segmentation", content=gzip.compress(m)), drain())  # noqa: E731
    put(bytes(n))
    a = doc("GET", f"/jobs/{j['id']}")["result"]["signs"]["answers"]
    assert "seen" not in {x["state"] for x in a.values()}
    put(ndi.binary_dilation(scans["base"].labels == 2, iterations=2).astype(np.uint8).tobytes(order="F"))
    assert doc("GET", f"/jobs/{j['id']}")["result"]["signs"]["answers"]["enhancement"]["state"] == "seen"


def test_ct_answers_only_what_the_outline_shows(doc, scans, stub_models):
    j = go_on(doc, found(doc, scans, names=("x",), modality="CT", sequence="CT"))
    assert j["mode"] == "manual"
    m = (scans["base"].labels == 2).astype(np.uint8)
    doc("PUT", f"/studies/{j['study_id']}/segmentation", content=gzip.compress(m.tobytes(order="F")))
    drain()
    a = doc("GET", f"/jobs/{j['id']}")["result"]["signs"]["answers"]
    assert a["multifocal"]["state"] == "seen" and a["enhancement"]["state"] == a["swelling"]["state"] == "not_assessable"
