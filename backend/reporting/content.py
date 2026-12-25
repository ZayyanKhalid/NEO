"""Builds the structured report from stored records only. Nothing is filled in when it is missing."""
from sqlalchemy import select

from app.models import Job, Lesion, PatientCase, Study, TreatmentItem, User
from clinical_rag.index import get_index, source_of
from segmentation import service as seg

DISCLAIMER = "AI-generated preliminary report. Not a confirmed diagnosis. Clinical review required."
FINDING_LABELS = {"enhancement": "Contrast enhancement", "dark_centre": "Dark centre (possible necrosis)", "swelling": "Swelling around the tumour", "midline": "Tumour on both sides of the midline", "multifocal": "More than one separate tumour area"}
HISTORY_LABELS = {"seizures": "Seizures", "raised_pressure": "Signs of raised pressure in the head", "focal_deficit": "Focal deficit", "cognitive_change": "Change in thinking or behavior", "altered_consciousness": "Altered consciousness",
                  "rapid_worsening": "Rapid worsening", "prior_cancer": "Previous cancer elsewhere", "fever_infection": "Fever or recent infection", "immunosuppression": "Weakened immune system",
                  "prior_surgery": "Previous brain surgery", "prior_radiotherapy": "Previous brain radiotherapy", "recent_radiotherapy": "Radiotherapy ended within 3 months", "prior_chemotherapy": "Previous chemotherapy", "steroids_now": "Taking steroids", "diabetes": "Diabetes"}
VALUES = (("tissue", "Tissue result"), ("idh", "IDH"), ("codel_1p19q", "1p/19q codeletion"), ("mgmt", "MGMT promoter"), ("cdkn2ab", "CDKN2A/B"), ("kps", "Karnofsky score"), ("liver", "Liver function"), ("kidney", "Kidney function"),
          ("blood_count", "Blood count"), ("medications", "Medications"), ("allergies", "Allergies"), ("weight_kg", "Weight (kg)"))


PROVENANCE = {"synthetic_demo": "SYNTHETIC DEMONSTRATION DATA. Fictional patient, computer-generated scan.",
              "public_demo": "DEMONSTRATION DATA. Public research scan (Medical Segmentation Decathlon, CC-BY-SA 4.0). The patient details are fictional.",
              "public_demo_lumiere": "DEMONSTRATION DATA. Public hospital scan (LUMIERE, CC0). The patient details are fictional.",
              "simulated_mri": "DEMONSTRATION DATA. Public research scan sent by a simulated MRI machine. The patient details are fictional.",
              "received": "Received from a hospital machine over the network"}


ORIGIN = {"live": "The AI results are live model output.", "prepared": "The AI results were prepared in advance with the same workflow and models.", "none": "No AI model outlined this scan."}


def history_lines(h: dict) -> list[str]:
    out = [f"{label}: {'yes' if h[k] else 'no'}" for k, label in HISTORY_LABELS.items() if h.get(k) is not None]
    return out + [f"{label}: {h[k]}" for k, label in VALUES if h.get(k) not in (None, "")]


def build_content(db, job_id: str, st: dict) -> dict:
    from agents.nodes import as_dict
    from app.models import ClinicalHistory

    j = db.get(Job, job_id)
    s, case, res = db.get(Study, j.study_id), db.get(PatientCase, j.case_id), j.result
    ser, sg = seg.primary(db, s.id), seg.latest(db, s.id)
    hist = db.scalar(select(ClinicalHistory).where(ClinicalHistory.case_id == case.id).order_by(ClinicalHistory.created_at.desc()).limit(1))
    allr = list(db.scalars(select(Lesion).where(Lesion.segmentation_id == sg.id).order_by(Lesion.label)))
    les = [as_dict(x) for x in allr if x.review != "rejected"]
    clinician = db.get(User, j.created_by)
    treat = list(db.scalars(select(TreatmentItem).where(TreatmentItem.job_id == job_id)))
    ix = get_index(db)
    ids = {c for t in treat if t.status != "rejected" for c in t.citations} | {c for d in res.get("differential", []) for k in ("supporting", "conflicting", "needed") for x in d[k] for c in x["citations"]}
    ids |= set(res.get("assessment", {}).get("citations", [])) | {c for i in (res.get("diagnosis_steps") or {}).get("items", []) for c in i["citations"]}
    docs = sorted({ix.chunk(c)[0].id for c in ids if ix.chunk(c)})
    mine, answers = res.get("doctor_findings") or {}, (res.get("signs") or {}).get("answers") or {}
    signs = [{"key": k, "label": label, "ai": answers[k]["state"], "measure": answers[k].get("measure"), "clinician": mine.get(k), "changed": k in mine} for k, label in FINDING_LABELS.items() if k in answers]
    flat = not ser.is_volume
    found, change = res.get("assessment") or {}, res.get("comparison")
    n = f"{len(les)} area{'s' if len(les) != 1 else ''}"
    if les and flat:
        imp = (f"Suspected brain tumour: {n} outlined in one picture. The largest covers {max(x['features'].get('share_pct', 0) for x in les):.1f}% of the head shown ({les[0]['location']}). "
               f"Its real size is unknown, because a picture has no scale. {found.get('statement', '')}")
    elif les:
        big = max(les, key=lambda x: x["volume_ml"])
        imp = f"Suspected brain tumour: {n} outlined, {sum(x['volume_ml'] for x in les):.2f} mL in total. The largest is {big['max_diameter_mm']:.0f} mm across ({big['location']}). {found.get('statement', '')}"
    else:
        imp = "No tumour area is outlined. This does not exclude disease."
    if change:
        imp += f" Compared with the scan of {change['earlier_date']}: {change['summary']}"
    det = res.get("detection", {})
    limits = [i["text"] for i in s.quality.get("issues", [])]
    if res.get("brain_mask", {}).get("method") == "heuristic":
        limits.append("The brain outline is approximate, because no validated skull-stripping model is installed.")
    if det.get("available") and flat:
        limits.append("The picture network was trained and tested on pictures from public research collections. Its accuracy on other pictures is unknown.")
    elif det.get("available"):
        limits.append("The main model was trained and tested only on gliomas from one public research dataset. The models cannot tell a glioma from another kind of lesion, and their accuracy on this scanner is unknown.")
        if any(m["name"].startswith("nnunet") for m in det.get("models", [])):
            limits.append("The second opinion comes from a published nnU-Net (BAMF Health, CC BY 4.0) that learned from 1,251 glioma patients." + (" It may have seen this demo patient before, so its agreement proves little here." if s.provenance == "public_demo" else ""))
    limits += det.get("skipped", [])
    if det.get("available") and not flat and len(det.get("series", [])) < 4:
        limits.append(f"The AI used only {', '.join(det['series'])}. It is more accurate with all four series (T1, T1 after contrast, T2, FLAIR).")
    if det.get("ood", {}).get("out_of_distribution"):
        limits.append("This scan differs from the training data, so model output is unreliable.")
    return {
        "disclaimer": DISCLAIMER,
        "provenance": PROVENANCE.get(s.provenance, "Uploaded study").rstrip("."),
        "origin": ORIGIN["prepared" if res.get("prepared") else "live" if (res.get("detection") or {}).get("available") else "none"],
        "assessment": found, "comparison": change,
        "patient": {"id": case.pseudonym, "age": case.age, "sex": case.sex, "history": history_lines(hist.data) if hist else [], "study_date": s.study_date, "modality": s.modality,
                    "clinician": clinician.name if clinician else "Not recorded", "automatic": j.created_by == "system:receiver"},
        "imaging": {"sequence": ser.sequence, "available": s.quality.get("available", []), "missing": s.quality.get("missing", []), "quality": s.quality.get("rating"),
                    "dims": ser.dims, "spacing_mm": [round(x, 2) for x in ser.spacing], "limitations": limits},
        "findings": {"picture": flat, "lesions": les, "rejected": sum(x.review == "rejected" for x in allr), "edema_ml": sg.edema_ml if les else 0.0, "imaging_signs": [] if flat else signs,
                     "segmentation_version": sg.version, "segmentation_source": sg.source, "models": det.get("models", []), "agreement_dice": det.get("agreement_dice"), "second_look": det.get("second_look", False)},
        "impression": imp, "differential": res.get("differential", []), "diagnosis_steps": res.get("diagnosis_steps"),
        "missing_information": st.get("missing_info", []), "safety": res.get("safety", {}).get("issues", []),
        "treatment_ids": [t.id for t in treat], "clinician_comments": "",
        "references": [source_of(ix.docs[d]) for d in docs],
    }
