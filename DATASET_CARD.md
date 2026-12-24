# Dataset card

## Training and test data: glioma MRI from the Medical Segmentation Decathlon

| | |
|---|---|
| Source | Task01_BrainTumour, [Medical Segmentation Decathlon](http://medicaldecathlon.com). Taken from the BraTS 2016 and 2017 challenges, 19 institutions |
| Papers | [Antonelli et al. 2022](https://doi.org/10.1038/s41467-022-30695-9), [Simpson et al. 2019](https://arxiv.org/abs/1902.09063) |
| Licence | [CC-BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
| Patients | Glioblastoma and lower-grade glioma. No other disease and no healthy brains |
| Series | T1, T1 after contrast, T2 and FLAIR, already aligned, skull-stripped and resampled to 1 mm by the providers |
| Labels | Expert outlines: 1 swelling or infiltration, 2 non-enhancing tumour, 3 enhancing tumour |

The 7.6 GB archive is not part of this repository. To prepare it:

```bash
python -m ml.preprocessing.tumour Task01_BrainTumour.tar ../tumour-data/grid
```

## Splits, by patient

| Set | Patients | Scans |
|---|---|---|
| Training | 206 | 258 |
| Choosing the best checkpoint | 30 | 30 (20 used) |
| Test | 60 | 60, one per patient |

Of 484 scans, 105 are exact copies and were dropped. Another 11 repeat scans of test patients and the other scans of validation patients were left out. How patients were recognised is in [docs/02-dataset-report.md](docs/02-dataset-report.md).

## Pictures for the picture network
Single slices, cut to the head and resized to 256 × 256. The code is `ml/preprocessing/pictures.py`.

| Source | What it holds | Training | Validation | Test |
|---|---|---|---|---|
| [Cheng 2017](https://doi.org/10.6084/m9.figshare.1512427) | T1 after contrast, with the skull. Glioma, meningioma, pituitary tumour. 233 numbered patients, two hospitals in China | 164 patients, 2,213 pictures | 23 patients, 276 | 46 patients, 575 |
| [BRISC 2025](https://doi.org/10.6084/m9.figshare.30533120), no tumour | Mixed pictures without a tumour, some with other disease | 973 pictures | 82 | 152 |
| BRISC 2025, extra tumours | Not found in Cheng. No patient numbers | 275 pictures | None | None |
| Slices of the 3D scans above | All four series, skull removed. Same split by patient | 1,543 pictures | 180 | 360 |

- **BRISC repeats Cheng.** 4,518 of its 4,793 tumour pictures were copies, some mirrored, and its own test folder holds near copies of its training pictures. We dropped the copies and split by Cheng's patient numbers.
- The pictures without a tumour have no patient numbers. Look-alikes were kept in one set, but one person may still be in two sets.
- **Licence.** Neither record states a licence in its files or its listing. The pictures are not in this repository. Check the terms with the authors before using the picture network's weights commercially.

## Scans from another hospital: LUMIERE
| | |
|---|---|
| Source | [LUMIERE](https://figshare.com/collections/The_LUMIERE_Dataset_Longitudinal_Glioblastoma_MRI_with_Expert_RANO_Evaluation/5904905), University Hospital Bern. 91 glioblastoma patients, scanned over time |
| Licence | CC0 |
| Used here | 36 scan dates, 474 MB: 20 random patients before surgery, and 8 random patients with two later scans in a row (5 rated progressive, 3 stable) |
| Used for | Comparing NEO with a pretrained nnU-Net, and one demo patient. **Never for training** |
| Outlines | Made by software (HD-GLIO). They cannot prove accuracy |
| Expert input | Ratings of each date (RANO) |

Results: `ml/evaluation/results_lumiere.json` and [MODEL_CARD.md](MODEL_CARD.md).

## Demonstration scans
`demo/scans` holds four scans of three **test** patients, picked before any result was known. Names, ages, dates and histories in the demo are invented. `demo-picture.png` is one slice of the first of them. Two scans of one LUMIERE patient show the comparison over time. One more demo scan is an average healthy brain made from the ICBM 152 template. See [demo/scans/README.md](demo/scans/README.md).

## Software-test scans
`ml/preprocessing/synthetic.py` draws simple shapes on the ICBM 152 template. They test geometry and the workflow. No network is trained or scored on them.

## Limits
- One training dataset. Scans are older research scans, cleaned and aligned by experts. Hospital scans are messier.
- Skull-stripping was checked by hand by the providers. The app's own brain outline is much simpler.
- No age, sex, ethnicity, grade or scanner is given, so no subgroup can be checked.
- No scans from Pakistan are known to be included.
- Nothing here can show whether a lesion **is** a tumour, because every scan has one.

## Adding hospital data
Only with ethics approval, consent or a waiver, a data-sharing agreement, removed identifiers and faces, and splits by patient and by hospital. Never commit it to the repository.
