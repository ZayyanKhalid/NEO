# Technical feasibility assessment

**Conclusion.** The full workflow is feasible as a research prototype. Outlining gliomas on MRI is feasible with public data. Telling a glioma from other lesions, or giving a type or grade, is not feasible with the data we have.

| Part | Feasible now? | Why |
|---|---|---|
| Upload, de-identification, viewer, 3D | Yes, built | Standard formats and geometry |
| Agent workflow with one doctor review | Yes, built | Deterministic steps, stored state |
| Tumour outline on MRI | Yes, tested on held-back patients | Networks trained on 206 patients of a public glioma dataset. Not tested in a hospital |
| Telling glioma from metastasis, lymphoma or infection | No | The dataset holds only gliomas. The software never attempts it |
| Tumour type or grade | No | Needs tissue and molecular tests |
| CT analysis | No | The dataset holds only MRI. CT can be viewed and outlined by hand |
| Guideline support | Yes, limited | A small library of 10 source cards, not a full guideline service |
| Follow-up comparison | Yes, built | Rigid registration and overlap matching. Not checked against expert readings |
| Federated learning, PACS, hospital records | Later | Need partner hospitals |

## Limits of the build machine
The project was built on an Apple M4 laptop with 16 GB of memory, so the networks are small. Docker and PostgreSQL were not available, so the app runs on SQLite there. The Docker stack with PostgreSQL builds and starts in the automatic tests on GitHub.

## Main risks
1. **Clinical.** A clinician may trust an outline that marks an abscess or a normal vessel as tumour. The app repeats this limit, requires a decision on every marked area, and gives no probability of disease.
2. **Data.** Validation needs ethics approval, consent and at least two hospitals.
3. **Regulatory.** Software that marks lesions is likely to count as a medical device in many countries. No regulatory work has been done.
4. **Operations.** Losing the encryption key makes stored data unreadable.
