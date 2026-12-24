# NEO

By Twisted Minds, for LUMS HackX.

NEO reads a brain MRI, outlines a suspected tumour, measures it, finds the guidance and drafts the report. The doctor checks the result once, at the end. The aim is to reduce the doctor's workload.

> **Not a medical device. Do not use it for patient care.**
> The networks learned from gliomas in one public research dataset and were tested on patients held back from it, and compared with other software on 36 scans from another hospital. They cannot tell a glioma from another kind of lesion, and nobody has tested them in a hospital.

## Start

You need Python 3.12, Node.js 20 or later, and about 4 GB of disk space. macOS or Linux.

```bash
scripts/setup.sh
```

Then, in two terminals:

```bash
scripts/run-backend.sh
```

```bash
scripts/run-frontend.sh
```

Open http://localhost:3000. The fictional accounts are in `demo/accounts.json`. Follow the [demonstration script](docs/13-demo-script.md).

## What is real and what is not

| Part | Status |
|---|---|
| Upload, identifier removal, quality checks | Live |
| Tumour outline, spread, second opinion, attention map | Live inference on MRI. **Our main model was trained on real gliomas from one public dataset only.** The second opinion is a published pretrained nnU-Net, not trained by us |
| Five findings: enhancement, dark centre, swelling, both sides of the midline, separate areas | Measured on the outline with fixed rules, changed by the doctor where wrong |
| 3D model | Built from the uploaded scan and the outline |
| Coordinator, 16 agents, early stops, audit log | Live |
| Wording of the draft | Fixed sentences filled with the measurements. Optional: a language model on the same computer words it, and its text is thrown away if a fact is changed. The model is not in the ZIP. See [Deployment](docs/10-deployment.md) |
| Finished analyses in DEMO-001 and DEMO-006 | Prepared in advance with the same workflow, and labelled so |
| Guidance | 10 source cards we wrote from named papers, with links. Not the full guidelines |
| Other possible causes | Fixed rules with sources. No probabilities |
| Demo patients | Fictional details on public research scans, plus one computer-generated scan without a tumour |
| Urdu and Roman Urdu text | Fixed templates. **Not yet checked by a clinician who speaks the language** |
| Single PNG or JPEG picture | **Experimental.** Live outline by a third network trained on public pictures. It wrongly marks about 1 in 4 pictures without a tumour. No size, volume, 3D view or five findings, because a picture has no scale |
| CT, meningiomas, metastases | Planned for later. NEO reads brain MRI only |
| Email, hospital systems (DICOMweb, FHIR), federated learning | Not built |

## Main parts

| Folder | Contents |
|---|---|
| `backend/` | FastAPI, agents (LangGraph), imaging, inference, reports, security, tests |
| `frontend/` | Next.js app, slice viewer, 3D viewer, browser tests |
| `ml/` | Data preparation, training, evaluation, weights |
| `knowledge_base/` | Guidance cards |
| `demo/`, `database/`, `infrastructure/`, `scripts/` | Demo data, migrations, containers, helpers |

## Test

```bash
scripts/test.sh
```

```bash
cd frontend && npm run e2e
```

The second needs a browser once: `npx playwright install chromium`. Results are in the [testing report](docs/09-testing-report.md).

## Documentation

| Topic | |
|---|---|
| Planning | [Feasibility](docs/01-feasibility.md), [Datasets](docs/02-dataset-report.md), [Roadmap and tasks](docs/04-roadmap-and-tasks.md) |
| Design | [Architecture and diagrams](docs/03-architecture.md), [Technology choices](docs/05-technology.md), [API](docs/08-api.md) |
| Safety | [Privacy and clinical safety](docs/06-privacy-and-clinical-safety.md), [Security and threat model](SECURITY.md), [Privacy policy template](docs/privacy-policy-template.md) |
| Models and data | [Model card](MODEL_CARD.md), [Dataset card](DATASET_CARD.md) |
| Use | [User guide](docs/07-user-guide.md), [Deployment](docs/10-deployment.md) |
| Evidence | [Testing report](docs/09-testing-report.md), [Limitations and research plan](docs/11-limitations-and-research.md) |
| Hackathon | [Hackathon pack](docs/12-hackathon.md), [Demonstration script](docs/13-demo-script.md) |

## Licence
Code: MIT, see [LICENSE](LICENSE). The demo scans in `demo/scans` are CC-BY-SA 4.0, those in `demo/scans/lumiere` CC0. The second-opinion nnU-Net is by BAMF Health, CC BY 4.0. Our own network weights learned from the first dataset, so credit it and keep that licence if you share them. Third-party notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
