# Dataset report

NEO starts with glioma, because public MRI scans with expert outlines exist for it.

| Source | What it is | Decision |
|---|---|---|
| [Medical Segmentation Decathlon, Task01](https://registry.opendata.aws/msd/) | 750 glioma MRI studies, 484 with public outlines, four series each. CC-BY-SA 4.0 | **Used** |
| [BraTS 2021](https://www.cancerimagingarchive.net/analysis-result/rsna-asnr-miccai-brats-2021/) | Glioma MRI with expert outlines, CC BY 4.0 | Planned. 142 GB and a special download program. It may repeat patients of the Decathlon set, which came from BraTS 2016 and 2017 |
| [LUMIERE](https://figshare.com/collections/The_LUMIERE_Dataset_Longitudinal_Glioblastoma_MRI_with_Expert_RANO_Evaluation/5904905) | 91 glioblastoma patients scanned on many dates, CC0 | **Used** to test on another hospital and for the follow-up demo. Its outlines were made by software, so they cannot prove accuracy. Bern also gave scans to early BraTS, so overlap cannot be ruled out |
| BraTS 2023 and later | Larger, more tumour types | Not used. Needs registration and a signed data form |
| [Kaggle brain tumour MRI](https://www.kaggle.com/datasets/masoudnickparvar/brain-tumor-mri-dataset) | 2D pictures | Not used. No outlines, no 3D |
| [Cheng 2017](https://doi.org/10.6084/m9.figshare.1512427) | 3,064 outlined pictures of 233 numbered patients | **Used** for the picture network |
| [BRISC](https://doi.org/10.6084/m9.figshare.30533120) | 6,000 pictures, 1,207 without a tumour | **Partly used** for the picture network. Most of its tumour pictures are copies of Cheng |
| [ICBM 152 2009 template](https://www.mcgill.ca/bic/icbm152-152-nonlinear-atlases-version-2009) | Average healthy brain | Used for one demo scan without a tumour and for software tests |

## A problem we found in the dataset
The 484 outlined scans are **not** 484 patients. The archive does not say so, and gives no patient numbers. We found:

- **105 scans are exact copies** of another scan under a different name, many with a slightly different expert outline.
- **29 patients were scanned more than once.**
- That leaves **296 patients**.

A random split would have put copies of training scans into the test set and made the results look better than they are. We recognise a patient by the brain outline, which is identical in all scans of one patient, and split by patient. The code is `groups()` in `ml/preprocessing/tumour.py`.

The copies also show how well two expert outlines of the same scan agree. On average they overlap with a Dice of 0.93 for the whole tumour, 0.88 for the tumour core and 0.87 for enhancing tumour. A network cannot meaningfully do better than that here.

## What is still missing
1. Scans of metastases, lymphoma, infections and healthy brains, with confirmed diagnoses.
2. Scans from hospitals in Pakistan.
3. Age, sex, tumour grade and scanner for each scan, which the archive does not give.
4. One whole hospital kept out of training as the test set.
