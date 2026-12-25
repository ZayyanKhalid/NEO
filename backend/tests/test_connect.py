"""Scans that arrive from a (simulated) MRI machine, and the doctor's feedback on the outline."""
import base64
import gzip
import io
import json
import socket
import subprocess
import sys
import time
import zipfile

import nibabel as nib
import numpy as np
import pytest
from conftest import ROOT, analyse, approve, correct, drain, new_case, nii, upload
from pynetdicom import AE
from pynetdicom.sop_class import MRImageStorage
from sqlalchemy import select

from api.feedback import overlap
from app import models as m
from app import receiver
from app.config import settings
from app.db import Session
from demo.make_scans import dicom_images

MACHINE = "SIMULATED-MRI"


@pytest.fixture
def inbox(monkeypatch):
    s = settings()
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        port = k.getsockname()[1]
    for n, v in {"dicom_port": port, "dicom_senders": {MACHINE: "Hospital A", "LOST-MRI": "No such hospital"}, "dicom_quiet_seconds": .3}.items():
        monkeypatch.setattr(s, n, v)
    r = receiver.start()
    assert r and receiver.running()
    yield r
    r.close()
    assert not receiver.running()


def images(scans, patient, day="20260601", **kw):
    c = scans["base"]
    return [d for _, _, d in dicom_images({"T1CE": c.image}, c.affine, 1, patient=patient, day=day, **kw)]


def send(items, sender=MACHINE, abort=False):
    ae = AE(ae_title=sender)
    ae.add_requested_context(MRImageStorage)
    link = ae.associate("127.0.0.1", settings().dicom_port, ae_title="NEO")
    if not link.is_established:
        return None
    out = [link.send_c_store(d).Status for d in items]
    link.abort() if abort else link.release()
    return out


def settle(inbox):
    end = time.monotonic() + 30
    while time.monotonic() < end:
        with inbox.lock:
            if not inbox.boxes:
                break
        time.sleep(.1)
    time.sleep(.2)
    while inbox.busy:
        time.sleep(.1)


def code(api, cid):
    return api("GET", f"/cases/{cid}")["pseudonym"]


def notes(cid=None):
    with Session() as db:
        return [(n.kind, n.text) for n in db.scalars(select(m.Notification).where(m.Notification.case_id == cid).order_by(m.Notification.created_at))]


def test_a_sent_scan_starts_the_analysis_by_itself(doc, scans, stub_models, inbox):
    cid = new_case(doc)
    items = images(scans, code(doc, cid).lower())  # a machine may send the code in small letters
    assert set(send(items)) == {0}
    settle(inbox)
    c = doc("GET", f"/cases/{cid}")
    st, = c["studies"]
    assert (st["study_date"], st["provenance"], st["label"]) == ("2026-06-01", "simulated_mri", f"From {MACHINE}")
    assert {"PatientName", "PatientID", "PatientBirthDate"} <= set(st["privacy"]["removed_tags"]) and st["series"][0]["dims"] == list(scans["base"].image.shape)
    assert c["job"]["status"] == "queued" and [k for k, _ in notes(cid)] == ["scan_received"]
    drain()
    j = doc("GET", f"/jobs/{c['job']['id']}")
    assert j["gate"] == "final_review"  # it still ends with the doctor
    r = doc("GET", f"/reports/{j['report_id']}")
    assert r["status"] == "draft" and "simulated MRI machine" in r["content"]["provenance"] and r["content"]["patient"]["automatic"]
    assert doc("GET", f"/reports/{j['report_id']}/pdf").content[:5] == b"%PDF-"
    # the same scan again changes nothing
    assert set(send(items)) == {0}
    settle(inbox)
    assert len(doc("GET", f"/cases/{cid}")["studies"]) == 1 and "already in this case" in notes(cid)[-1][1]


def test_scans_that_must_not_be_kept(doc, other, scans, stub_models, inbox):
    denied = lambda x: x and 0 not in x  # noqa: E731
    items = images(scans, "NOBODY-77")[:3]
    assert denied(send(items))
    text = notes()[-1][1]
    assert "does not match a case" in text and "NOBODY-77" not in text  # what was typed at the machine may be a name
    far = new_case(other)
    assert denied(send(images(scans, code(other, far))[:3])), "a case of another hospital"
    bare = new_case(doc, consent=False)
    assert denied(send(images(scans, code(doc, bare))[:3])) and "consent" in notes(bare)[-1][1]
    odd = new_case(doc)
    assert denied(send(images(scans, code(doc, odd), day="20991231")[:3])) and "no valid date" in notes(odd)[-1][1]
    assert denied(send(images(scans, code(doc, odd))[:3], sender="LOST-MRI"))
    assert send(images(scans, code(doc, odd))[:3], sender="STRANGER") is None  # not on the list, so no connection at all
    settle(inbox)
    for api, c in ((other, far), (doc, bare), (doc, odd)):
        assert api("GET", f"/cases/{c}")["studies"] == []


def test_two_patients_never_mix_and_broken_transfers_are_dropped(doc, scans, stub_models, inbox):
    a, b = new_case(doc), new_case(doc)
    items = images(scans, code(doc, a))
    items[5].PatientID = code(doc, b)
    got = send(items)
    assert got[5] == 0xA900 and got.count(0) == len(items) - 1
    settle(inbox)
    assert doc("GET", f"/cases/{b}")["studies"] == [] and len(doc("GET", f"/cases/{a}")["studies"]) == 1
    send(images(scans, code(doc, b))[:20], abort=True)
    settle(inbox)
    assert doc("GET", f"/cases/{b}")["studies"] == [] and "connection broke" in notes(b)[-1][1]


def test_too_large_and_unusable_scans_are_refused(doc, scans, stub_models, inbox, monkeypatch):
    cid = new_case(doc)
    monkeypatch.setattr(settings(), "max_archive_files", 4)
    assert send(images(scans, code(doc, cid))[:6]) == [0, 0, 0, 0, 0xA700, 0xA700]
    settle(inbox)
    assert "too large" in notes(cid)[-1][1]
    monkeypatch.setattr(settings(), "max_archive_files", 3000)
    items = images(scans, code(doc, cid))[:4]
    items[2].ImageOrientationPatient = [0, 1, 0, 0, 0, 1]
    send(items)
    settle(inbox)
    assert "different orientations" in notes(cid)[-1][1] and doc("GET", f"/cases/{cid}")["studies"] == []


def test_receiving_is_off_by_default_and_a_taken_port_is_survived(monkeypatch, admin):
    assert settings().dicom_port == 0 and settings().dicom_senders == {} and not receiver.running()
    assert admin("GET", "/admin/system")["receiving"]["on"] is False
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        k.listen()
        monkeypatch.setattr(settings(), "dicom_port", k.getsockname()[1])
        assert receiver.start() is None  # no machine is listed
        monkeypatch.setattr(settings(), "dicom_senders", {MACHINE: "Hospital A"})
        assert receiver.start() is None and not receiver.running()


# --- the machine on the Upload page -------------------------------------------
def wait_for(api, *states):
    end = time.monotonic() + 90
    while time.monotonic() < end:
        run = api("GET", "/simulator")["run"]
        if run["state"] in states:
            return run
        time.sleep(.3)
    raise AssertionError(run)


def test_the_upload_page_machine_sends_over_the_real_connection(doc, admin, stub_models, inbox):
    s = doc("GET", "/simulator")
    assert s["available"] and len(s["scans"]) == 3
    new = {"new_case": {"pseudonym": "SIM-001", "age": 50}, "scan": "demo-a"}
    doc("POST", "/simulator/send", 409, json={**new, "consent_confirmed": False})
    assert not any(c["pseudonym"] == "SIM-001" for c in doc("GET", "/simulator")["cases"])  # nothing was made without consent
    doc("POST", "/simulator/send", 422, json={"consent_confirmed": True})
    run = doc("POST", "/simulator/send", 202, json={**new, "consent_confirmed": True})
    doc("POST", "/simulator/send", 409, json={"case_id": run["case_id"], "consent_confirmed": True})  # one at a time
    run = wait_for(doc, "started", "failed")
    assert (run["state"], run["sent"], run["total"], run["error"]) == ("started", 620, 620, None) and [x["n"] for x in run["series"]] == [155] * 4
    c = doc("GET", f"/cases/{run['case_id']}")
    assert c["is_demo"] and c["studies"][0]["provenance"] == "simulated_mri" and {x["sequence"] for x in c["studies"][0]["series"]} == {"T1CE", "FLAIR", "T1", "T2"}
    doc("POST", "/simulator/send", 409, json={**new, "consent_confirmed": True})  # the code is taken
    admin("GET", "/simulator", 403)
    with Session() as db:  # not analysed here: the stand-in networks have another size
        db.get(m.Job, run["job_id"]).status = "stopped"
        db.commit()


def test_the_machine_never_reaches_real_cases_or_production(doc, other, inbox, monkeypatch):
    real = new_case(doc)
    assert "fictional" in doc("POST", "/simulator/send", 409, json={"case_id": real, "consent_confirmed": True})["error"]["message"]
    assert all(c["id"] != real for c in doc("GET", "/simulator")["cases"])
    assert not other("GET", "/simulator")["available"]  # the machine belongs to the first hospital
    monkeypatch.setattr(settings(), "master_key", base64.b64encode(settings().key).decode())
    monkeypatch.setattr(settings(), "env", "production")
    assert not doc("GET", "/simulator")["available"]
    doc("POST", "/simulator/send", 409, json={"new_case": {"pseudonym": "SIM-002"}, "consent_confirmed": True})


def test_the_terminal_machine_says_why_it_failed(inbox):
    out = subprocess.run([sys.executable, str(ROOT / "demo/mri_machine.py"), "NOT-A-CASE", "--port", str(settings().dicom_port)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 1 and "Connected to NEO" in out.stdout and "NEO refused the scan" in out.stdout


# --- feedback ---------------------------------------------------------------
def signed(doc, scans, fix=False, research=True, **fb):
    cid = new_case(doc)
    if research:
        doc("POST", f"/cases/{cid}/consents", 201, json={"scope": "research", "granted": True})
    st = upload(doc, cid, [nii(scans["base"])])
    j = analyse(doc, st["id"])
    if fix:
        areas = doc("GET", f"/studies/{st['id']}")["lesions"]
        j = correct(doc, j, areas=[{"id": areas[0]["id"], "remove": True, "reason": "blood vessel"}])
    return cid, st["id"], approve(doc, j, **({"feedback": fb} if fb else {}))


def test_feedback_is_stored_with_the_decision(doc, other, scans, stub_models):
    before = doc("GET", "/feedback")
    _, _, a = signed(doc, scans, rating="good", reasons=["missed"], comment="ignored")
    _, _, b = signed(doc, scans, fix=True, rating="small_fixes", reasons=["too_much", "other"], comment="A vessel was marked.")
    ra, rb = (doc("GET", f"/reports/{x['report_id']}")["feedback"] for x in (a, b))
    assert (ra["rating"], ra["reasons"], ra["comment"], ra["overlap"]) == ("good", [], "", 1.0)
    assert rb["reasons"] == ["other", "too_much"] and rb["comment"] == "A vessel was marked." and 0 < rb["overlap"] < 1  # an area was taken out, so the outlines differ
    now = doc("GET", "/feedback")
    assert now["rated"] == before["rated"] + 2 and now["ratings"]["small_fixes"] == before["ratings"]["small_fixes"] + 1 and now["unchanged"] == before["unchanged"] + 1
    assert all(x["report_id"] not in (a["report_id"], b["report_id"]) for x in other("GET", "/feedback")["items"])
    with Session() as db:  # the comment is clinical text, so it is encrypted
        raw = db.connection().exec_driver_sql("select detail from review_feedback").fetchall()
        assert raw and not any("vessel" in str(x) for x in raw)


def test_overlap_notices_every_kind_of_change():
    a = np.zeros((4, 4, 4), np.uint8)
    a[:2], a[2] = 1, 200
    b = np.where(a == 1, 3, a)  # another number for the same tumour area is not a change
    c = np.where(a == 200, 1, a)  # swelling repainted as tumour is one
    assert overlap(a, b) == 1 and overlap(a, c) == pytest.approx(2 / 3) and overlap(a, a * 0) == 0 and overlap(a * 0, a * 0) == 1


def test_feedback_can_be_given_later_but_not_before_deciding(doc, other, client, scans, stub_models):
    st = upload(doc, new_case(doc), [nii(scans["base"])])
    j = analyse(doc, st["id"])
    doc("PUT", f"/reports/{j['report_id']}/feedback", 409, json={"rating": "good"})
    r = doc("GET", f"/reports/{j['report_id']}")
    assert r["feedback"] is None
    doc("POST", f"/reports/{r['id']}/decision", json={"decision": "reject", "version": r["version"], "comment": "Wrong side"})
    drain()
    got = doc("PUT", f"/reports/{r['id']}/feedback", json={"rating": "wrong", "reasons": ["wrong_place"]})
    assert got["overlap"] is None  # a rejected outline is not a truth to compare with
    doc("PUT", f"/reports/{r['id']}/feedback", json={"rating": "small_fixes"})
    assert [x["rating"] for x in doc("GET", "/feedback")["items"] if x["report_id"] == r["id"]] == ["small_fixes"]
    other("PUT", f"/reports/{r['id']}/feedback", 404, json={"rating": "good"})
    doc("PUT", f"/reports/{r['id']}/feedback", 422, json={"rating": "perfect"})


def test_only_agreed_and_approved_scans_leave_for_training(doc, other, admin, scans, stub_models):
    no, _, _ = signed(doc, scans, research=False, rating="good")
    yes, sid, _ = signed(doc, scans, fix=True, rating="small_fixes", reasons=["too_much", "other"], comment="secret words")
    bad, _, _ = signed(doc, scans, rating="small_fixes", reasons=["missed"])  # a fault was named, but the outline was left as it was
    by = {x["case_id"]: x for x in doc("GET", "/feedback")["items"]}
    assert not by[no]["ready"] and "not agreed" in by[no]["why_not"] and by[yes]["ready"]
    assert not by[bad]["ready"] and "did not correct" in by[bad]["why_not"]
    z = zipfile.ZipFile(io.BytesIO(doc("GET", "/feedback/export").content))
    about = json.loads(z.read("about.json"))
    assert z.testzip() is None and len(about["scans"]) == doc("GET", "/feedback")["ready"]
    me = about["scans"][-1]
    ai, ok, img = (nib.Nifti1Image.from_bytes(gzip.decompress(z.read(f"{me['scan']}/{n}"))) for n in ("ai.nii.gz", "approved.nii.gz", me["series"][0]["file"]))
    a, b = np.asarray(ai.dataobj), np.asarray(ok.dataobj)
    assert a.shape == b.shape == img.shape and np.allclose(ai.affine, img.affine) and (a > 0).sum() > (b > 0).sum() > 0
    assert me["rating"] == "small_fixes" and me["demo"] is False
    everything = z.read("about.json").decode() + " ".join(z.namelist())
    assert not any(x in everything for x in (code(doc, yes), yes, sid, "secret words", "2026-05-01"))
    admin("GET", "/feedback/export", 403)
    doc("POST", f"/cases/{yes}/consents", 201, json={"scope": "research", "granted": False})  # permission withdrawn
    assert not next(x for x in doc("GET", "/feedback")["items"] if x["case_id"] == yes)["ready"]
    other("GET", "/feedback/export", 409)


def test_deleting_a_case_deletes_its_feedback(doc, scans, stub_models):
    cid, _, _ = signed(doc, scans, rating="good")
    doc("DELETE", f"/cases/{cid}?confirm={code(doc, cid)}", 204)
    with Session() as db:
        assert db.scalar(select(m.Feedback).where(m.Feedback.case_id == cid)) is None
