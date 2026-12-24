# System architecture

```mermaid
flowchart LR
  B[Browser<br/>Next.js, canvas slices, three.js] -->|HTTPS, same origin| P[Reverse proxy]
  P --> F[Next.js server]
  P --> A[FastAPI]
  A --> D[(SQL database<br/>encrypted clinical fields)]
  A --> S[(File store<br/>AES-256-GCM)]
  W[Worker<br/>LangGraph agents] --> D
  W --> S
  W --> M[Two 3D U-Nets and one 2D U-Net<br/>checksum verified]
  W --> K[Guideline index]
  W -.off by default.-> L[Optional language model]
```

The API stores a job as a row in the database. A worker claims it, runs the agents and stops when a doctor is needed. The browser follows the stored state through server-sent events, so the monitor can show only what actually ran.

## The coordinator and its agents

One coordinator agent decides which of the other 16 agents run. No order is written down. Each agent states what it needs and when it would be a waste of time. After every step the coordinator looks at the results, plans again and records its reason (`backend/agents/coordinator.py`).

```mermaid
flowchart TD
  CO((Coordinator)) <--> P[Protect<br/>Privacy and security]
  CO <--> Q[Prepare<br/>Image preparation]
  CO <--> D[Detect and outline<br/>Detection, outline, features,<br/>explainable AI, tumour assessment]
  CO <--> R[Rebuild in 3D<br/>3D reconstruction]
  CO <--> E[Find evidence<br/>Guideline search, other causes,<br/>guideline items]
  CO <--> W[Check and draft<br/>Report writing, claim check]
  CO <--> F[Follow-up<br/>Scan comparison, follow-up,<br/>patient summary]
  CO -->|early stop, only if needed| DR{{Doctor}}
  CO -->|one final review| DR
  DR -->|approve, correct or reject| CO
```

| What happens | What the coordinator does |
|---|---|
| The two models disagree, or the model is unsure about the main area | Has both read the scan again together with its mirror image. If doubt remains, it asks the doctor |
| Nothing is outlined | Leaves out the attention map, other causes and guideline items |
| An earlier approved scan exists | Adds the scan comparison before the doctor sees the draft |
| The claim check finds a statement without a source | Has the draft written again without it, once, then checked again |
| The doctor corrects the outline or a finding | Repeats only the steps that rest on it |
| A step fails | Tries once more, then asks the doctor: try again, go on without it, or stop |

**Early stops.** Consent is missing, a name may be visible, the scan is poor or incomplete, the model is unsure, results conflict, or a step still fails after a retry. Everything else is a flag on the final screen.

| Rule | How it is enforced |
|---|---|
| An agent uses only its own tools | An allow-list in `backend/agents/registry.py`. Any other call raises an error and is logged |
| No agent can approve, prescribe or message a patient | No such tool exists |
| Nothing is final without the doctor | LangGraph interrupts. The job goes on only from a stored decision |
| A crash does not lose work | Checkpoints hold ids and flags, and the job resumes where it stopped |

**Why rules and not a language model?** Language models here only search guidelines and write text. The coordinator uses rules, so the same facts always lead to the same decision, and each one can be audited.

**Language model.** Optional and off by default. It may word the impression from the measured facts, only when it runs on the same computer. Its text is thrown away if it adds a number, a location or a tumour type, leaves out a measurement, or states a diagnosis. The fixed wording is then used.

## Data flow

```mermaid
sequenceDiagram
  actor C as Doctor
  participant A as API
  participant W as Worker
  C->>A: Consent, then upload in 4 MB parts
  A->>A: Check file type, remove identifiers, rate quality
  A->>A: Encrypt voxels, delete the original
  C->>A: Start analysis
  W->>A: Outline, measurements, 3D model, evidence, checked draft
  A->>C: One final screen
  C->>A: Correct (optional)
  W->>A: Repeat only what depends on the correction
  C->>A: Approve or reject
  A->>C: PDF, reminder, patient summary to release
```

## Imaging and 3D pipeline

```mermaid
flowchart LR
  U[T1, T1 contrast, T2, FLAIR<br/>DICOM or NIfTI] --> G[Sort slices by position<br/>orient to RAS] --> Q[Quality checks] --> B[Brain outline] --> AL[Align series by<br/>scanner position] --> R[2 mm model grid]
  R --> N1[U-Net] --> MC[5 dropout passes]
  R --> N2[Attention U-Net]
  N1 & N2 --> V[Back to scan grid<br/>split lesions, measure voxels] --> MCB[Marching cubes in mm] --> SM[Light smoothing] --> GLB[GLB, STL, OBJ]
```

- Volumes are counted in voxels of the original grid. The mesh is for viewing. The app shows how far its volume differs.
- Only the brain surface, tumour and swelling are built, because only those are segmented.
- The second opinion is a published nnU-Net that needs all four series. Without them, or without its file, our own spare network takes over.
- Our networks take up to four MRI series. During training, series were left out at random, so a study with only T1 after contrast or only FLAIR still works, less accurately. A series that does not line up with the main one is left out, and the app says so.
- The networks outline swelling, non-enhancing tumour and enhancing tumour. Fixed rules in `backend/inference/findings.py` measure the outline and answer *seen*, *not seen*, *unclear* or *cannot assess*. If the doctor corrects the outline, the answers are measured again. The draft marks them as the AI's until the doctor signs.
- A single picture takes a shorter path: head outline, 2D U-Net, review, report. It has no scale, so areas are given as a share of the head in the picture. The attention map, 3D view, five findings and comparison over time are left out.
- Slices use the radiological convention: the patient's right is on the left of the image.
- A crosshair position is a voxel of the scan, and a click on a 3D tumour area moves the slices there.

## Data model

```mermaid
erDiagram
  organizations ||--o{ users : has
  organizations ||--o{ patient_cases : owns
  users ||--o{ auth_tokens : has
  patient_cases ||--o{ consent_records : has
  patient_cases ||--o{ clinical_histories : has
  patient_cases ||--o{ uploaded_files : receives
  patient_cases ||--o{ imaging_studies : has
  imaging_studies ||--o{ imaging_series : contains
  imaging_studies ||--o{ lesion_segmentations : versions
  lesion_segmentations ||--o{ detected_abnormalities : contains
  imaging_studies ||--o{ reconstruction_artifacts : has
  imaging_studies ||--o{ analysis_jobs : analysed_by
  analysis_jobs ||--o{ agent_executions : records
  analysis_jobs ||--o{ clinical_evidence : cites
  analysis_jobs ||--o{ treatment_support_records : proposes
  analysis_jobs ||--o| medical_reports : drafts
  medical_reports ||--o{ report_versions : versions
  medical_reports ||--o{ report_approvals : signed_by
  medical_reports ||--o{ report_shares : shared_through
  patient_cases ||--o{ followup_studies : compares
  medical_reports ||--o{ patient_education : explains
```

`audit_logs`, `notifications`, `guideline_documents`, `model_versions` and `roles` stand alone. The schema is in `backend/app/models.py`, with migrations in `database/migrations`.
