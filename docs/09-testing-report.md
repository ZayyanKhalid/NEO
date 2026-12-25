# Testing report

Tested on 24 to 26 December 2026, on one Apple M4 laptop (16 GB, macOS, Python 3.12, Node 24) with SQLite. The networks were scored on public scans of patients kept out of training. **No doctor took part, and NEO was not used in a hospital.**

## Summary

| Check | Result |
|---|---|
| Imaging, 3D and registration | 32 passed |
| Security and privacy | 26 passed |
| Five findings | 13 passed |
| Coordinator, agents, guidance and reports | 64 passed |
| Trained networks | 26 passed |
| Receiving scans, the simulated machine and doctor feedback | 13 passed |
| Browser tests on the production build | 10 passed |
| Python and TypeScript linting, type check, production build | Clean |
| `npm audit`, production packages | 0 known vulnerabilities |
| `pip-audit` | 1, not reachable from this app. See [SECURITY.md](../SECURITY.md) |
| Install from the ZIP in an empty folder, then all backend tests again (24 December) | Installed, all passed |

The trained networks run for real in their own suite and in the browser tests. The other suites use a stand-in to stay fast.

## What the tests prove

| Area | Examples |
|---|---|
| Imaging | Known spheres give the right volume and diameter. The 3D mesh keeps size, side and position. A known head movement is recovered. Unrelated scans are not declared aligned |
| Uploads | Fake identifiers are removed from DICOM files. Hostile archives, damaged files and mixed types are refused. Missing slices stop the analysis |
| Privacy | No upload or analysis without consent. Files and clinical text are encrypted on disk. Deleting a case removes its files |
| Access | Every route needs sign-in. Each role gets only what it needs. One hospital cannot see another's cases |
| Audit | Changing or deleting an entry is detected |
| Coordinator | It picks steps from the results, not from a list. Doubt or disagreement leads to one second look, then a stop. An unsupported claim is written out of the draft. A correction repeats only what depends on it |
| Early stops | Missing consent, a possible name in the image, a poor scan, an unsure model, conflicting results and a step that keeps failing each stop the work. Nothing else does |
| Doctor control | One final review. Areas taken out stay out of the report. Nothing is final or released before approval |
| Scans from a machine | A simulated MRI machine sends a scan with the standard method, and the draft waits for the doctor without anyone touching NEO. Unknown machines, unknown patients, missing consent, mixed patients, broken transfers and repeats are refused. **Not tested with a real scanner** |
| Feedback | Stored with the decision. Only approved scans with permission, whose outline was good or was corrected, can be exported, without names, case codes or dates. Withdrawn permission is respected |
| Failure | Missing models fall back to manual work. A crashed worker resumes. Agents cannot use tools outside their list |
| Language model text | Text with an added number, location, tumour type or diagnosis is thrown away and the fixed wording is used. Tested with a stand-in, then tried with Qwen3-4B on two real drafts and three guideline questions. All five passed in the end. One draft was first thrown away for saying "decreased", which is now allowed when it matches the measurement |
| Guidance | The right passages are found. "No suitable guidance" is said plainly. No text contains a dose. Hidden instructions in documents are quarantined |
| Networks | On the bundled scans of held-back patients, the outline overlaps the expert outline and is not shifted. An enhancing tumour is told from one that does not enhance. Missing series are handled. Noisy, blurred and incomplete scans are flagged. Altered weights are refused |
| Full journey, in a browser | Upload, live inference, one final review, corrections, approval, PDF, then the next scan with its volume change |
| Accessibility | Automated WCAG 2.2 A and AA checks on the main doctor pages in light and dark, plus the patient portal and scan viewer in one theme. No sideways scrolling on the pages checked at 375 px |

## Model results
Overlap (Dice) of the main 3D network with the reference outline. Full tables and limits are in the [model card](../MODEL_CARD.md).

| Scans | Reference | Whole area | Tumour | Enhancing part |
|---|---|---|---|---|
| 60 patients kept out of training, same research dataset | Experts | 0.87 | 0.76 | 0.70 |
| 20 patients before surgery, hospital in Bern | Software (HD-GLIO) | 0.76 | – | 0.80 |
| 16 scans after surgery, same hospital | Software (HD-GLIO) | 0.61 | – | 0.45 |

- After surgery, 15 and 13 of the 16 scans could be scored. In the others both outlines were empty.
- No tumour was missed completely in the 60 patients. 66 of 68 tumour areas of 0.5 mL or more were touched.
- **Early stops:** 6 of the 60 patients would stop early because the models disagreed or found the scan unusual. On the hospital scans from Bern: 2 of 20 before surgery and 7 of 16 after. The rest go straight to the final review.
- **Single pictures:** Dice 0.68 on 46 patients. It wrongly marked 36 of 152 pictures without a tumour.

## Faults these tests found, now fixed

| Fault | Fix |
|---|---|
| A very thin marked area produced an invalid number, and the final screen could not open | The measurement now leaves the value empty. A test covers areas one voxel thick |
| The coordinator could start later steps before the privacy check when a doctor outlined by hand | Later steps now wait for every earlier one |
| Smoothing shrank tiny areas in the 3D view by up to 25% | Tiny areas are smoothed less |
| The check for writing in single pictures stopped 133 of 140 ordinary pictures | It now looks only outside the head: 14 of 140 stopped, and a name or number added in a corner was found in all 140 |
| NEO took some hospital scans, already without a skull, for scans with one, and removed most of the brain | Fixed. NEO now also stops when the size of the brain outline is not possible |
| A single picture had no height on a laptop screen, so the doctor saw no picture | Fixed. A test measures the height |
| Choosing "Show on scan" before the images had loaded did not move to the finding | The choice is now kept. A test holds the images back |
| Lesion colours were missing from the slices, with no message | Loading error fixed. The page now warns if the marks cannot load. A test checks that they are drawn |
| The published label list of the nnU-Net has two names swapped, so swelling was counted as tumour in the second opinion | Found before release. The order is corrected and tested against expert outlines |
| Comparing only the tumour would have raised false alarms, because the two models define it differently | The whole area is compared, with a limit chosen on the validation patients |
| The heat map lit up tissue away from the lesions | Replaced Grad-CAM with HiResCAM |
| 105 of the 484 public scans were copies of others, which would have put training patients in the test | Copies removed, sets split by patient before training |
| The follow-up comparison refused two real scans of one patient, because its limit had been set on computer-made scans | Limit reset on 18 same-patient and 20 different-patient pairs of training scans. All 38 were then judged correctly |
| The "unlike training data" warning missed blurred scans | Sharpness is now compared within each scan. Upside-down and inverted scans are still often missed |
| A constant image crashed the analysis | Handled and flagged |
| The scan viewer, dashboard and buttons failed accessibility checks | Corrected |
| Review alerts stayed open after the review was done | Closed when the workflow moves on |

## Not tested
- Hospital scans against expert outlines, scans of healthy people or of other diseases, or any doctor's use of the software.
- NVIDIA GPUs, Windows, and browsers other than Chromium.
- Analyses on Docker with PostgreSQL. The Docker stack with PostgreSQL builds, starts and answers in the automatic tests on GitHub (24 December 2026). No scan was analysed there.
- Many users at once, very large studies, or long-term running.
- An independent security test.
- Accessibility with real assistive technology. Automated checks find only some problems.
- The Urdu and Roman Urdu wording.
- The language model on more than a handful of texts, and how much time NEO saves a doctor.

## Repeat the tests

```bash
scripts/test.sh
```

```bash
cd frontend && npm run e2e
```
