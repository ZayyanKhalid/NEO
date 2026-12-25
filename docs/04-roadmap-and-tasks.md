# MVP roadmap and task list

Status: ✅ built and tested here, 🟡 built with a stated limit, ⬜ not built.

| # | MVP item | Status | Note |
|---|---|---|---|
| 1 | Doctor dashboard | ✅ | |
| 2 | Secure upload | ✅ | Resumes after a lost connection |
| 3 | Imaging viewer | ✅ | |
| 4 | Quality and privacy checks | 🟡 | Thresholds are engineering defaults. No face removal |
| 5 | Segmentation inference | 🟡 | Live inference, trained on one public glioma dataset |
| 5b | Outline on a single PNG or JPEG | 🟡 | Experimental. It often marks pictures without a tumour. No size, because a picture has no scale |
| 6 | Interactive 3D | ✅ | Brain, tumour and swelling |
| 7 | Agent workflow | ✅ | Coordinator and 16 agents, one final review, six early stops |
| 8 | Guideline retrieval | 🟡 | 10 cards. Only the abstract of the Pakistan consensus guideline was read |
| 9 | PDF report | ✅ | |
| 9b | Language model for wording and guideline search | 🟡 | Works with a small model on the same computer. Optional |
| 9c | Comparison with the next scan | ✅ | Shown on dated scans of a real patient, and checked on 8 |
| 9d | Receiving scans from an MRI machine | 🟡 | Real DICOM method, simulated machine |
| 10 | Doctor approval | ✅ | |
| 10b | Doctor feedback and export for training | 🟡 | Collected and exported. Retraining is not built |
| 11 | Demo cases | ✅ | Public research scans, fictional patients |
| 12 | Security and audit | 🟡 | No outside security test |

## Next tasks, in order
1. ✅ Compare our network with a pretrained nnU-Net on scans from another hospital. Swin UNETR is still to do.
2. ✅ Try the scan comparison on LUMIERE.
3. ✅ Install and test a language model on the same computer.
4. ⬜ Read the full Pakistan consensus guideline on high-grade glioma and add its recommendations.
5. ⬜ Ask a professional medical translator to review the Urdu and Roman Urdu.
6. Docker and PostgreSQL: ✅ the stack builds and starts in the automatic tests. ⬜ Run full analyses on it.
7. ⬜ Connect an email service. Development writes messages to `data/outbox`.
8. ⬜ Replace the simple brain outline with a validated skull-stripping model.
9. ⬜ Add face removal for head scans.
10. ⬜ Obtain ethics approval and test on scans from a hospital. Add metastases, infections and healthy brains.
11. 🟡 Hospital connections: ✅ receive scans over DICOM from a simulated machine. ⬜ Try it with a real image store, encrypt the connection, add DICOMweb and laboratory results over FHIR.
    ⬜ Retrain on doctors' corrections, and use the new version only if it scores better on patients neither version learned from.
12. ⬜ Move rate limits to shared storage before running more than one API process.
13. ⬜ Study federated learning once at least three hospitals take part.

## Phases
| Phase | State |
|---|---|
| 1 Research and feasibility | Done |
| 2 Foundation, 3 imaging, 4 3D, 5 agents, 6 knowledge and reports | Done for the MVP |
| 7 Privacy and security | Built and self-tested. Needs an independent review |
| 8 Testing and deployment | Tested locally. Not deployed |
| 9 Clinical validation | Not started |
