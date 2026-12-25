# Known limitations and research roadmap

## Status of each part

| Part | Status |
|---|---|
| Upload, identifier removal, quality checks | Live |
| Tumour outline, spread, second opinion, attention map | Live inference on MRI. **Our main model was trained on real gliomas from one public dataset only.** The second opinion is a published pretrained nnU-Net, not trained by us |
| Five findings: enhancement, dark centre, swelling, both sides of the midline, separate areas | Measured on the outline with fixed rules, changed by the doctor where wrong |
| 3D model | Built from the uploaded scan and the outline |
| Coordinator, 16 agents, early stops, audit log | Live |
| Wording of the draft | Fixed sentences filled with the measurements. Optional: a language model on the same computer words it, and its text is thrown away if a fact is changed. The model is not included here. See [Deployment](10-deployment.md) |
| Finished analyses in DEMO-001 and DEMO-006 | Prepared in advance with the same workflow, and labelled so |
| Guidance | 10 source cards we wrote from named papers, with links. Not the full guidelines |
| Other possible causes | Fixed rules with sources. No probabilities |
| Demo patients | Fictional details on public research scans, plus one computer-generated scan without a tumour |
| Urdu and Roman Urdu text | Fixed templates. **Not yet checked by a clinician who speaks the language** |
| Single PNG or JPEG picture | **Experimental.** Live outline by a third network trained on public pictures. It wrongly marks about 1 in 4 pictures without a tumour. No size, volume, 3D view or five findings, because a picture has no scale |
| CT, meningiomas, metastases | Planned for later. NEO reads brain MRI only |
| Receiving scans over DICOM | Live, **shown only with our own simulated MRI machine**. Never tried with a real scanner or hospital system |
| Doctor feedback and the export for training | Live. **No model has been retrained on it yet.** Retraining and the comparison of versions are planned |
| Email, DICOMweb, laboratory results (FHIR), federated learning | Not built |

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
- NVIDIA GPUs and Windows were not tested. The Docker stack with PostgreSQL builds, starts and answers in the automatic tests on GitHub (24 December 2026). No scan was analysed there.
- No CT model, face removal, DICOMweb, FHIR or federated learning.
- Receiving scans: MRI images in single-frame, uncompressed DICOM only. The connection is not encrypted and a machine is recognised only by its name, so it listens to this computer only unless you change that. The patient ID sent by the machine must equal the case code. A scan still arriving when NEO stops must be sent again.
- The overlap on the **AI feedback** page looks higher than in an independent test, because doctors start from the AI's outline.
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
