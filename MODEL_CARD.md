# Model card

**Research prototype by Twisted Minds. Outlines suspected gliomas on MRI. It cannot tell a tumour from another kind of lesion, and it has not been tested in a hospital.**

## The 3D networks

| | `attn_res_unet3d` (main) | `unet3d` (spare second opinion) |
|---|---|---|
| Design | Small 3D U-Net with residual blocks and attention gates | Small 3D U-Net |
| Parameters | 762,817 | 1,327,348 |
| Input | T1 after contrast, FLAIR, T1 and T2 at 2 mm, 64-voxel windows. Missing series are allowed, but T1 after contrast or FLAIR is needed | Same |
| Output per voxel | Background, swelling, non-enhancing tumour, enhancing tumour | Same |
| Training | 1600 steps, batch 4, config in `ml/configs/attn_res_unet3d_tumour.json` | 2000 steps, batch 4, config in `ml/configs/unet3d_tumour.json` |

The exact version ends with the first eight characters of the weight file's SHA-256. The software refuses weights that do not match `ml/checkpoints/registry.json`.

### The second opinion: a published nnU-Net
`nnunet_brats21` is one of five models published by BAMF Health on [Zenodo](https://zenodo.org/records/11582627) (CC BY 4.0). **We did not train it.** It learned from the 1,251 training cases of BraTS 2021 and works at 1 mm. NEO's own copy of the network gives the same outlines as the official code: overlap 0.97 or more on 3 hospital scans (`ml/evaluation/check_nnunet.py`).

- It needs all four series. If one is missing, `unet3d` gives the second opinion.
- **Its training data may include our test patients and the patients in DEMO-001 to DEMO-004.** Its agreement on those scans proves little, and its own accuracy is not reported on them. We could not rule this out, because the two datasets number their patients differently.
- Its published list of labels has two names swapped, swelling and non-enhancing tumour. We checked this against expert outlines, and a test guards it.
- The normal outline comes from the main network alone. In a second look, the outline is the mean of both.

## Intended use
Demonstrating and testing an imaging workflow that a doctor reviews, teaching, and as a starting point for research.

**Do not use** for patient care, for deciding whether someone has a tumour, for a tumour type or grade, or for scans after surgery.

## Data
Real MRI of glioma patients from the Medical Segmentation Decathlon. 206 patients (258 scans) for training, 30 for choosing the checkpoint, 60 for the test. Copies of the same scan were removed and the sets were split by patient. See [DATASET_CARD.md](DATASET_CARD.md).

## Results on 60 patients kept out of training

Measured after training was finished, at full resolution, against the expert outline, with `python -m ml.evaluation.evaluate`. Dice is overlap: 1 is perfect, 0 is none.

| Measure | `attn_res_unet3d` (main) | `unet3d` |
|---|---|---|
| Whole abnormal area, tumour plus swelling: Dice, mean | 0.87 | 0.86 |
| Tumour: Dice, mean | 0.76 | 0.77 |
| Tumour: Dice, median | 0.82 | 0.77 |
| Tumour: Dice, worst tenth of patients below | 0.56 | 0.60 |
| Enhancing tumour: Dice, mean | 0.70 | 0.65 |
| Swelling: Dice, mean | 0.73 | 0.70 |
| Tumour border, 95th percentile distance, median | 6.4 mm | 7.1 mm |
| Tumour areas of 0.5 mL or more that were touched | 66 of 68 | 66 of 68 |
| Patients whose tumour was missed completely | 0 | 0 |
| Marked areas with no tumour in them, per scan | 0.25 | 0.58 |
| Tumour volume error, median | 8.68 mL | 8.7 mL |
| Voxel calibration error | 0.045 | 0.059 |

### Why this network is the main one
Chosen on the 30 validation patients, before the test results of the findings below were measured. Mean Dice for the whole area, the tumour and the enhancing part:

| | Whole area | Tumour | Enhancing |
|---|---|---|---|
| `attn_res_unet3d` | 0.87 | 0.79 | 0.73 |
| `unet3d` | 0.83 | 0.77 | 0.70 |
| Mean of both | 0.86 | 0.79 | 0.72 |

The overall test scores of both networks had been seen by then. They point the same way.

### How often the analysis stops early because of the models
Two models disagree when their outlines of the whole area overlap by less than 0.75. Chosen on the 30 validation patients: it flagged 3 of the 6 poor outlines and 1 good one. Comparing the tumour alone, with a limit of 0.6, flagged 2 and 5. **Half of the poor outlines are therefore not noticed**, so the doctor must always check. The tumour alone is not used, because the nnU-Net learned a narrower definition of it: some of what our experts call tumour is swelling to it.

| Scans | Patients or scans | Second look | Still stops for the doctor |
|---|---|---|---|
| Test patients | 60 | 7 | 6 |
| Bern, before surgery | 20 | 2 | 2 |
| Bern, after surgery | 16 | 8 | 7 |

The numbers on the test patients may look better than they would on new patients, for the reason above.

For comparison, two expert outlines of the same scan in this dataset overlap with a Dice of 0.93 (whole area), 0.88 (tumour) and 0.87 (enhancing), measured on the duplicated scans at 2 mm.

### With fewer series (main network)
| Series given | Whole area | Tumour | Enhancing |
|---|---|---|---|
| all four series | 0.87 | 0.76 | 0.70 |
| T1CE and FLAIR | 0.84 | 0.68 | 0.65 |
| T1CE only | 0.41 | 0.55 | 0.55 |
| FLAIR only | 0.80 | 0.45 | 0.02 |

### The five findings (main network)
The same rule was applied to the AI outline and to the expert outline. This checks agreement with the outline, **not** with a radiologist's reading.

| Finding | AI also says "seen" | AI says "not seen" instead | AI says "seen" when the expert outline does not | Left as "unclear" |
|---|---|---|---|---|
| Contrast enhancement | 56 of 56 | 0 | 0 of 3 | 0 |
| Dark centre | 41 of 47 | 2 | 0 of 7 | 4 |
| Swelling | 60 of 60 | 0 | 0 of 0 | 0 |
| Both sides of the midline | 5 of 9 | 2 | 0 of 49 | 4 |
| More than one area | 6 of 8 | 2 | 3 of 52 | 0 |

### How to read these numbers
- They come from the same research dataset as the training scans: aligned, cleaned and with the skull removed by experts. Expect lower results on ordinary hospital scans.
- Every test scan contains a glioma. **How often the networks mark something in a healthy brain or in another disease was not measured.**
- No subgroup results exist (age, sex, grade, scanner), because the dataset does not give these.
- With 60 patients, small differences between the networks may be chance.
- **Tumours that do not enhance are outlined less well:** Dice 0.53 for the tumour on 4 such patients, against 0.78 on the other 56.

## Results on scans from another hospital, next to nnU-Net

LUMIERE holds hospital scans from Bern, many with slices 5 to 6 mm thick. The scans were picked at random, by a rule fixed before any image was opened. The nnU-Net is a [published model](https://zenodo.org/records/11582627) (BAMF Health, CC BY 4.0) that trained on all 1,251 training cases of BraTS 2021. Those may include our own test patients, so the two cannot be compared fairly on our test set.

**These scores show agreement, not accuracy.** LUMIERE's outlines were made by HD-GLIO, which is itself an nnU-Net. That favours the nnU-Net here.

| Dice, mean | NEO main network | Pretrained nnU-Net | nnU-Net higher in |
|---|---|---|---|
| Before surgery: whole area | 0.76 | 0.83 | 20 of 20 |
| Before surgery: enhancing tumour | 0.80 | 0.87 | 19 of 20 |
| After surgery: whole area | 0.61 | 0.58 | 11 of 15 |
| After surgery: enhancing tumour | 0.45 | 0.51 | 8 of 13 |

20 scans before surgery and 16 after. Rows leave out scans where a score cannot be calculated because both outlines are empty. The nnU-Net ran as one of its five models, without mirroring, to match how NEO runs. It is about 40 times larger than NEO's network.

- **Before surgery, NEO holds up on another hospital's scans, but the nnU-Net agrees better with the reference.**
- **After surgery, neither is dependable.** With the nnU-Net as second opinion, 7 of 16 scans stop for the doctor, against 2 of 20 before surgery. Every patient with recorded surgery also gets a flag.
- **A fault found here.** NEO took some of these scans for scans with a skull and removed most of the brain. This was fixed, using the size of the brain only, before these scores were measured.
- Bern also gave scans to early BraTS, the source of our training data. We cannot rule out that a patient is in both.

### Change between two scans
Volume of enhancing tumour in mL. Experts rated the second scan.

| Patient | Expert rating | NEO | nnU-Net | HD-GLIO |
|---|---|---|---|---|
| 074 | progressive | 0.0 to 10.7 | 0.9 to 9.1 | 0.0 to 9.6 |
| 059 | progressive | 2.1 to 8.3 | 4.4 to 8.8 | 2.9 to 8.4 |
| 061 | progressive | 0.5 to 0.2 | 0.3 to 0.1 | 0.2 to 0.1 |
| 049 | progressive | 16.7 to 10.6 | 15.1 to 13.4 | 13.0 to 10.2 |
| 077 | progressive | 5.8 to 2.5 | 6.1 to 4.6 | 0.0 to 2.2 |
| 070 | stable | 0.5 to 0.0 | 0.2 to 0.2 | 0.0 to 0.0 |
| 073 | stable | 0.1 to 0.1 | 0.3 to 0.0 | 0.6 to 0.0 |
| 023 | stable | 0.0 to 0.0 | 0.0 to 0.0 | 0.0 to 0.1 |

Of the 5 patients rated as progressive, the volume grew by more than 20% in 2 with NEO, 2 with the nnU-Net and 3 with HD-GLIO. **A volume change alone does not replace an expert's rating.** Experts also look at new small areas, at swelling and at the patient.

## Signals shown to the doctor

| Signal | What it is | What it is not |
|---|---|---|
| Model score | Mean softmax value inside the marked area | A chance of a tumour |
| Spread between passes | Variation over 5 passes with dropout on | A confidence interval |
| Second-model overlap | Dice between the main network and the nnU-Net, tumour plus swelling | Proof that both are right |
| Attention map | HiResCAM on the main network | A tumour outline |
| Unlike-training warning | Distance on simple intensity, smoothness and shape features | A check for other diseases |

**Unlike-training warning.** Set on training and validation scans, then checked (`python -m ml.evaluation.input_check`):

| Series | Normal test scans flagged by mistake | Damaged scans flagged |
|---|---|---|
| T1 after contrast | 1 of 60 | random noise 20 of 20, blurred noise 20 of 20, inverted contrast 9 of 20, upside down 4 of 20, front to back 20 of 20, half missing 20 of 20, constant 20 of 20, heavy noise 20 of 20, heavy blur 20 of 20 |
| FLAIR | 0 of 60 | random noise 20 of 20, blurred noise 20 of 20, inverted contrast 0 of 20, upside down 10 of 20, front to back 20 of 20, half missing 20 of 20, constant 20 of 20, heavy noise 20 of 20, heavy blur 16 of 20 |

Scans with inverted contrast or turned upside down are often missed, and a left-right flip cannot be noticed. The file's own direction information must be right.

### Scans without a tumour
**The false alarm rate on healthy people is unknown.** The dataset has no healthy scans. The demo's healthy brain is a plain T1 picture, which the app does not let the networks read.

One trial shows why this matters. We gave the networks that healthy brain with a wrong label, as FLAIR. The main network marked three areas (17, 6 and 2 mL), and the unlike-training warning just missed it. Our two own networks disagreed on it (overlap 0.42). The nnU-Net cannot run on such a scan, because it needs all four series.

## The picture network: `picture_unet2d`

**Experimental.** It marks too many pictures without a tumour, so every result carries a warning.

For one PNG or JPEG. A 2D U-Net with residual blocks and 5.3 million parameters, input 256 × 256, config in `ml/configs/picture.json`. It marks one thing: tumour. On FLAIR and T2 pictures that includes the swelling. Tested on patients kept out of training, with `python -m ml.evaluation.evaluate_picture`.

| Test pictures | Patients | Pictures | Dice, mean by patient | Dice, median | Tumour touched | Nothing marked | False areas per picture |
|---|---|---|---|---|---|---|---|
| With skull, T1 after contrast, all | 46 | 575 | 0.68 | 0.75 | 534 of 575 | 11 | 0.16 |
| – glioma | 18 | 316 | 0.53 | 0.67 | 286 of 316 | 4 | 0.22 |
| – meningioma | 16 | 85 | 0.81 | 0.91 | 83 of 85 | 2 | 0.02 |
| – pituitary tumour | 12 | 174 | 0.73 | 0.79 | 165 of 174 | 5 | 0.11 |
| Skull removed, T1 after contrast | 45 | 71 | 0.44 | 0.47 | 58 of 71 | 10 | 0.27 |
| Skull removed, FLAIR | 47 | 78 | 0.65 | 0.86 | 66 of 78 | 7 | 0.15 |
| Skull removed, T2 | 49 | 81 | 0.57 | 0.78 | 69 of 81 | 3 | 0.6 |
| Skull removed, T1 | 44 | 70 | 0.23 | 0.12 | 45 of 70 | 10 | 0.51 |

| Pictures without a tumour | Wrongly marked |
|---|---|
| With skull | 36 of 152 |
| Skull removed, slices of tumour patients away from the tumour | 39 of 60 |

- **No size.** A picture has no scale. The app gives the share of the head in the picture.
- **Pictures without a tumour come from other sources than those with one.** The network may partly recognise the source, so false alarms on your pictures can be more common than shown.
- **Unlike-training warning.** It flagged 15 of 1087 normal test pictures and 7 of 18 pictures that are not brains (missed: astronaut, camera, coffee, coins, brick, chelsea, page, rocket, hubble_deep_field, immunohistochemistry, retina).
- One network, so there is no second opinion. The spread comes from passes with dropout on.

## Known limits
- **Other diseases.** Metastasis, lymphoma, infection and meningioma were never shown to the 3D networks. They may be marked as tumour or missed.
- **Wrong voxel spacing.** The file must carry the right spacing, or sizes will be wrong.
- **Series that do not line up.** The app aligns series by scanner position only. A series that does not fit is left out.
- **Skull.** The networks learned from scans without a skull. The app removes it with a simple method that can fail.
- **CT** is never analysed.

## Before any clinical study
Ethics approval, scans from several hospitals with confirmed diagnoses, healthy brains and look-alike diseases, external validation, subgroup analysis, a reader study and regulatory advice. The plan is in [docs/11-limitations-and-research.md](docs/11-limitations-and-research.md).
