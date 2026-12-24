<div align="center">

# NEO

### Agentic AI that turns a brain MRI into a report ready for review

By **Twisted Minds** for **LUMS HackX**

</div>

![The NEO review screen: three views of a brain MRI, a 3D view, the measurements and the doctor's decision](docs/images/review-screen.jpg)

<p align="center"><sub>The final review screen. Red is the suspected tumour and orange is the swelling, both outlined by AI. Public research scan (LUMIERE, CC0) with fictional patient details.</sub></p>

NEO is an innovative, impact-oriented AI platform for brain tumour care. A team of AI agents reads the scan, outlines and measures the suspected tumour, builds a 3D view, finds the evidence and drafts the report. The doctor reviews everything on one screen and makes the decision.

**The goal: less time searching, measuring and writing, and more time for patients.**

## Why it matters

Treating a brain tumour depends on knowing where it is, how large it is and whether it is changing. Today that means outlining, measuring and writing by hand.

- **2,750** brain tumour cases were recorded by 32 centres in Pakistan for 2019, and gliomas were the most common type ([study](https://doi.org/10.47391/jpma.11-s4-akub01)).
- Outlining a tumour by hand, slice by slice, is slow, and experts do not always agree ([study](https://doi.org/10.1016/j.nicl.2019.101727)).
- Specialists can be far from the patients who need them.

## Meet the agents

| Agent | What it does |
|---|---|
| 🧭 **Coordinator** | Plans the work, chooses which agent runs next and changes the plan when something unexpected happens |
| 🔒 **Privacy** | Checks consent and removes personal details before any other agent sees the scan |
| 🧠 **Imaging** | Checks scan quality, outlines and measures the suspected tumour and swelling, and builds the 3D view |
| 📚 **Evidence** | Searches the guideline library and lists other possible causes with their sources |
| 📝 **Report** | Writes the draft from the measured findings |
| ✅ **Safety** | Checks every claim in the draft and removes those without a source |
| 📈 **Follow-up** | Compares scans over time and prepares the patient summary |

Behind these seven roles, the coordinator directs 16 specialist agents. Each one can use only the tools it has been given, and every decision is recorded with a reason.

## How it works

```mermaid
flowchart LR
    U([Upload scan]) --> P[Protect] --> Q[Prepare] --> D[Detect and<br/>outline] --> R[Rebuild<br/>in 3D] --> E[Find<br/>evidence] --> C[Check and<br/>draft] --> V{{Doctor<br/>review}} --> F[Follow-up]
    classDef agent fill:#0f766e,stroke:#0f766e,color:#ffffff
    classDef doctor fill:#f59e0b,stroke:#b45309,color:#111827
    class P,Q,D,R,E,C,F agent
    class V doctor
```

The agents (teal) automate the workflow, and the doctor (amber) decides. After each step the coordinator looks at the result and plans again. If the two imaging models disagree, it asks for a second look.

## Social impact

- **For doctors:** a prepared case with the outline, measurements, 3D view, evidence and draft on one screen.
- **For hospitals and clinics:** a low-data mode for slow internet, and reports that can be shared with another hospital.
- **For patients and families:** clear summaries in English, Urdu and Roman Urdu, released by their doctor.

NEO is designed to support **SDG 3** (good health), **SDG 9** (innovation and infrastructure) and **SDG 10** (reduced inequalities).

## Built to scale

- **Runs locally.** NEO works on a single computer, and scans do not need to go to the cloud.
- **Grows with new knowledge.** New guidelines and languages can be added for new countries.
- **Ready for more agents.** Each agent does one job, so new ones can join the same workflow.
- **From Pakistan to the world.** The aim is to start with hospitals and clinics in Pakistan, then expand.

## Tech stack

| Layer | Technology |
|---|---|
| Agentic AI | LangGraph |
| Imaging AI | PyTorch, our own trained 3D U-Net, nnU-Net as a second opinion |
| Explainability | Agreement between models, heatmaps |
| 3D and scan viewer | Our own scan viewer, three.js |
| Evidence and drafting | RAG over an approved library, Qwen3-4B running locally (optional) |
| Scan processing | DICOM, SimpleITK for lining up follow-up scans |
| Backend | Python, FastAPI, SQLite |
| Frontend | Next.js, React, TypeScript, Tailwind CSS |

**Datasets:** Medical Segmentation Decathlon, from BraTS 2016 and 2017 (training our model) and LUMIERE (testing and scan comparison). The published nnU-Net was trained by its authors on BraTS 2021.

## Safe by design

NEO gives a suspected finding, and the doctor makes the diagnosis. It stops and asks when a scan is poor, results conflict or the model is unsure. No report is final until a doctor approves it.

## Try it

You need macOS or Linux, Python 3.12, Node.js 20 or later, and about 4 GB of disk space.

```bash
scripts/setup.sh
```

Then start these in two terminals and open http://localhost:3000.

```bash
scripts/run-backend.sh
```

```bash
scripts/run-frontend.sh
```

Sign in with a demo account from [`demo/accounts.json`](demo/accounts.json) and follow the [demo script](docs/13-demo-script.md). To add the local language model, see [Deployment](docs/10-deployment.md).

## What's next

Test NEO with doctors, measure the time it saves, and work with more hospitals. See the [roadmap](docs/04-roadmap-and-tasks.md).

## Learn more

[Architecture](docs/03-architecture.md) · [User guide](docs/07-user-guide.md) · [Technology choices](docs/05-technology.md) · [Privacy and safety](docs/06-privacy-and-clinical-safety.md) · [Security](SECURITY.md) · [Model card](MODEL_CARD.md) · [Dataset card](DATASET_CARD.md) · [Testing report](docs/09-testing-report.md) · [Status and limitations](docs/11-limitations-and-research.md)

## Licence and credits

Our code is under the [MIT licence](LICENSE). Research scans: Medical Segmentation Decathlon (CC BY-SA 4.0, which we also apply to our model weights trained on it) and LUMIERE (CC0). The nnU-Net second opinion is by BAMF Health (CC BY 4.0). Full credits are in [Third-party notices](THIRD_PARTY_NOTICES.md).

<sub>NEO is a research prototype, not a medical device. Do not use it for patient care.</sub>
