# Demo scans

Four brain MRI scans of three patients, copied from **Task01_BrainTumour** of the Medical Segmentation Decathlon.

- **Source:** http://medicaldecathlon.com, described in Antonelli et al., Nat Commun 2022 (https://doi.org/10.1038/s41467-022-30695-9) and Simpson et al. 2019 (https://arxiv.org/abs/1902.09063). The scans come from the BraTS 2016 and 2017 challenges.
- **Licence:** [CC-BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). If you share these files or changed versions of them, credit the source and keep this licence.
- **Changes made here:** each file was split into one file per MRI series, brightness was rescaled to 500 grey levels, and the label numbers follow this project (1 swelling, 2 non-enhancing tumour, 3 enhancing tumour).

| Name here | Name in the archive | Contents |
|---|---|---|
| demo-a | BRATS_200 | Large enhancing tumour |
| demo-a-second | BRATS_203 | Another scan of the same patient. The archive does not say which scan came first |
| demo-b | BRATS_052 | Enhancing tumour with a large non-enhancing part |
| demo-picture.png | BRATS_200 | One slice of demo-a after contrast, enlarged three times, to show an upload of a single picture |
| demo-c | BRATS_029 | Tumour that does not enhance |

These four belong to the test group, so the networks never trained on these patients. Names, ages, dates and histories shown in the demo are invented.

## Follow-up patient, in `lumiere/`
Two scans of one patient with glioblastoma, 14 and 24 weeks after the first scan, from **LUMIERE** (Suter et al., University Hospital Bern).

- **Source:** https://figshare.com/collections/The_LUMIERE_Dataset_Longitudinal_Glioblastoma_MRI_with_Expert_RANO_Evaluation/5904905
- **Licence:** CC0.
- **Changes made here:** negative values were set to zero, the second scan was averaged to 1 mm, the empty border was cut off, and brightness was rescaled to 500 grey levels.
- **Why this patient:** it was chosen for the demo because both scans are detailed and the change is easy to see. It is **not** typical. The results on all 36 LUMIERE scans are in the model card.
- **Who rated it:** the experts of LUMIERE rated both dates as progressive disease.
- Our networks never trained on LUMIERE. Bern also gave scans to early BraTS, the source of our training data, so we cannot rule out that a patient is in both. Age, dates and history in the demo are invented.
