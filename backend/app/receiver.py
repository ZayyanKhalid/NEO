"""Receives scans over the network the way MRI machines send them (DICOM C-STORE), and starts the analysis.

A scan is kept only when a listed machine sends it, the patient ID it carries is the code of a case in that hospital, and that case has consent.
Images wait in memory until the scan is complete, then go through the same checks as an upload. The patient ID itself is never stored or logged.
Tested with our own simulated machine only, never with a real scanner or hospital system.
"""
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import date

from pynetdicom import AE, evt
from pynetdicom.sop_class import MRImageStorage, Verification
from sqlalchemy import select

from api.common import consents
from api.jobs import begin
from api.studies import ingest
from app.config import settings
from app.db import Session
from app.models import Notification, Organization, PatientCase, Series, Study
from imaging.ingest import RejectedFile
from security import audit
from security.crypto import pseudo_uid

log = logging.getLogger("neo.receiver")
WHO = "system:receiver"
OK, NOT_ALLOWED, TOO_LARGE, MIXED, UNREADABLE = 0x0000, 0x0124, 0xA700, 0xA900, 0xC000  # standard DICOM answers


@dataclass
class Box:
    """One scan that is still arriving."""
    sender: str
    org_id: str = ""
    case_id: str | None = None
    case: str = ""
    patient: str = ""
    day: str = ""
    images: dict[str, bytes] = field(default_factory=dict)
    size: int = 0
    series: set[str] = field(default_factory=set)
    links: list = field(default_factory=list)
    last: float = field(default_factory=time.monotonic)
    refused: int = OK
    broken: bool = False


def tell(db, org_id: str, case_id: str | None, kind: str, text: str, **detail) -> None:
    db.add(Notification(org_id=org_id, case_id=case_id, kind=kind, text=text[:300]))
    db.commit()
    audit.write(db, kind.replace("_", "."), WHO, org_id, case_id or "", case_id, **detail)


class Receiver:
    def __init__(self):
        s = settings()
        self.boxes: dict[tuple[str, str], Box] = {}
        self.lock, self.stop, self.busy = threading.Lock(), threading.Event(), False
        ae = AE(ae_title=s.dicom_ae_title)
        ae.add_supported_context(MRImageStorage)
        ae.add_supported_context(Verification)
        ae.require_called_aet, ae.require_calling_aet = True, sorted(s.dicom_senders)
        ae.maximum_associations = 4
        self.server = ae.start_server((s.dicom_host, s.dicom_port), block=False, evt_handlers=[(evt.EVT_C_STORE, self.on_image)])
        self.thread = threading.Thread(target=self.loop, daemon=True, name="neo-receiver")
        self.thread.start()

    def close(self) -> None:
        self.stop.set()
        self.server.shutdown()
        self.thread.join(timeout=5)

    def open_box(self, sender: str, ds) -> Box:
        """Decides on the first image, so images of an unknown patient or without consent are never held."""
        b = Box(sender)
        patient, day = str(ds.get("PatientID", "") or "").strip().upper(), str(ds.get("StudyDate", "") or "")
        with Session() as db:
            org = db.scalar(select(Organization).where(Organization.name == settings().dicom_senders.get(sender, "")))
            if not org:
                b.refused = NOT_ALLOWED
                log.warning("%s belongs to a hospital that is not in NEO", sender)
                return b
            b.org_id, b.patient = org.id, patient
            c = db.scalar(select(PatientCase).where(PatientCase.org_id == org.id, PatientCase.pseudonym == patient, PatientCase.archived_at.is_(None))) if patient else None
            why = None
            if not c:
                why = f"A scan from {sender} was not kept: its patient ID does not match a case. Create the case, then send it again."
            else:
                b.case_id, b.case = c.id, c.pseudonym
                try:
                    d = date(int(day[:4]), int(day[4:6]), int(day[6:8]))
                    b.day = d.isoformat() if d <= date.today() else ""
                except ValueError:
                    pass
                if not consents(db, c.id).get("clinical_ai", {}).get("granted"):
                    why = f"{c.pseudonym}: a scan from {sender} was not kept, because consent for AI-assisted analysis is missing."
                elif not b.day:
                    why = f"{c.pseudonym}: a scan from {sender} was not kept, because it has no valid date."
            if why:
                b.refused = NOT_ALLOWED
                tell(db, org.id, b.case_id, "scan_refused", why, sender=sender)
        return b

    def on_image(self, event) -> int:
        sender = str(event.assoc.requestor.ae_title).strip()
        try:
            ds = event.dataset
            study, series, image, patient = str(ds.StudyInstanceUID), str(ds.SeriesInstanceUID), str(ds.SOPInstanceUID), str(ds.get("PatientID", "") or "").strip().upper()
            blob = event.encoded_dataset()
        except Exception:  # pydicom raises many types on malformed input
            return UNREADABLE
        s = settings()
        with self.lock:
            b = self.boxes.get((sender, study))
            if not b:
                b = self.boxes[sender, study] = self.open_box(sender, ds)
            b.last = time.monotonic()
            if event.assoc not in b.links:
                b.links.append(event.assoc)
            if b.refused:
                return b.refused
            if patient != b.patient:
                return MIXED  # images of two patients never end up in one scan
            held = sum(x.size for x in self.boxes.values())
            if held + len(blob) > s.max_upload_mb * 1024 * 1024 or len(b.images) >= s.max_archive_files:
                self.refuse(b, "it is too large")
                return b.refused
            b.size += len(blob) - len(b.images.get(image, b""))
            b.images[image] = blob  # an image sent twice counts once
            b.series.add(series)
        return OK

    def refuse(self, b: Box, why: str) -> None:
        b.refused, b.images, b.size = TOO_LARGE, {}, 0
        with Session() as db:
            tell(db, b.org_id, b.case_id, "scan_refused", f"{b.case}: a scan from {b.sender} was not kept, because {why}.", sender=b.sender)

    def loop(self) -> None:
        while not self.stop.wait(.5):
            try:
                self.sweep()
            except Exception:
                log.exception("receiving a scan failed")

    def sweep(self) -> None:
        """Takes out scans that are complete: every connection has ended and nothing more arrived for a few seconds."""
        done = []
        with self.lock:
            for k, b in list(self.boxes.items()):
                for a in list(b.links):
                    if a.is_released:
                        b.links.remove(a)
                    elif a.is_aborted or not a.is_alive():
                        b.links.remove(a)
                        b.broken = True
                if not b.links and time.monotonic() - b.last > settings().dicom_quiet_seconds:
                    done.append(self.boxes.pop(k))
            self.busy = bool(done)
        try:
            for b in done:
                if not b.refused:
                    self.finish(b)
        finally:
            self.busy = False

    def finish(self, b: Box) -> None:
        no = lambda why: tell(db, b.org_id, b.case_id, "scan_refused", f"{b.case}: a scan from {b.sender} was not kept. {why}", sender=b.sender)  # noqa: E731
        with Session() as db:
            c = db.get(PatientCase, b.case_id)
            if not c:
                return
            if b.broken:
                return no("The connection broke before the scan was complete. Send it again.")
            if not consents(db, c.id).get("clinical_ai", {}).get("granted"):  # it may have been withdrawn meanwhile
                return no("Consent for AI-assisted analysis is missing.")
            have = {t.get("uid") for t in db.scalars(select(Series.tags).join(Study, Study.id == Series.study_id).where(Study.case_id == c.id))}
            if {pseudo_uid(b.org_id, x) for x in b.series} <= have:
                return no("The same scan is already in this case.")
            try:
                st = ingest(db, b.org_id, c.id, list(b.images.values()), "MR", "auto", b.day, f"From {b.sender}", "simulated_mri" if b.sender.startswith("SIMULATED") else "received")
            except Exception as e:
                db.rollback()
                if not isinstance(e, RejectedFile):
                    log.exception("a received scan could not be processed")
                return no(str(e) if isinstance(e, RejectedFile) else "The images could not be processed.")
            tell(db, b.org_id, c.id, "scan_received", f"{b.case}: a new scan arrived from {b.sender}. NEO has started the analysis.", sender=b.sender, images=len(b.images), identifiers_removed=len(st.privacy["removed_tags"]), quality=st.quality["rating"])
            begin(db, st, WHO)


_live: Receiver | None = None


def start() -> Receiver | None:
    """NEO keeps working when the port is taken. Scans can still be uploaded by hand."""
    global _live
    s = settings()
    if not s.dicom_senders:
        log.warning("NEO_DICOM_PORT is set, but NEO_DICOM_SENDERS lists no machine, so scans cannot be received")
        return None
    try:
        _live = Receiver()
    except OSError as e:
        log.warning("Scans cannot be received on port %s: %s", s.dicom_port, e)
        return None
    print(f"Ready to receive scans from {', '.join(sorted(s.dicom_senders))} on {s.dicom_host}:{s.dicom_port}")
    return _live


def running() -> bool:
    return bool(_live and not _live.stop.is_set())
