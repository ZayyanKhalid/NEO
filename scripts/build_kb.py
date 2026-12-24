"""Writes knowledge_base/cards/*.json. Text is paraphrased from the cited source; `read_level` states what was actually read."""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "knowledge_base" / "cards"
V = "2026-12-23"


def doc(id, title, org, year, url, kind, read_level, license, chunks, status="current", superseded_by=None, region="international"):
    OUT.mkdir(parents=True, exist_ok=True)
    d = dict(id=id, title=title, organisation=org, year=year, url=url, kind=kind, read_level=read_level, license=license, status=status,
             superseded_by=superseded_by, region=region, verified_on=V, chunks=[dict(id=f"{id}#{i+1}", topics=t, text=x) for i, (t, x) in enumerate(chunks)])
    (OUT / f"{id}.json").write_text(json.dumps(d, indent=1, ensure_ascii=False))


EANO = "full text (Europe PMC, PMC7904519)"
doc("eano-glioma-2021", "EANO guidelines on the diagnosis and treatment of diffuse gliomas of adulthood", "European Association of Neuro-Oncology (Weller M et al., Nat Rev Clin Oncol)", 2021,
    "https://doi.org/10.1038/s41571-020-00447-z", "guideline", EANO, "CC BY 4.0", [
    (["imaging", "mri", "diagnosis", "perfusion", "pet", "contrast"], "MRI without and with a gadolinium-based contrast agent is the first choice of imaging. It should include T2, FLAIR and 3D T1 before and after contrast. Perfusion MRI and amino acid PET can help find the best spot for tissue sampling."),
    (["diagnosis", "tissue", "biopsy", "surgery"], "Treatment decisions in glioma are based on a tissue diagnosis that includes the relevant molecular markers. Going without tissue should be avoided unless a biopsy is too risky or the outlook is very unfavourable."),
    (["examination", "metastasis", "differential", "cancer"], "The physical examination of a patient with a brain tumor looks for cancer elsewhere in the body, to separate primary brain tumors from metastases, and for reasons against neurosurgery."),
    (["referral", "multidisciplinary", "tumor board", "neurosurgery", "specialist"], "Management before surgery should involve a multidisciplinary discussion, ideally a dedicated tumor board, with paediatric oncology as needed. Surgery should take place in specialist centres that treat many patients."),
    (["idh", "atrx", "molecular", "markers", "diagnosis", "testing"], "Immunohistochemistry for mutant IDH1 R132H and for nuclear ATRX should be routine in the assessment of diffuse gliomas. If it is negative for IDH1 R132H, IDH1 and IDH2 sequencing is advised in WHO grade 2 and 3 gliomas and in glioblastomas of patients under 55 years."),
    (["1p/19q", "codeletion", "idh", "oligodendroglioma", "molecular", "testing"], "1p/19q codeletion status should be determined in all IDH-mutant gliomas that keep nuclear ATRX expression."),
    (["mgmt", "methylation", "temozolomide", "glioblastoma", "elderly", "testing"], "MGMT promoter methylation status should be determined in glioblastoma, especially in elderly or frail patients, to help decide on temozolomide."),
    (["cdkn2a", "idh", "astrocytoma", "grade", "testing"], "Homozygous deletion of CDKN2A/B should be looked for in IDH-mutant astrocytomas. It marks WHO grade 4."),
    (["corticosteroid", "steroid", "edema", "lymphoma", "surgery"], "Before surgery, corticosteroids can be given to reduce tumor edema that causes symptoms, unless primary cerebral lymphoma or an inflammatory lesion is suspected."),
    (["surgery", "resection", "neurosurgery"], "Surgery aims to remove as much tumor as is safely feasible. Preventing new permanent neurological deficits has priority over the extent of resection. If resection is not safely feasible, a stereotactic biopsy should be performed."),
    (["glioblastoma", "treatment", "radiotherapy", "temozolomide", "standard of care"], "For IDH-wild-type glioblastoma in patients under 70 years with a Karnofsky score above 70, the standard of care is resection as feasible or biopsy, then involved-field radiotherapy with concomitant and maintenance temozolomide."),
    (["glioblastoma", "elderly", "treatment", "radiotherapy", "temozolomide", "mgmt"], "Elderly patients with glioblastoma who are not candidates for combined temozolomide and radiotherapy should be treated according to MGMT promoter methylation status, with radiotherapy or temozolomide alone."),
    (["astrocytoma", "idh", "treatment", "radiotherapy", "chemotherapy"], "For IDH-mutant astrocytoma that needs further treatment, the standard is resection as feasible or biopsy, then involved-field radiotherapy and maintenance chemotherapy: PCV for WHO grade 2 and temozolomide for WHO grade 3."),
    (["oligodendroglioma", "codeletion", "treatment", "radiotherapy", "chemotherapy"], "Patients with IDH-mutant, 1p/19q-codeleted oligodendroglioma should be treated with radiotherapy followed by PCV chemotherapy; for WHO grade 2 this applies when further treatment is needed."),
    (["seizure", "epilepsy", "anticonvulsant", "surgery"], "Patients who have had epileptic seizures should receive anticonvulsant medicine before surgery."),
    (["corticosteroid", "steroid", "edema", "caution"], "Steroids should not be given for edema that causes no or minimal symptoms, and should be tapered as soon as possible. Steroid use was linked to shorter survival in three large glioblastoma cohorts."),
    (["temozolomide", "chemotherapy", "blood", "liver", "kidney", "monitoring"], "Normal blood, liver and kidney tests and exclusion of major heart or lung disease or infection are required before and during most medicines for glioma. The main dose-limiting side effect of temozolomide is bone marrow suppression, notably low platelets."),
    (["follow-up", "mri", "monitoring", "interval", "progression"], "After treatment ends, MRI every 2 to 6 months at first is common practice, depending on the tumor type. If progression is suspected, a control MRI within 4 to 8 weeks might be reasonable to confirm it."),
    (["palliative", "supportive", "performance", "karnofsky", "referral"], "A focus on supportive and palliative care is appropriate for glioblastoma patients with large or multifocal tumors and a low Karnofsky score. All glioma patients should be offered counselling and palliative care expertise."),
])
doc("rano-2023", "RANO 2.0: update to the Response Assessment in Neuro-Oncology criteria for high- and low-grade gliomas in adults", "Wen PY et al., J Clin Oncol", 2023,
    "https://doi.org/10.1200/JCO.23.01059", "research definition", "abstract", "abstract only", [
    (["follow-up", "baseline", "radiotherapy", "mri", "response"], "In newly diagnosed glioma, the MRI after radiotherapy, not the one after surgery, is the baseline for later comparison."),
    (["pseudoprogression", "radiotherapy", "follow-up", "progression", "mri"], "Pseudoprogression is common in the 12 weeks after radiotherapy. In that period, progression has to be confirmed with a repeat MRI or with tissue. These criteria were written for clinical trials."),
])
doc("sno-eano-seizure-2021", "SNO and EANO practice guideline update: anticonvulsant prophylaxis in patients with newly diagnosed brain tumors", "Walbert T et al., Neuro-Oncology", 2021,
    "https://doi.org/10.1093/neuonc/noab152", "guideline", "abstract with recommendations", "abstract only", [
    (["seizure", "prophylaxis", "antiepileptic", "anticonvulsant", "epilepsy"], "Patients with a newly diagnosed brain tumor who have not had a seizure should not be prescribed antiepileptic drugs to lower the risk of seizures (level A)."),
    (["seizure", "prophylaxis", "surgery", "antiepileptic"], "For brain tumor patients having surgery, evidence is insufficient to recommend antiepileptic drugs to prevent seizures around the operation (level C)."),
])
doc("pk-hgg-2024", "Consensus guidelines for the management of adult high-grade gliomas for low and middle-income countries", "Enam SA et al., J Pak Med Assoc", 2024,
    "https://doi.org/10.47391/JPMA.S3.GNO-12", "guideline", "abstract only; the recommendations were not read", "abstract only", [
    (["pakistan", "glioma", "guideline", "low-income"], "A Pakistani consensus guideline adapts international advice on diagnosing, treating and following up adult high-grade glioma to local resources. Its recommendations are not loaded here, so open the source."),
], region="PK")
doc("who-cns5-2021", "The 2021 WHO Classification of Tumors of the Central Nervous System: a summary", "Louis DN et al., Neuro-Oncology", 2021,
    "https://doi.org/10.1093/neuonc/noab106", "guideline", "abstract", "abstract only", [
    (["classification", "who", "grade", "molecular", "diagnosis"], "The fifth WHO classification, published in 2021, gives molecular tests a larger role alongside histology and asks for integrated diagnoses and layered reports."),
])
doc("eano-meningioma-2021", "EANO guideline on the diagnosis and management of meningiomas", "Goldbrunner R et al., Neuro-Oncology", 2021,
    "https://doi.org/10.1093/neuonc/noab150", "guideline", "abstract", "abstract only", [
    (["meningioma", "diagnosis", "mri", "biopsy"], "A provisional diagnosis of meningioma is usually made on MRI. A definite diagnosis needs tissue. Many patients without symptoms can be managed by watching and repeating scans."),
])
doc("xu-2014", "Can diffusion-weighted imaging be used to differentiate brain abscess from other ring-enhancing brain lesions? A meta-analysis", "Xu XX et al., Clin Radiol", 2014,
    "https://doi.org/10.1016/j.crad.2014.04.012", "review", "abstract", "abstract only", [
    (["abscess", "dwi", "diffusion", "differential", "ring-enhancing", "tumor"], "Pooling 11 studies, diffusion-weighted MRI told brain abscess from other cystic brain lesions with a sensitivity of 0.95 and a specificity of 0.94."),
])
doc("parry-2018", "Evaluation of intracranial tuberculomas using DWI, MR spectroscopy and SWI", "Parry AH et al., Br J Radiol", 2018,
    "https://doi.org/10.1259/bjr.20180342", "study", "abstract", "abstract only", [
    (["differential", "swi", "glioma", "metastasis", "tumor"], "In 116 patients, a complete, regular dark peripheral ring on SWI was seen in 58% of tuberculomas and in none of the malignant lesions."),
    (["differential", "dwi", "adc", "glioma", "metastasis", "tumor"], "Apparent diffusion coefficient did not differ significantly between tuberculomas and metastases or high-grade gliomas, so diffusion imaging offered no clear advantage."),
    (["differential", "spectroscopy", "glioma", "metastasis", "tumor"], "The choline/creatine ratio was lower in tuberculomas (1.36) than in malignant lesions (2.63)."),
])
doc("indoria-2024", "Radiomics features for the discrimination of tuberculomas from high grade gliomas and metastasis", "Indoria A et al., Neuroradiology", 2024,
    "https://doi.org/10.1007/s00234-024-03435-7", "study", "abstract", "abstract only", [
    (["differential", "tumor", "glioma", "metastasis", "tuberculoma"], "Tuberculomas show variable MRI signal that overlaps with glioma and metastasis on conventional imaging. An accurate diagnosis can prevent unnecessary neurosurgical excision."),
])
FDA = "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid="
doc("label-dexamethasone", "Dexamethasone tablets, US prescribing information", "US FDA label (openFDA)", 2025, FDA + "01cfaa3e-5e30-18fa-e063-6394a90a084e", "drug label", "contraindications and interactions", "public domain", [
    (["dexamethasone", "corticosteroid", "steroid", "fungal", "contraindication", "diabetes"], "Dexamethasone is contraindicated in systemic fungal infection. Corticosteroids can raise blood glucose, so diabetes treatment may need adjusting."),
])
print(len(list(OUT.glob("*.json"))), "documents")
