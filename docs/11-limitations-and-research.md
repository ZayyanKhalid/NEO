# Known limitations and research roadmap

## Limitations
**Clinical**
- The networks learned from gliomas in one public dataset. They were tested on other patients from the same dataset. On 36 scans from a hospital in Bern they were compared with software outlines, not with experts.
- **They cannot tell a glioma from a metastasis, lymphoma or infection,** and may outline any of them as a tumour.
- Every training scan has a tumour, so false alarms on healthy brains were not measured.
- They give no tumour type and no grade. Those need tissue and molecular tests.
- Meningiomas, tumours of the pituitary and skull base, children's tumours and scans after surgery are outside the training data. **After surgery the outlines were often poor.**
- A change in volume did not always match how experts rated the same patient.
- A much larger pretrained nnU-Net agreed better with the reference on the Bern scans. NEO uses it as the second opinion, not as the main model.
- That nnU-Net may have learned from our test patients and from the patients in DEMO-001 to DEMO-004. Its agreement on those scans proves little.
- **Single pictures** give an outline only. **Experimental.** On pictures without a tumour it wrongly marked 36 of 152. The picture network was tested on public pictures of three tumour types, mostly T1 after contrast. Screenshots with text, photos of a screen and other tumour types were not tested.
- "Swelling" can also hold tumour cells. A "dark centre" is not proof of dead tissue.
- Thresholds for quality, change (20%), the five findings and input checks are engineering defaults.
- Tumour locations are approximate regions based on position, not on an anatomical atlas.
- The brain outline is a simple method when no skull-stripped scan is supplied.

**Data and language**
- The library has 10 cards. Only the European glioma guideline (2021) was read in full. The others were read as abstracts, including the Pakistan consensus guideline on high-grade glioma.
- The European guideline is from 2021 and predates the current WHO classification. Newer treatments may be missing.
- The follow-up comparison accepts an alignment when the brains overlap by 0.965 or more. This was set on 38 pairs of research scans whose brain outlines had been cleaned by experts. Hospital scans may be refused more often.
- No professional translator has reviewed the Urdu or Roman Urdu.

**Technical**
- Docker, PostgreSQL, NVIDIA GPUs and Windows were not tested.
- No CT model, face removal, DICOMweb, FHIR or federated learning.
- No email service. Rate limits and workflow checkpoints live on one machine.
- Text inside images may be missed.

## Research roadmap
| Step | Question | Passes when |
|---|---|---|
| 1 | Do clinicians understand the output? | Usability test with at least 8 clinicians finds no unresolved safety problem |
| 2 | Does it work on scans from another hospital? | Performance is measured against two readers, with ranges |
| 2b | What does it do with metastases, infections and healthy brains? | False alarms are counted on confirmed cases of each |
| 3 | Is its doubt useful? | High uncertainty predicts real errors |
| 4 | Does it help? | A reader study compares time and accuracy with and without it |
| 5 | Is it safe in use? | A prospective silent trial with ethics approval |
| 6 | Can hospitals learn together? | Federated training matches central training without moving images |

Effects on survival, disability or time to diagnosis are **hypotheses**. No evidence exists yet.
