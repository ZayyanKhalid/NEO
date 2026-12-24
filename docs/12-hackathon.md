# LUMS HackX pack, team Twisted Minds

## Requirements mapping

| Requirement | In NEO | See it in the demo |
|---|---|---|
| Initial concept | Reduce the doctor's workload on brain MRI, starting with glioma | Landing page |
| How it works | Eight steps: protect, prepare, outline, 3D, evidence, draft, doctor review, follow-up | Workflow tab |
| Agentic AI | A coordinator that plans, re-plans and logs why, and 16 agents with fixed tools | Workflow tab |
| Doctor in control | One final review. Early stops only for six stated reasons | Final review screen |
| Specific community | People with a suspected brain tumour and the clinicians who treat them | Landing page |
| Domestic scale | Runs on one hospital server, low-bandwidth mode, Urdu and Roman Urdu | Rural account, patient portal |
| International scale | Languages, knowledge base and hospitals are data, not code | Knowledge base |
| Why it is needed | Tumours must be outlined and measured slice by slice, and specialists are often far away | Landing page |
| Benefits | Linked slices and 3D, consistent measurements, sourced guidance, draft reports | Workstation, report |
| Impact | Hypotheses with measures, listed below | |
| Innovation | One reviewed path from scan to 3D, evidence, report and follow-up | Whole demo |
| Security | Encryption, roles, audit chain, upload checks | Audit log |
| Privacy | Consent per purpose, identifiers removed, nothing sent outside by default | Upload result, consent tab |

## What is new, and what is not
The parts exist elsewhere: segmentation networks, retrieval, agents and 3D viewers. Our contribution is how they fit together for brain tumours with a clinician in control. Outlining gliomas on MRI is itself well studied. We have **not** reviewed the literature and products thoroughly enough to claim that nobody has done this before.

## Impact measures

| Measure | How to collect it | Today |
|---|---|---|
| Time to prepare a preliminary report | Reader study with and without the tool | Not measured with clinicians |
| Time to review lesion measurements | Audit log times | Not measured |
| Usability | System Usability Scale | Not measured |
| Referrals completed | Shared reports that lead to a visit | Not measured |
| Cases that stop early | Audit log | See the testing report |
| Privacy incidents | Incident log | No real data used |
| Workflow completion | Job records | Automated tests only |

## Sustainable Development Goals
- **SDG 3, health.** Aims to support earlier specialist review of a brain tumour (target 3.4 covers cancer).
- **SDG 9, infrastructure.** Runs on local, modest hardware with open components.
- **SDG 10, inequality.** Low-bandwidth use, referral sharing and patient information in local languages.
- **SDG 17, partnership.** Needs hospitals, cancer centres and universities to build the missing dataset together.

## Sustainability
Free core software. Income could come from hospital support contracts, government or NGO deployments, and research grants. Patient data is never sold.

## Team split for four people
| Member | Work |
|---|---|
| 1 Imaging AI | `ml/`, `backend/imaging`, `inference`, `segmentation` |
| 2 Backend and agents | `backend/agents`, `clinical_rag`, `reporting`, `api` |
| 3 Frontend and 3D | `frontend/` |
| 4 Security and quality | `backend/security`, tests, CI, deployment, docs |

## Presentation, 10 slides
1. **NEO, by Twisted Minds.** The AI searches, measures and writes. The doctor checks. *Show the 3D model.*
2. **The problem.** Measuring a brain tumour by hand is slow, look-alikes exist, and the specialist is often far away.
3. **What we built.** Scan to approved report, with one review.
4. **Live demo.** Six minutes, script below.
5. **The agents.** A coordinator and 16 narrow agents. *Show the coordinator's log.*
6. **How we show doubt.** Our network and a published nnU-Net, spread between passes, a check against training data.
7. **Privacy and security.** Identifiers removed, encrypted, audited, nothing leaves.
8. **What we do not claim.** It outlines gliomas. It gives a suspected finding, not a diagnosis, and it was not tested in a hospital.
9. **Reach.** Pakistan first: low bandwidth, Urdu. Then other countries by adding guidelines and languages.
10. **What we need.** Two partner hospitals, ethics approval, neuroradiologists.

### Questions judges may ask
- **Is it accurate?** The scores on 60 held-back patients are in the model card, next to how well two experts agree. On other hospitals' scans we do not know.
- **How do you know the test is fair?** We found that 105 of the 484 public scans were copies of others. We removed them and split by patient, so our main model never saw a test patient. The second-opinion nnU-Net was trained by others and may have seen some, so we only claim results for our own model.
- **Is it really agentic?** Yes. No order of steps is written down. The coordinator picks agents from the results, asks for a second look when models disagree, has a draft rewritten when a claim has no source, and repeats only what a correction affects. It uses rules rather than a language model, so each decision can be audited.
- **What if the AI is wrong?** The doctor sees the outline on the scan, can remove or redraw it, and signs the report. Nothing is final before that.
