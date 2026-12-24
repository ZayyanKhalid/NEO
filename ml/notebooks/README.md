# Notebooks

There are no notebooks. Data preparation, training and evaluation are scripts, so every run can be repeated from a saved config:

```bash
python -m ml.preprocessing.tumour Task01_BrainTumour.tar ../tumour-data/grid
python -m ml.training.train_tumour ml/configs/unet3d_tumour.json
python -m ml.training.train_tumour ml/configs/attn_res_unet3d_tumour.json
python -m ml.evaluation.evaluate Task01_BrainTumour.tar
python -m ml.evaluation.input_check
```

Do not save notebooks with patient images or outputs in this folder.
