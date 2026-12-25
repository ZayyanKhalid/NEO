"""Creates the demonstration environment. Analyses are run through the real workflow, not inserted as results."""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from sqlalchemy import select  # noqa: E402

from app.config import settings  # noqa: E402

if settings().env == "production":
    sys.exit("The demonstration seed must not run in production.")
subprocess.run([sys.executable, "-m", "alembic", "-c", str(ROOT / "database" / "alembic.ini"), "upgrade", "head"], check=True)

from api.reports import decide  # noqa: E402
from api.schemas import ReportDecision  # noqa: E402
from api.studies import ingest  # noqa: E402
from app import worker  # noqa: E402
from app.db import Session  # noqa: E402
from app.models import ClinicalHistory, Consent, Job, ModelVersion, Organization, PatientCase, Report, Role, User  # noqa: E402
from clinical_rag.index import seed as seed_kb  # noqa: E402
from inference.engine import registry  # noqa: E402
from security.auth import ROLES, hash_pw  # noqa: E402

BY_SCRIPT = "Recorded by the demonstration setup script. The patient details are fictional."
KINDS = ("t1ce", "flair", "t1", "t2")
HINTS = {"t1ce": "T1CE", "flair": "FLAIR", "t1": "T1", "t2": "T2"}


def base(db):
    for k, v in ROLES.items():
        db.merge(Role(name=k, permissions=v))
    acc = json.loads((ROOT / "demo" / "accounts.json").read_text())
    orgs = []
    for o in acc["organizations"]:
        row = db.scalar(select(Organization).where(Organization.name == o["name"])) or Organization(**o)
        db.add(row)
        orgs.append(row)
    db.flush()
    users = {}
    for u in acc["users"]:
        row = db.scalar(select(User).where(User.email == u["email"]))
        if not row:
            row = User(org_id=orgs[u["org"]].id, email=u["email"], name=u["name"], role=u["role"], password_hash=hash_pw(u["password"]), status="active", email_verified=True)
            db.add(row)
        users[u["email"].split("@")[0]] = row
    for n, m in registry().items():
        if "sha256" in m and not db.scalar(select(ModelVersion).where(ModelVersion.name == n, ModelVersion.version == m["version"])):
            db.query(ModelVersion).filter(ModelVersion.name == n).update({"active": False})
            db.add(ModelVersion(name=n, version=m["version"], sha256=m["sha256"], training_data=m["training_data"], metrics=m["metrics"]))
    db.commit()
    print(seed_kb(db), "guideline documents loaded")
    return orgs, users


def case(db, org, user, pid, age, sex, hist, patient=None):
    c = PatientCase(org_id=org.id, pseudonym=pid, age=age, sex=sex, is_demo=True, created_by=user.id, patient_user_id=patient)
    db.add(c)
    db.flush()
    db.add(Consent(case_id=c.id, scope="clinical_ai", granted=True, recorded_by=user.id, note=BY_SCRIPT))
    if patient:
        db.add(Consent(case_id=c.id, scope="patient_portal", granted=True, recorded_by=user.id, note=BY_SCRIPT))
    db.add(ClinicalHistory(case_id=c.id, data=hist, recorded_by=user.id))
    db.commit()
    return c


def drive(db, st, user):
    """Runs one study through every agent, then records a scripted approval. Marked as prepared in advance."""
    j = Job(org_id=st.org_id, case_id=st.case_id, study_id=st.id, created_by=user.id, result={"prepared": True}, status="running")
    db.add(j)
    db.commit()
    worker.run(j.id)
    db.expire_all()
    if j.status != "awaiting_review" or j.pending["kind"] != "final_review":
        raise SystemExit(f"demo analysis did not reach the final review: {j.status} {j.pending} {j.error}")
    rep = db.scalar(select(Report).where(Report.job_id == j.id))
    decide(rep.id, ReportDecision(decision="approve", version=rep.current_version, comment=BY_SCRIPT), user, db)
    if worker.claim() == j.id:
        worker.run(j.id)
    db.expire_all()
    print("  finished:", j.status, j.error or "")


def main():
    scans = ROOT / "data" / "demo_scans"
    if not (scans / "truth.json").exists():
        from demo.make_scans import main as make

        make(scans)
    with Session() as db:
        orgs, u = base(db)
        doc, t0 = u["doctor"], time.time()
        if not db.scalar(select(PatientCase).where(PatientCase.pseudonym == "DEMO-MRI", PatientCase.org_id == orgs[0].id)):
            w = case(db, orgs[0], doc, "DEMO-MRI", 49, "male", {"seizures": True, "raised_pressure": False, "tissue": "not done"})  # has no scan: scripts/run-mri-machine.sh sends one
            db.add(Consent(case_id=w.id, scope="research", granted=True, recorded_by=doc.id, note=BY_SCRIPT))
            db.commit()
        if db.scalar(select(PatientCase).where(PatientCase.is_demo, PatientCase.pseudonym != "DEMO-MRI")):
            return print("The other demo cases already exist. Nothing else to do.")
        load = lambda n: [(scans / f"{n}-{x}.nii.gz").read_bytes() for x in KINDS]  # noqa: E731
        add = lambda org, c, n, day, label, source="public_demo": ingest(db, org.id, c.id, load(n), "MR", "auto", day, label, source, [HINTS[x] for x in KINDS])  # noqa: E731
        a = case(db, orgs[0], doc, "DEMO-001", 54, "female", {"seizures": True, "raised_pressure": False, "focal_deficit": True, "altered_consciousness": False, "prior_cancer": False, "tissue": "glioblastoma", "idh": "wild-type",
                                                              "mgmt": "unknown", "kps": 90, "liver": "normal", "weight_kg": 58, "medications": "levetiracetam", "allergies": "none known"}, u["patient"].id)
        s1 = add(orgs[0], a, "demo-a", "2026-08-12", "First scan")
        print("Running the first analysis for DEMO-001 ...")
        drive(db, s1, doc)
        add(orgs[0], a, "demo-a-second", "2026-11-18", "Second scan of the same person, real order unknown")
        b = case(db, orgs[0], doc, "DEMO-002", 61, "male", {"raised_pressure": True, "diabetes": True, "medications": "metformin"})
        add(orgs[0], b, "demo-b", "2026-12-02", "First scan")
        c = case(db, orgs[0], doc, "DEMO-003", 27, "female", {"seizures": False})
        ingest(db, orgs[0].id, c.id, [(scans / "demo-no-tumor.nii.gz").read_bytes()], "MR", "T1", "2026-12-09", "Average healthy brain, no tumour (synthetic)", "synthetic_demo")
        e = case(db, orgs[0], doc, "DEMO-004", 38, "male", {"seizures": True, "tissue": "not done"})
        add(orgs[0], e, "demo-c", "2026-12-11", "Tumour that does not enhance")
        f = case(db, orgs[0], doc, "DEMO-005", 54, "female", {"raised_pressure": True})
        ingest(db, orgs[0].id, f.id, [(scans / "demo-picture.png").read_bytes()], "MR", "T1CE", "2026-12-14", "Single PNG picture", "public_demo")
        k = case(db, orgs[0], doc, "DEMO-006", 58, "female", {"prior_surgery": True, "tissue": "glioblastoma", "kps": 80})
        k1 = add(orgs[0], k, "demo-f", "2026-09-07", "14 weeks after the first scan of this patient", "public_demo_lumiere")
        print("Running the first analysis for DEMO-006 ...")
        drive(db, k1, doc)
        add(orgs[0], k, "demo-f-second", "2026-11-16", "24 weeks after the first scan of this patient", "public_demo_lumiere")
        d = case(db, orgs[1], u["rural"], "RURAL-001", 47, "male", {"focal_deficit": True})
        add(orgs[1], d, "demo-b", "2026-12-15", "Referral scan")
        print(f"Demo ready in {time.time() - t0:.0f} s. Sign-in details: demo/accounts.json")


if __name__ == "__main__":
    main()
