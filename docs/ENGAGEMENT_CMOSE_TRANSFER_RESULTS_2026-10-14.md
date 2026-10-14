# Open-access engagement dataset study: CMOSE

Completed and independently verified on 14 October 2026. Editable handover and experiment record.

## Outcome

**An ungated alternative was found, downloaded and tested: CMOSE. Keep the current engagement model.** The CMOSE-assisted configuration did not improve the overall validation results and did not pass the replacement gate. The existing `model.pt`, `model.ts` and `metadata.json` are unchanged. No application, EXE, website or GitHub release was changed by this experiment.

Three CMOSE-assisted runs averaged **52.62% validation accuracy**, compared with **55.42% for the current model** under matching float32 evaluation. A DAiSEE-only control averaged **53.00%**. The configured 63.59% target remains unmet. These are validation results, not new test results or measured classroom accuracy.

## 1. Source and access

- Dataset: [CMOSE official Hugging Face repository](https://huggingface.co/datasets/cwuau/CMOSE).
- Provenance: [authors' project](https://jasonwuchi.github.io/CMOSE/) and [CMOSE paper, CVPR Workshops 2024](https://arxiv.org/abs/2312.09066), Chi-Hsuan Wu et al., pp. 4636–4645.
- Verified unauthenticated repository access: not gated, not private; no account token or access request used.
- Dataset card license: **CC BY-SA 4.0**. The original README and attribution are retained. Any future redistribution of data or derived weights needs appropriate notices and a separate license review; this task did not publish either.
- Pinned revision: `5e951240767f68fd454673b4f7606354fb28f63f`.
- Downloaded `final_data_1.json`, **257,198,845 bytes**, plus the README. The full multimodal repository was not downloaded.
- Original SHA-256: `65ef301538bb2d5f8419d45ea6ccbbf971eab4ac0b501b38b7aae216e3c60ef0`.
- Local directory: `data/datasets/raw/engagement/cmose-visual-20261014/`.

**Important limitation:** this release provides pre-extracted I3D visual features, not raw video footage. It can support auxiliary feature-domain experiments, but cannot directly provide new pixels for fine-tuning our R3D camera encoder. The authors' exact feature-stream/preprocessing configuration is not fully pinned. I3D and R3D features were therefore kept as separate input domains, never assumed interchangeable.

Other official leads were less suitable for the requested no-request route: MHHRI requires an agreement/password; DIPSER describes access applications; the linked Boston University student-data download page returned 404. These observations are access checks on this date, not permanent claims about availability. The earlier EngageNet request draft remains unsent.

## 2. Dataset audit and conservative cleaning

The released JSON contains **12,197 records**, whereas the paper reports 12,193. Actual released counts were used. No labels, original files or DAiSEE examples were modified.

| Audit item | Result |
|---|---:|
| Original released records | 12,197 |
| Empty embedding vectors, excluded | 295 |
| Exact duplicate groups, compared as float32 | 30 |
| All members of duplicate groups, excluded | 60 |
| Remaining records across original splits | 11,842 |
| Retained official training records actually used | **8,522** |

Some duplicate vectors have conflicting labels. All members were excluded; no preferred label was selected. Empty vectors were not zero-filled. Both exclusions were declared in the protocol **before training or candidate validation**, and every affected ID/split/label/reason was saved in `exclusions.json`. No agreement-score or prediction-based filtering was applied.

| CMOSE label | Class mapping | Retained training examples |
|---|---:|---:|
| Highly Disengage | 0 | 246 |
| Disengage | 1 | 1,560 |
| Engage | 2 | 5,911 |
| Highly Engage | 3 | 805 |

Only the original `train` split entered learning and normalization. `unlabel` is the authors' validation split, not an unlabeled training pool; it and `test` were used only for inventory/duplicate auditing. The retained source artifact is `official-train-only.npz`, SHA-256 `94684e41d8206f2e75ec59175ca3c71c7f0f235e8c4c8eae61de8f986807615f`.

The original CMOSE random split has overlapping session-person identifiers (101 train/validation, 100 train/test, 100 validation/test). These identifiers do not establish global participant identity. We make **no CMOSE held-out generalization claim**. Cross-dataset participant identity cannot be proved from the released features; no face-identification analysis was attempted.

Receipt detail: `source-and-audit.json` field `split_counts` counts nonempty rows **before duplicate exclusion**. `training_label_counts` and `train_only_rows` describe the final 8,522 training rows. Do not interchange them.

## 3. What was trained

The [prospective protocol](ENGAGEMENT_CMOSE_TRANSFER_PROTOCOL_2026-10-14.md) and its source/data hashes were fixed before execution. This was a new bounded study, not a rerun of earlier R3D/VideoMAE trials.

1. Extract 512-dimensional DAiSEE features with the **frozen current R3D encoder**, using its original eight-frame YuNet input spanning approximately 8.8 seconds. The current network repeats these internally to sixteen frames.
2. Train distinct adapters for 512-dimensional DAiSEE/R3D and 1,024-dimensional CMOSE/I3D inputs, with a shared four-class classifier. Initialize the target classifier to reproduce the current model's logits.
3. Compare **DAiSEE-only** versus **DAiSEE + CMOSE transfer**, each with seeds 42, 89 and 20261014. Six new decision-head runs, not six newly fine-tuned video backbones.

The source branch has ten warmup epochs and class-centroid alignment to DAiSEE training features. Joint training uses weighted cross-entropy, frozen-baseline distillation, and fixed source/alignment coefficients. Means, standard deviations, class weights and centroids are all computed from training data only. The complete architecture/loss/optimizer settings are in the protocol and training script.

- GPU: **NVIDIA RTX 5070 Ti**, PyTorch 2.11.0+cu128, float32, TF32 disabled; no CPU training fallback.
- Maximum 30 joint epochs per run, early-stopping patience six; **seven joint epochs completed per run**, with epoch one selected in all six runs. There were 42 joint/target epochs plus 30 source-only warmup epochs.
- Recorded study duration: **84.02 seconds**, including approximately 54.51 seconds of feature extraction. This short duration is expected for small heads over cached/frozen features; it is not full video-backbone training.
- Source warmup loss decreased, but target validation results did not improve. Training loss alone was not used as evidence of success.
- Original checkpoints, resumable optimizer states, logs and protocol are preserved. Completed runs are protected against accidental rerun. No extra coefficients, seeds or test-based tuning were tried after these results.

## 4. Matched DAiSEE validation results

All comparisons below use **the same complete 1,429 validation clips from 19 participants**, with class counts 23 / 143 / 813 / 450. Training has 5,358 clips from 69 participants. The audit checked clip identity, labels, ordering, participant disjointness and cache fingerprints against the full official inventory.

The baseline is freshly evaluated in the **same float32 precision** used by the transfer heads. Earlier experiments reported 55.49% with BF16; this study's 55.42% is one fewer correct validation prediction (792 rather than 793), **not a changed or degraded saved model**. Compare candidates with their matched baseline, not whichever precision produces a preferred number.

Accuracy, balanced accuracy and recall are percentages. Macro-F1 is on a 0–1 scale. Family means average three independently seeded heads; they are not ensemble predictions.

| Model / condition | Accuracy | Macro-F1 | Balanced accuracy | Class-0 recall | Class-1 recall | Passing seeds |
|---|---:|---:|---:|---:|---:|---|
| Current model, matched float32 baseline | **55.42%** | **0.2985** | **29.97%** | 0.00% | 9.09% | Baseline |
| DAiSEE-only head control, mean | 53.00% | 0.2977 | 29.89% | 0.00% | 13.99% | 0/3 |
| CMOSE-assisted transfer, mean | 52.62% | 0.2962 | 29.77% | 0.00% | 14.22% | **0/3** |

CMOSE transfer is **2.80 percentage points below the current model**, and **0.37 points below the DAiSEE-only control**. It improves class-1 recall but loses overall accuracy, macro-F1 and balanced accuracy. All models still miss every one of the 23 class-0 validation examples.

Always predicting the largest validation class scores 56.89%. Keeping the current model is a nonregression decision, **not a claim that its quality is sufficient for grading, attendance penalties or other consequential decisions**.

### Selected checkpoint from every run

| Condition | Seed | Selected / completed epoch | Accuracy | Macro-F1 | Balanced accuracy | Class-0 recall | Class-1 recall |
|---|---:|---|---:|---:|---:|---:|---:|
| DAiSEE-only | 42 | 1 / 7 | 52.90% | 0.2964 | 29.78% | 0.00% | 13.99% |
| DAiSEE-only | 89 | 1 / 7 | 53.04% | 0.2988 | 29.99% | 0.00% | 13.99% |
| DAiSEE-only | 20261014 | 1 / 7 | 53.04% | 0.2979 | 29.91% | 0.00% | 13.99% |
| CMOSE transfer | 42 | 1 / 7 | 52.90% | 0.2967 | 29.84% | 0.00% | 14.69% |
| CMOSE transfer | 89 | 1 / 7 | 52.27% | 0.2958 | 29.70% | 0.00% | 13.99% |
| CMOSE transfer | 20261014 | 1 / 7 | 52.69% | 0.2962 | 29.76% | 0.00% | 13.99% |

## 5. Replacement and test decision

The unchanged gate requires strictly higher accuracy and macro-F1, no reduction in balanced accuracy or either scarce-class recall, a passing three-seed mean, and at least two individually passing seeds. This dataset study additionally requires the CMOSE mean to beat the DAiSEE-only control's accuracy without reducing macro-F1.

**No condition passed.** Therefore:

- `selected: null`.
- `eligible_for_runtime_verification: false`.
- `promoted: false`.
- No candidate test predictions, test-feature cache, test bootstrap or candidate runtime export was generated. These later gates were **not reached**, not passed.
- No replacement, model migration, EXE rebuild or deployment was performed.

The earlier current-model historical-test result of 53.08% (947/1,784) remains a **previously measured result**, not a new CMOSE result. See the [earlier report](ENGAGEMENT_IMPROVEMENT_RESULTS_2026-10-14.md). Do not compare a candidate validation percentage directly against that test percentage. The historical test includes only four class-0 examples, a serious limitation. No 63.59% target achievement is claimed.

## 6. Independent verification

`scripts/verify_engagement_cmose_results.py` was run after training. It independently rebuilt confusion matrices/accuracy/F1/recall; reconstructed the exact source cleaning and official-training membership from the preserved original JSON; checked DAiSEE identity and participant separation; verified all source/protocol/checkpoint hashes; and reproduced inference for all six selected heads on the GPU.

- All 1,429 validation identities and labels match for every selected head.
- Fresh GPU logits versus saved predictions: **maximum absolute difference 0.0** for all six heads.
- Training-only normalization/baseline buffers match freshly recomputed values.
- Selected epochs, per-seed gates and arithmetic family means verified.
- Source cleaning: precisely 295 empty and 60 duplicate records excluded; no other records filtered.
- No candidate-test artifacts found after the failed validation gate.
- Full Python regression suite: **356 passed, seven deprecation warnings**, 60.80 seconds. Warnings concern Starlette/httpx and joblib/NumPy, not failed engagement tests.
- Receipt: `data/models/engagement/cmose-transfer-study-20261014/verification.json`.

Active SHA-256 values, checked before/after the study and independently afterward:

| Active artifact | Unchanged SHA-256 |
|---|---|
| `model.pt` | `8c4d3a91ee56b5908aa6355d736b80ceaeadbd8942d87b929c860ad5c561565f` |
| `model.ts` | `5b166a33f0596e51b14d10729bd3a483a6f46cd4c56941f9a55c48e9424b46df` |
| `metadata.json` | `14e73aad1df7985dc0cab5dfbe3584825ced33cbdac15c315af61a0dca3fb8af` |

No promotion was attempted, so no new export/runtime compatibility claim is needed. The existing model and previous camera timing fix remain in place.

## 7. Interpretation and next useful work

This result rejects **this fixed CMOSE-to-R3D feature-transfer configuration**, not every possible use of CMOSE. It shows no evidence that adding these source features improved our current camera model. Plausible explanations include feature-domain mismatch, different engagement annotation/cohort conditions, and insufficient target examples for the rarest class; the experiment does not establish which cause dominates.

The computer-vision review kept the two feature spaces separate; verification safeguards prevented a minority-class improvement from hiding an overall regression. Repeated use of the same DAiSEE validation split also limits how confidently future tuned gains can be interpreted.

Recommended next direction: finish the existing human review of the 247 low/very-low DAiSEE training clips and obtain an independent, consented raw-video evaluation/training set with enough disengaged examples. Raw video is needed to directly improve the deployed pixel encoder. Any new data collection needs explicit participant consent and a fresh split before model selection. CMOSE's other released modalities could support a separately specified experiment, but they were **not downloaded or shown to improve this model here**. Avoid endless validation tuning or lowering the replacement gate to claim success.

## 8. Files for continuation

- Fixed design: `docs/ENGAGEMENT_CMOSE_TRANSFER_PROTOCOL_2026-10-14.md` (hash-locked; do not edit retrospectively).
- Source preparation: `scripts/prepare_cmose_transfer.py`.
- Research model only: `ai_services/engagement_transfer.py`.
- Trainer: `scripts/train_engagement_cmose_transfer.py`.
- Guarded launcher: `scripts/start-cmose-study.ps1` (completed run refuses restart).
- Independent auditor: `scripts/verify_engagement_cmose_results.py`.
- New unit tests: `tests/test_cmose_transfer.py`.
- Experiment artifacts: `data/models/engagement/cmose-transfer-study-20261014/` — protocol, report, selection, six checkpoint directories, histories, predictions and verification.
- Logs: `data/logs/engagement-cmose-20261014-104314.stdout.log` and `.stderr.log`.
- Source/audit artifacts: `data/datasets/raw/engagement/cmose-visual-20261014/` — unmodified original, original README, train-only NPZ, exclusions and receipts.

To repeat verification without training or touching the active model, from the repository root:

```powershell
.\.venv\Scripts\python.exe -m scripts.verify_engagement_cmose_results
.\.venv\Scripts\python.exe -m pytest tests -q
```

Do not rerun the completed training study, change its protocol retrospectively, or deploy its rejected weights. A new hypothesis should have a separate prospective protocol and artifact directory.
