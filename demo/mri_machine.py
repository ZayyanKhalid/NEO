"""A pretend MRI machine. It sends one public research scan to NEO with the same method real machines use (DICOM C-STORE).

Usage: python demo/mri_machine.py [case code] [demo-a | demo-b | demo-c]
The machine, the patient and the hospital are invented. Only the images are real.
NEO's Upload page runs this same program. It stays a separate program, so the scan really travels over the DICOM connection.
"""
import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from pynetdicom import AE  # noqa: E402
from pynetdicom.sop_class import MRImageStorage  # noqa: E402

from demo.make_scans import dicom_images, public  # noqa: E402

NAME = "SIMULATED-MRI"
SCANS = ("demo-a", "demo-b", "demo-c")
SERIES = {"T1CE": "T1 after contrast", "FLAIR": "FLAIR", "T1": "T1", "T2": "T2"}


def send(case: str, scan: str, port: int):
    """Yields what happens: ready, connected, one line per image, then sent. Or: no_answer, refused."""
    images, _, affine = public(scan)
    each = images["T1CE"].shape[2]
    yield {"event": "ready", "total": each * len(images)}
    ae = AE(ae_title=NAME)
    ae.add_requested_context(MRImageStorage)
    ae.acse_timeout = ae.connection_timeout = 20
    link = ae.associate("127.0.0.1", port, ae_title="NEO")
    if not link.is_established:
        yield {"event": "no_answer"}
        return
    yield {"event": "connected"}
    sent = 0
    for name, n, d in dicom_images(images, affine, patient=case, day=f"{date.today():%Y%m%d}"):
        if getattr(link.send_c_store(d), "Status", None) != 0:
            link.release()
            yield {"event": "refused"}
            return
        sent += 1
        yield {"event": "image", "series": SERIES[name], "n": n + 1, "of": each, "sent": sent}
    link.release()
    yield {"event": "sent", "sent": sent}


def main() -> int:
    a = argparse.ArgumentParser(description="A pretend MRI machine that sends a public research scan to NEO.")
    a.add_argument("case", nargs="?", default="DEMO-MRI", help="the case code, as the patient ID typed at the machine")
    a.add_argument("scan", nargs="?", default="demo-b", choices=SCANS)
    a.add_argument("--port", type=int, default=int(os.environ.get("NEO_DICOM_PORT") or 11112))
    a.add_argument("--json", action="store_true", help="one JSON line per event, for NEO's Upload page")
    x = a.parse_args()
    case = x.case.strip().upper()
    if not x.json:
        print(f"\nSIMULATED MRI MACHINE\nThe machine and the patient are invented. The images are a public research scan.\n\nPatient ID: {case}")
    last = ""
    for e in send(case, x.scan, x.port):
        last = e["event"]
        if x.json:
            print(json.dumps(e), flush=True)
        elif last == "connected":
            print("Connected to NEO\n")
        elif last == "image":
            print(f"\r  Sending {e['series']:<18}{e['n']:>4} of {e['of']}", end="\n" if e["n"] == e["of"] else "", flush=True)
        elif last == "sent":
            print(f"\nDone. {e['sent']} images sent. NEO now starts by itself: watch the dashboard.\n")
        elif last == "no_answer":
            print("\nNEO did not answer. Start the backend first and wait for 'Ready to receive scans'.")
        elif last == "refused":
            print("\n\nNEO refused the scan. The dashboard says why, under Reminders and alerts.")
    return 0 if last == "sent" else 1


if __name__ == "__main__":
    sys.exit(main())
