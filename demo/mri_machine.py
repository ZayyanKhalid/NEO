"""A pretend MRI machine. It sends one public research scan to NEO with the same method real machines use (DICOM C-STORE).

Usage: python demo/mri_machine.py [case code] [demo-a | demo-b | demo-c]
The machine, the patient and the hospital are invented. Only the images are real.
"""
import argparse
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from pynetdicom import AE  # noqa: E402
from pynetdicom.sop_class import MRImageStorage  # noqa: E402

from demo.make_scans import PUBLIC, dicom_images, public  # noqa: E402

NAME = "SIMULATED-MRI"
SERIES = {"T1CE": "T1 after contrast", "FLAIR": "FLAIR", "T1": "T1", "T2": "T2"}


def main() -> int:
    a = argparse.ArgumentParser(description="A pretend MRI machine that sends a public research scan to NEO.")
    a.add_argument("case", nargs="?", default="DEMO-MRI", help="the case code, as the patient ID typed at the machine")
    a.add_argument("scan", nargs="?", default="demo-b", choices=sorted(p.name.removesuffix("-t1ce.nii.gz") for p in PUBLIC.glob("*-t1ce.nii.gz")))
    a.add_argument("--port", type=int, default=int(os.environ.get("NEO_DICOM_PORT") or 11112))
    x = a.parse_args()
    case = x.case.strip().upper()
    print(f"\nSIMULATED MRI MACHINE\nThe machine and the patient are invented. The images are a public research scan.\n\nPatient ID: {case}")
    images, _, affine = public(x.scan)
    ae = AE(ae_title=NAME)
    ae.add_requested_context(MRImageStorage)
    ae.acse_timeout = ae.connection_timeout = 10
    link = ae.associate("127.0.0.1", x.port, ae_title="NEO")
    if not link.is_established:
        print("\nNEO did not answer. Start the backend first and wait for 'Ready to receive scans'.")
        return 1
    print("Connected to NEO\n")
    total = images["T1CE"].shape[2]
    sent = 0
    for name, n, d in dicom_images(images, affine, patient=case, day=f"{date.today():%Y%m%d}"):
        answer = link.send_c_store(d)
        if getattr(answer, "Status", None) != 0:
            link.release()
            print("\n\nNEO refused the scan. The dashboard says why, under Reminders and alerts.")
            return 1
        sent += 1
        print(f"\r  Sending {SERIES[name]:<18}{n + 1:>4} of {total}", end="\n" if n + 1 == total else "", flush=True)
    link.release()
    print(f"\nDone. {sent} images sent. NEO now starts by itself: watch the dashboard.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
