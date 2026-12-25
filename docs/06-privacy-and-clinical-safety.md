# Privacy and clinical safety plan

## Intended use
To help qualified clinicians review brain imaging for research and demonstration. It is **not** for diagnosis, treatment decisions, emergencies, screening or use by patients on their own.

## Clinical hazards

| Hazard | Control | What remains |
|---|---|---|
| A tumour is missed | "Does not exclude disease" on every empty result. A clinician views the images | Miss rate in patients is unknown |
| Something else is accepted as tumour | One screen shows the outline on the scan, the flags, uncertainty, second-model overlap and other causes. Any area can be taken out. Approval needs a tick that the scan was checked | One signature covers everything, so a doctor may agree too easily. This needs a reader study |
| The model is unsure and nobody notices | A second look, then an early stop that needs a written reason to pass. The reason stays as a flag on the final screen | The limits were set on 30 validation patients. The model check noticed only 3 of the 6 poor outlines there |
| Output is read as a tumour diagnosis | No probability, type or grade anywhere. "Tissue is needed" beside every result. Fixed explanation order. Wording check blocks definite claims | |
| Unsafe treatment text | Guideline summaries only, no doses, sources attached, any item can be taken out before signing | The library may be out of date |
| Left and right are swapped | One orientation on load, direction letters on every view, tests with an off-centre lesion | |
| Wrong measurement | Voxel volumes, tests against known shapes, block if the report and record differ | Diameter is not validated against expert readings |
| Growth after radiotherapy read as failure | The comparison states that pseudoprogression is possible | |
| Steroids given before a lymphoma is ruled out | A source card warns about this whenever a tumour area is outlined | |
| Old guidance | Status and date on every source. Replaced sources are labelled | Someone must maintain the library |
| A language model invents something | It may only word measured facts, runs on the same computer, and its text is thrown away if it adds or omits a fact. Off by default | The check cannot catch every misleading phrase |
| A patient acts alone | A clinician releases every summary. It contains no diagnosis or medicine advice | Translation is not reviewed |

## Privacy

| Stage | What happens |
|---|---|
| Collect | Case code, age and sex. No name field exists for patients |
| Consent | Needed before upload. Recorded per purpose, can be withdrawn, every change is kept |
| Upload | DICOM fields go through an allow-list. Private tags are dropped. UIDs are replaced. The original file is deleted |
| Receive from a machine | Only listed machines can connect. The first image is checked, so a scan of an unknown patient or without consent is not kept. Images of two patients never mix. The typed patient ID is not stored or logged. The simulated machine is off in production and sends only to fictional cases |
| Text in pixels | A simple detector stops suspicious images for a doctor. On 140 public pictures it found every name or number we added in a corner, and stopped 14 pictures for no clear reason. **It can miss text, above all text written over the head** |
| Faces | **Not removed.** A 3D head scan can identify a person |
| Store | Images, notes and reports are encrypted with AES-256-GCM |
| Use | Role and hospital checks on every request, and an audit entry |
| Share | One approved report to one named clinician |
| Training | Only approved scans with the patient's separate permission can be exported. Names, case codes and dates are left out. **The shape of the face remains** |
| Outside services | None by default |
| Delete | A clinician confirms by typing the case code. Files are removed; the audit entry stays |

## Before any real patient data
1. Ethics approval and a data protection assessment.
2. An independent security test.
3. Face removal, plus a checked process for text in images.
4. A written policy, starting from the [template](privacy-policy-template.md).
5. A clinical safety officer who owns the hazard table.

No compliance with HIPAA, GDPR, ISO 13485, IEC 62304 or any medical-device rule is claimed.
