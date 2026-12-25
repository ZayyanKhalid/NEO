# Third-party material

**Medical Segmentation Decathlon, Task01_BrainTumour.** The scans directly in `demo/scans`, the model in `frontend/public/demo-brain.glb` and the training of both networks come from this dataset, licensed [CC-BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
Credit: Antonelli M. et al., The Medical Segmentation Decathlon, Nat Commun 2022, https://doi.org/10.1038/s41467-022-30695-9, and the BraTS 2016 and 2017 contributors. The changes we made are listed in `demo/scans/README.md`. Whether network weights count as adapted material is not settled law. To be safe, share them under the same licence.

**LUMIERE.** The two scans in `demo/scans/lumiere` come from the LUMIERE dataset (Suter Y. et al., The LUMIERE dataset: Longitudinal Glioblastoma MRI with expert RANO evaluation, Scientific Data 2022), CC0. The changes we made are listed in `demo/scans/README.md`.

**Pretrained nnU-Net.** `ml/checkpoints/nnunet_brats21.pt` is the second-opinion model. It is one of the five models published by BAMF Health at https://zenodo.org/records/11582627, licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We did not train it. Our changes: weights used only in training were removed and the rest was stored in half precision. The network code in `backend/inference/nnunet.py` was rewritten by us from the published plan. The method: Isensee F. et al., nnU-Net, Nat Methods 2021. It learned from the BraTS 2021 training set.

**Qwen3-4B.** Not included. Qwen3-4B-Instruct-2507 is an optional language model by the Qwen team, Apache 2.0.

**Picture collections.** The picture network also learned from two public collections. No picture from them is included here, and neither states a licence, so ask the authors before any use beyond research.
Cheng J., brain tumor dataset, figshare 2017, https://doi.org/10.6084/m9.figshare.1512427. Used in Cheng J. et al., PLOS ONE 2015.
Fateh A. et al., BRISC: Annotated Dataset for Brain Tumor Segmentation and Classification, Scientific Data 2026, https://doi.org/10.1038/s41597-026-06753-y, files at https://doi.org/10.6084/m9.figshare.30533120.

**ICBM 152 Nonlinear 2009 template.** The demo scan without a tumor and the software-test scans are derived from this template.
Copyright (C) 1993–2009 Louis Collins, McConnell Brain Imaging Centre, Montreal Neurological Institute, McGill University.
McGill allows anyone to use, copy, modify and distribute it without fee, as long as this copyright notice stays with every copy. It comes with no warranty. See the [McGill page](https://www.mcgill.ca/bic/icbm152-152-nonlinear-atlases-version-2009).
The nilearn package, which supplies the file, lists the licence as unknown. Confirm the terms before commercial use.

**pynetdicom.** Receives scans over DICOM. By the pynetdicom contributors, MIT licence. Installed from PyPI, not included here.

**Clinical sources.** `knowledge_base/cards/` holds short paraphrased statements with links. Each card names its publisher and licence.

**Fonts.** IBM Plex and Noto Nastaliq Urdu, SIL Open Font License 1.1.
