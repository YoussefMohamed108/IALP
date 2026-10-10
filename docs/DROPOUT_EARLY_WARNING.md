# Dropout early-warning module

This module is an advisor-support tool, not an automated decision system. Only an assigned academic advisor can calculate or view a numeric risk estimate. Students, teachers, and administrators do not receive the score.

## Model and evaluation

The production candidate is an XGBoost binary classifier trained on the UCI *Predict Students' Dropout and Academic Success* dataset. It predicts a known dropout outcome after first-semester results and before the final programme outcome. Unresolved `Enrolled` records are excluded from supervision.

The held-out result stored in `data/models/dropout/metadata.json` is:

| Metric | Result |
|---|---:|
| F1 | 0.8702 |
| Precision | 0.8671 |
| Recall | 0.8732 |
| ROC-AUC | 0.9502 |
| PR-AUC | 0.9464 |

The decision threshold (0.53) was selected on a separate validation partition, never on the held-out test partition. Protected demographic fields—including gender, age, nationality, disability, marital status, and parents' education/occupation—are excluded. Financial support/status signals are retained because they are actionable through institutional support, but they require governance review before a real pilot.

OULAD also has a leakage-safe day-60 research pipeline in `scripts/train_dropout_model.py`. Its future-withdrawal F1 is materially below the proposal target, so it is retained as an honest domain benchmark and is not the deployed candidate.

## Training

Install the small tabular-model environment and train on CUDA:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dropout.txt
.\.venv\Scripts\python.exe scripts\train_dropout_uci_model.py --device cuda
```

Artifacts are written to `data/models/dropout/` and intentionally excluded from Git. `metadata.json` records the exact dataset hash, split, feature medians, protected exclusions, metrics, and model version.

## Serving and explanations

`ai_services.dropout_predictor` is an independent FastAPI service on port 8014. It uses the XGBoost model's native exact TreeSHAP contributions, returning the five strongest risk-increasing or protective associations. Explanations explicitly avoid causal language and every response requires advisor review.

`run-gpu.ps1` and the packaged application start this service automatically when the artifact exists. Training uses CUDA; inference defaults to CPU so Qwen retains GPU memory.

## Data and safety boundaries

- The database stores each feature snapshot, score, warning status, model version, and explanation for auditability.
- A new assessment updates the advisor-visible latest risk; it never triggers an intervention automatically.
- Missing optional inputs use training-set medians and are visible in the saved snapshot/model contract.
- Public benchmark performance is not proof of performance or fairness at MSA University. A permissioned institutional validation, subgroup audit, drift baseline, and advisor review protocol remain mandatory before a pilot.
