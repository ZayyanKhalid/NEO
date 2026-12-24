"""Deterministic clinical logic. Statements about medicine always carry a knowledge-base citation."""

GLIOMA = ("glioblastoma", "astrocytoma", "oligodendroglioma", "glioma, type not settled")


def diagnosis_steps(h: dict, sequences: list[str]) -> dict:
    """What an integrated diagnosis still needs. A checklist, not a score: nothing here says which tumour it is."""
    known = lambda k: h.get(k) not in (None, "", "unknown")  # noqa: E731
    tissue, idh = h.get("tissue"), h.get("idh")
    have = [s for s in ("T1", "T1CE", "T2", "FLAIR") if s in sequences]
    items = []

    def add(label, state, detail, *cites):
        items.append({"label": label, "state": state, "detail": detail, "citations": list(cites)})

    add("MRI before and after contrast, with T2 and FLAIR", "done" if len(have) == 4 else "open", f"In this study: {', '.join(have) or 'none identified'}.", "eano-glioma-2021#1")
    add("Tissue from surgery or biopsy", "done" if tissue in (*GLIOMA, "other tumor", "not a tumor") else "open", f"Recorded result: {tissue}." if known("tissue") else "Not recorded.", "eano-glioma-2021#2")
    if tissue in ("other tumor", "not a tumor"):
        return {"items": items, "open": [i["label"] for i in items if i["state"] == "open"], "note": "The recorded tissue result is not a glioma, so glioma marker tests are not listed."}
    add("IDH mutation status", "done" if known("idh") else "open", f"Recorded: {idh}." if known("idh") else "Not recorded.", "eano-glioma-2021#5")
    if idh != "wild-type":
        add("1p/19q codeletion, if IDH is mutant and ATRX is retained", "done" if known("codel_1p19q") else "open", f"Recorded: {h['codel_1p19q']}." if known("codel_1p19q") else "Not recorded.", "eano-glioma-2021#6")
        add("CDKN2A/B deletion, if it is an IDH-mutant astrocytoma", "done" if known("cdkn2ab") else "open", f"Recorded: {h['cdkn2ab']}." if known("cdkn2ab") else "Not recorded.", "eano-glioma-2021#8")
    if idh != "mutant":
        add("MGMT promoter methylation, if it is a glioblastoma", "done" if known("mgmt") else "open", f"Recorded: {h['mgmt']}." if known("mgmt") else "Not recorded.", "eano-glioma-2021#7")
    return {"items": items, "open": [i["label"] for i in items if i["state"] == "open"], "note": "The scan cannot give the tumour type or grade. The diagnosis combines tissue and molecular tests."}


def assessment(lesions: list[dict], edema_ml: float, shown: dict, picture: bool = False) -> dict:
    """What the scan shows, as a suspected finding. It never names a tumour type and gives no likelihood."""
    n = len(lesions)
    areas = f"{n} area{'s' if n != 1 else ''}"
    if not lesions:
        return {"observations": ["No tumour area is outlined."], "assessment": "nothing suspected", "statement": "This does not exclude disease.", "citations": ["eano-glioma-2021#1"]}
    if picture:
        return {"observations": [f"{areas} outlined in one picture.", "Swelling is not outlined on single pictures."], "assessment": "suspected brain tumour",
                "statement": "This is a suspected finding, not a diagnosis. The AI outlines areas that look like the gliomas, meningiomas and pituitary tumours it was trained on. It cannot say which one it is, or tell them from a metastasis or an infection. One picture shows only part of the brain, so a full MRI and tissue are needed for a diagnosis.",
                "citations": ["eano-glioma-2021#1", "eano-glioma-2021#2"]}
    big = max(lesions, key=lambda x: x["volume_ml"])
    obs = [f"{areas} outlined, {sum(x['volume_ml'] for x in lesions):.1f} mL in total. The largest is {big['max_diameter_mm']:.0f} mm across.",
           f"Swelling or infiltration around it: about {edema_ml:.1f} mL." if edema_ml >= 0.3 else "Little or no surrounding swelling is outlined."]
    seen = [t for k, t in (("enhancement", "takes up contrast"), ("dark_centre", "has a dark centre, which can be dead tissue"), ("midline", "lies on both sides of the midline")) if shown.get(k)]
    if seen:
        obs.append(f"The outlined tissue {', '.join(seen[:-1]) + ' and ' + seen[-1] if len(seen) > 1 else seen[0]}.")
    return {"observations": obs, "assessment": "suspected brain tumour", "citations": ["eano-glioma-2021#2"],
            "statement": "This is a suspected finding, not a diagnosis. The AI outlines tissue that looks like the gliomas it was trained on. It cannot tell a glioma from a metastasis, lymphoma or infection. Tissue is needed for a diagnosis."}


def questions(h: dict, lesions: list[dict], edema_ml: float, followup: bool) -> list[str]:
    """What to look up for this patient. Only fixed phrases, so nothing from the record can reach the search."""
    qs = ["glioma tissue diagnosis biopsy molecular markers"]
    if lesions:
        qs += ["IDH mutation 1p/19q codeletion MGMT promoter methylation testing", "abscess tuberculoma differential ring-enhancing tumour imaging", "seizure prophylaxis antiepileptic drugs brain tumour"]
    if h.get("tissue") in GLIOMA:
        qs.append("glioblastoma radiotherapy temozolomide standard of care")
    if edema_ml >= .3 or h.get("steroids_now"):
        qs.append("corticosteroid steroid tumour edema")
    if h.get("prior_radiotherapy") or followup:
        qs.append("pseudoprogression after radiotherapy follow-up MRI interval")
    return qs


def differential(lesions: list[dict], h: dict, age: int | None, missing_seq: list[str], confirmed: dict | None = None) -> list[dict]:
    """A fixed list in a fixed order. `confirmed` holds what the scan shows: the AI's firm answers, or the doctor's where the doctor corrected them."""
    c = confirmed or {}
    ring = c.get("dark_centre") or any((x["features"] or {}).get("ring_like") for x in lesions)
    flat = any((x["features"] or {}).get("picture") for x in lesions)
    multi = c.get("multifocal") if c.get("multifocal") is not None else len(lesions) > 1
    case = lambda t: {"text": t, "citations": []}  # noqa: E731
    lit = lambda t, *k: {"text": t, "citations": list(k)}  # noqa: E731
    infected = [case(t) for k, t in (("fever_infection", "Fever or a recent infection is recorded."), ("immunosuppression", "A weakened immune system is recorded.")) if h.get(k)]
    out = []

    def add(name, sup, con, need):
        out.append({"name": name, "supporting": sup, "conflicting": con, "needed": need})

    add("Glioma", ([case("The marked area looks like the brain tumours the picture AI was trained on: glioma, meningioma and pituitary tumour." if flat else "The marked area looks like the gliomas the AI was trained on. It was shown no other kind of lesion.")] if lesions else []) +
        ([case("Tumour is marked on both sides of the midline.")] if c.get("midline") else []) + ([case("New seizures are recorded.")] if h.get("seizures") else []),
        ([case("A previous cancer elsewhere is recorded.")] if h.get("prior_cancer") else []) + ([case("The recorded tissue result is not a glioma.")] if h.get("tissue") in ("other tumor", "not a tumor") else []),
        [lit("Tissue diagnosis with the molecular markers that define the type.", "eano-glioma-2021#2", "eano-glioma-2021#5"), lit("Perfusion MRI or amino acid PET can help choose where to take the sample.", "eano-glioma-2021#1")])
    add("Brain metastasis", ([case("A previous cancer elsewhere is recorded.")] if h.get("prior_cancer") else []) + ([case("More than one separate area is marked.")] if multi else []),
        ([case("One connected area is marked.")] if lesions and not multi and not flat else []),
        [lit("Examination for cancer elsewhere in the body.", "eano-glioma-2021#3")])
    add("Primary CNS lymphoma", [case("A weakened immune system is recorded.")] if h.get("immunosuppression") else [], [],
        [lit("If lymphoma is suspected, steroids are not given before surgery.", "eano-glioma-2021#9")])
    add("Meningioma", [case("The marked area looks like the brain tumours the picture AI was trained on, which include meningioma.")] if flat else [], [case("The AI measures tissue inside the brain outline and was not trained on meningiomas.")] if lesions and not flat else [],
        [lit("MRI usually gives the provisional diagnosis; a definite one needs tissue.", "eano-meningioma-2021#1")])
    add("Brain abscess", ([case("A dark centre inside a bright rim can occur.")] if ring else []) + infected, [],
        [lit("Diffusion MRI (DWI), which separated abscess from other cystic lesions well in a review of 11 studies.", "xu-2014#1"), case("Inflammatory markers and a search for a source of infection.")])
    add("Tuberculoma", infected + ([case("A dark centre inside a bright rim can occur.")] if ring else []), [],
        [lit("Tuberculomas can look like glioma or metastasis on ordinary MRI.", "indoria-2024#1"), lit("SWI: a complete, regular dark ring was not seen in malignant lesions in one study.", "parry-2018#1")])
    if h.get("prior_radiotherapy"):
        add("Treatment effect (pseudoprogression)", [case("Previous radiotherapy to the brain is recorded.")] + ([case("It ended within the last 3 months.")] if h.get("recent_radiotherapy") else []), [],
            [lit("Compare with the first scan after radiotherapy and repeat the MRI.", "rano-2023#1", "rano-2023#2")])
    if missing_seq:
        for d in out:
            d["limits"] = f"Not available in this study: {', '.join(missing_seq)}."
    return out


CRITICAL = (("tissue", "Tissue result"), ("kps", "Karnofsky performance score"), ("prior_cancer", "Previous cancer"), ("seizures", "Seizures"), ("medications", "Current medications"), ("allergies", "Allergies"),
            ("liver", "Liver function"), ("kidney", "Kidney function"), ("blood_count", "Blood count"))


def missing_info(h: dict, age) -> list[str]:
    out = [] if age is not None else ["Age"]
    return out + [label for k, label in CRITICAL if h.get(k) in (None, "", "unknown")]


def treatment(h: dict, age: int | None, lesions: int, chunk) -> list[dict]:
    """Select applicable guideline passages. Text is the passage itself, so nothing is asserted beyond the source."""
    items = []

    def add(kind, cid, why=""):
        hit = chunk(cid)
        if hit:
            items.append({"kind": kind, "text": hit[1]["text"], "why": why, "citations": [cid]})

    tissue, idh, codel, kps = h.get("tissue"), h.get("idh"), h.get("codel_1p19q"), h.get("kps")
    child = age is not None and age < 18
    other = tissue in ("other tumor", "not a tumor")
    if child:
        add("referral", "eano-glioma-2021#4", "The patient is under 18. The glioma passages here are written for adults, so a paediatric oncology team is needed.")
    elif lesions:
        add("referral", "eano-glioma-2021#4", "A tumour is suspected.")
    if lesions and tissue not in (*GLIOMA, "other tumor", "not a tumor"):
        add("pathway", "eano-glioma-2021#2", "No tissue result is recorded.")
        add("pathway", "eano-glioma-2021#5", "Tests to plan for if the tissue shows a glioma.")
    if lesions and not other:
        add("pathway", "eano-glioma-2021#10", "If surgery is considered.")
    if tissue in GLIOMA and not child:
        old = age is not None and age >= 70
        if tissue == "glioblastoma" and idh != "mutant":
            if old or (kps is not None and kps <= 70):
                add("pathway", "eano-glioma-2021#12", "Age or performance score is outside the group for the standard combined treatment.")
            else:
                add("pathway", "eano-glioma-2021#11", "Glioblastoma is recorded." + (" Age is not recorded." if age is None else "") + (" The Karnofsky score is not recorded." if kps is None else ""))
            add("pathway", "eano-glioma-2021#7", f"MGMT: {h.get('mgmt') or 'unknown'}.")
        elif tissue == "astrocytoma" or (idh == "mutant" and codel == "no"):
            add("pathway", "eano-glioma-2021#13", "An IDH-mutant astrocytoma is recorded or likely from the markers entered." if idh == "mutant" else "Astrocytoma is recorded. This passage applies only if IDH is mutant.")
        elif tissue == "oligodendroglioma" or codel == "yes":
            add("pathway", "eano-glioma-2021#14", "Oligodendroglioma or a 1p/19q codeletion is recorded.")
    if h.get("seizures"):
        add("pathway", "eano-glioma-2021#15", "Seizures are recorded.")
    elif lesions:
        add("caution", "sno-eano-seizure-2021#1", "No seizure is recorded." if h.get("seizures") is False else "It is not recorded whether the patient has had a seizure.")
    if lesions:
        add("caution", "eano-glioma-2021#9", "Steroids are recorded." if h.get("steroids_now") else "If steroids are considered for swelling.")
        add("caution", "eano-glioma-2021#16", "If steroids are considered for swelling.")
    if h.get("diabetes"):
        add("caution", "label-dexamethasone#1", "Diabetes is recorded.")
    if tissue in GLIOMA and not child:
        add("monitoring", "eano-glioma-2021#17", "Blood count or liver function is recorded as abnormal." if h.get("blood_count") == "abnormal" or h.get("liver") == "impaired" else "Before and during medicine treatment.")
    if h.get("prior_radiotherapy"):
        add("monitoring", "rano-2023#1", "Previous radiotherapy is recorded.")
        add("monitoring", "rano-2023#2", "It ended within the last 3 months." if h.get("recent_radiotherapy") else "Previous radiotherapy is recorded.")
    if lesions and not other:
        add("monitoring", "eano-glioma-2021#18", "Planning the next scan.")
    if kps is not None and kps < 70:
        add("referral", "eano-glioma-2021#19", "The Karnofsky score is below 70.")
    seen, out = set(), []
    for i in items:
        if i["citations"][0] not in seen:
            seen.add(i["citations"][0])
            out.append(i)
    return out
