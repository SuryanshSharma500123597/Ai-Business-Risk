# HGB model artifact: UCI Taiwanese Bankruptcy (research only)

| File | In Git | Contents |
|---|---|---|
| `hist_gradient_boosting_metadata.json` | yes | Model metadata: the 94 feature names in order, schema `uci572-94-v1`, decision threshold `0.041514`, `random_state` 42, training fingerprint and data provenance. |
| `hist_gradient_boosting_model.joblib` | **no** (git-ignored) | The trained scikit-learn `HistGradientBoostingClassifier`. |

## Why the model binary is not committed

A `.joblib` file is a pickle. Loading a pickle can execute arbitrary code, so only load files you
generated yourself or got from a source you trust. Regenerate it locally instead of downloading it.

## Regenerate

```powershell
python -m backend.external_data.hgb_uci_pipeline
```

This needs the dataset at `data/raw/uci/data.csv`, which is also not in the repository: UCI Machine
Learning Repository dataset 572, *Taiwanese Bankruptcy Prediction*, CC BY 4.0, DOI
[10.24432/C5004D](https://doi.org/10.24432/C5004D). The pipeline is deterministic (fixed seed, no
network). It rewrites **both** files here, and the regenerated metadata should match the committed
version. It drops the constant ` Net Income Flag` column (94 features, not 95), trains on a stratified
80% split, picks the threshold by cross-validation on the training part only, and evaluates on the
held-out 20% once.

## Scope

This is a research artifact. **The application does not use it.** The UCI columns are undocumented,
rescaled ratios, so ratios computed from a company's own financial statements are not comparable to
them. The dataset also has no company identifier or dates, so the random split is not out-of-time
validation. See `docs/ml-engine/model-comparison.md` for the comparison and
`docs/evidence/phases-a-c/supervised-cv/` for the raw evidence.
