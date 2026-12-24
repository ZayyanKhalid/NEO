"""First-time setup for a real installation: roles, one hospital, one administrator and the guideline library.

python scripts/bootstrap.py --hospital "City Hospital" --email admin@example.org --name "Site Administrator"
The password is asked for on the terminal and never printed or stored in plain text.
"""
import argparse
import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from sqlalchemy import select  # noqa: E402

from app.db import Session  # noqa: E402
from app.models import ModelVersion, Organization, Role, User  # noqa: E402
from clinical_rag.index import seed as seed_kb  # noqa: E402
from inference.engine import registry  # noqa: E402
from security import audit  # noqa: E402
from security.auth import ROLES, hash_pw, password_problem  # noqa: E402


def setup(db, hospital: str, email: str, name: str, password: str) -> str:
    for k, v in ROLES.items():
        db.merge(Role(name=k, permissions=v))
    if db.scalar(select(User).where(User.email == email.lower())):
        raise ValueError("That email is already in use.")
    if p := password_problem(password):
        raise ValueError(p)
    org = db.scalar(select(Organization).where(Organization.name == hospital)) or Organization(name=hospital)
    db.add(org)
    db.flush()
    u = User(org_id=org.id, email=email.lower(), name=name, role="admin", password_hash=hash_pw(password), status="active", email_verified=True)
    db.add(u)
    for n, m in registry().items():
        if "sha256" in m and not db.scalar(select(ModelVersion).where(ModelVersion.name == n, ModelVersion.version == m["version"])):
            db.add(ModelVersion(name=n, version=m["version"], sha256=m["sha256"], training_data=m["training_data"], metrics=m["metrics"]))
    db.commit()
    seed_kb(db)
    audit.write(db, "organization.created", u.id, org.id, org.id)
    return org.id


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    for f in ("hospital", "email", "name"):
        a.add_argument(f"--{f}", required=True)
    args = a.parse_args()
    pw = getpass.getpass("Password (12 characters or more): ")
    if pw != getpass.getpass("Repeat password: "):
        sys.exit("The passwords do not match.")
    try:
        with Session() as s:
            setup(s, args.hospital, args.email, args.name, pw)
    except ValueError as e:
        sys.exit(str(e))
    print("Setup finished. Sign in and turn on two-step sign-in.")
