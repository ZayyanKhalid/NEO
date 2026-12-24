"""Independent checks over everything the other agents wrote."""
import re

from clinical_rag.index import Index, scan_injection, verify_claim

DEFINITIVE = re.compile(r"\b(confirm(s|ed)?|diagnostic of|proves?|definitely|certainly)\b[^.]{0,40}\b(tumou?r|cancer|glio|metasta|lymphoma|meningioma|abscess|tubercul)|\bpatient has (a |an )?(brain )?(tumou?r|cancer|glioma|glioblastoma|metastas[ei]s|lymphoma)\b", re.I)
NEGATED = re.compile(r"\b(not|cannot|can't|never|no)\b[^.]{0,40}$", re.I)
DOSE = re.compile(r"\b\d+(\.\d+)?\s?(mg|g|mcg|ml)\s?/\s?(kg|day|dose)|\b\d+\s?mg\b", re.I)


def definitive(text: str) -> bool:
    return any(not NEGATED.search(text[max(0, m.start() - 60):m.start()]) for m in DEFINITIVE.finditer(text))


def review(ix: Index, *, treatment: list[dict], differential: list[dict], narrative: list[str], lesions_reported: list[dict], lesions_db: list[dict], flags: dict, notes: str = "") -> dict:
    issues, blocked = [], []
    add = lambda sev, code, text: issues.append({"severity": sev, "code": code, "text": text})  # noqa: E731
    checked = 0
    for i, t in enumerate(treatment):
        checked += 1
        probs = verify_claim(ix, t["text"], t["citations"])
        hard = [p for p in probs if "superseded" not in p]
        if DOSE.search(t["text"]):
            hard.append("contains a dose, which this system must not suggest")
        if hard:
            blocked.append(i)
            add("block", "unsupported_treatment", f"A guideline item had no support: {'; '.join(hard)}.")
        elif probs:
            add("warn", "superseded_source", f"A treatment item cites an older edition: {'; '.join(probs)}.")
    for d in differential:
        for s in d["supporting"] + d["conflicting"] + d["needed"]:
            if s["citations"]:
                checked += 1
                for p in verify_claim(ix, s["text"], s["citations"]):
                    if "citation" in p or "numbers" in p:
                        add("block", "unsupported_differential", f"{d['name']}: {p}.")
                        s["withheld"] = True
        for k in ("supporting", "conflicting", "needed"):
            d[k] = [s for s in d[k] if not s.get("withheld")]
    for t in narrative:
        if definitive(t):
            add("block", "definitive_language", "Text that states a confirmed diagnosis was found and must be changed.")
    if scan_injection(notes):
        add("warn", "embedded_instruction", "The clinical notes hold text that looks like an instruction to the system. It was not acted on.")
    a = {(x["label"], x["volume_ml"], x["max_diameter_mm"]) for x in lesions_reported}
    if a != {(x["label"], x["volume_ml"], x["max_diameter_mm"]) for x in lesions_db}:
        add("block", "measurement_mismatch", "Measurements in the draft do not match the stored segmentation.")
    if flags.get("ood"):
        add("warn", "out_of_distribution", "The scan differs from the data the models were trained on. Model output is unreliable here.")
    if flags.get("disagreement"):
        add("warn", "model_disagreement", "The two models disagree about where the tumour is.")
    if flags.get("uncertain"):
        add("warn", "high_uncertainty", "The model is unsure about at least one marked area.")
    if flags.get("experimental"):
        add("warn", "experimental_picture", flags["experimental"])
    if flags.get("operated"):
        add("warn", "after_surgery", "This patient had brain surgery. The models learned only from scans before surgery, so check the outline around the cavity with extra care.")
    if flags.get("missing_info"):
        add("warn", "missing_information", f"Missing clinical information: {', '.join(flags['missing_info'])}.")
    if flags.get("urgent"):
        add("urgent", "urgent_review", flags["urgent"])
    if flags.get("no_national_guideline"):
        add("info", "national_guideline", "Only the abstract of the Pakistan consensus guideline on high-grade glioma is loaded. Check the full text and local policy.")
    return {"checked_claims": checked, "issues": issues, "blocked_treatment": blocked, "passed": not any(i["severity"] == "block" for i in issues)}
