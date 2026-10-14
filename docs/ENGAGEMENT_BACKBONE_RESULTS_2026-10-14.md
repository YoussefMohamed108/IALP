# Engagement model study — final results

Completed: 14 October 2026, 02:18:51 Africa/Cairo. Final integrity audit: 02:20:56.

## Decision

**Keep the current model, `daisee-r3d18-k400-yunet-1.0.0`.** The corrected R3D and VideoMAE experiments completed on the NVIDIA RTX 5070 Ti, but neither family passed the predeclared replacement gate. Seven training runs completed: one R3D face screening run, three R3D body runs, and three VideoMAE body runs.

Some candidates increased overall validation accuracy, but they reduced macro-F1 and recognition of the scarce low-engagement class. This is not an acceptable improvement for an engagement detector. No checkpoint was installed, no application inference code was changed, and no release, website deployment, or GitHub push was performed.

**The configured 63.59% accuracy target has not been reached.** The current model scored 53.08% on the complete historical test set. No candidate qualified for test evaluation, so this study does not establish a candidate test accuracy. The protocol separately records a published reference of 63.9%; that is not the same number as the configured target, and cross-paper comparisons are not a deployment guarantee.

## 1. Data and comparison conditions

All results below concern the four DAiSEE engagement labels, ordered 0 (very low), 1 (low), 2 (high), and 3 (very high).

| Official split | Clips | Participants | Class 0 | Class 1 | Class 2 | Class 3 |
|---|---:|---:|---:|---:|---:|---:|
| Training | 5,358 | 69 | 34 | 213 | 2,617 | 2,494 |
| Validation | 1,429 | 19 | 23 | 143 | 813 | 450 |
| Test | 1,784 | 21 | 4 | 84 | 882 | 814 |

The audit checked complete labelled inventories, unique clip identities, labels and ordering in saved predictions, and disjoint participants across splits. Both AVI and MP4 files were included. Earlier AVI-only training/test counts were 4,852/1,638; do not directly compare those older metrics with these full-inventory results.

The current baseline used its original eight-frame face preprocessing. New candidates used sixteen distinct temporal positions spanning approximately 6%–94% of each clip. R3D was initialized from the accepted video weights. VideoMAE used the pinned Kinetics-pretrained checkpoint documented in the [study protocol](ENGAGEMENT_BACKBONE_STUDY_2026-10-14.md).

The test set has already been examined in previous project experiments. It is a **historical regression benchmark**, not a new, independent external validation set.

## 2. Validation results — comparable across all models

These measurements use the same 1,429 validation clips. Family means are arithmetic means across seeds 42, 89, and 20261014, **not an ensemble**. Accuracy, balanced accuracy and recalls are percentages; macro-F1 is on a 0–1 scale. Balanced accuracy averages recall across the four classes; macro-F1 gives each class equal weight.

| Model | Accuracy | Macro-F1 | Balanced accuracy | Class-0 recall | Class-1 recall | Passing seeds |
|---|---:|---:|---:|---:|---:|---|
| Current accepted model | 55.49% | 0.2970 | 29.88% | 0.00% | 8.39% | Baseline |
| Corrected R3D body, three-seed mean | 59.02% | 0.2732 | 29.19% | 0.00% | 0.47% | 0/3 |
| VideoMAE body, three-seed mean | 57.27% | 0.2746 | 29.32% | 0.00% | 0.23% | 0/3 |

Always predicting the most frequent validation class would score **56.89% accuracy**. This is why headline accuracy alone is misleading: the current model is below that trivial accuracy baseline, and the new models' small advantage over it does not imply useful recognition across engagement levels. Retaining the current model is a nonregression decision, not a claim that it is sufficiently accurate.

### Every completed run

Each row uses the checkpoint selected by the locked validation rule, not necessarily the final epoch or the epoch with the highest accuracy alone. The rule first prefers full nonregression, then ranks by `0.6 × accuracy + 0.4 × macro-F1`.

| Variant | Seed | Epochs completed | Selected epoch | Accuracy | Macro-F1 | Balanced accuracy | Class-1 recall | Gate |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| R3D face, screening only | 42 | 7 | 3 | 56.40% | 0.2874 | 29.31% | 6.29% | Fail |
| R3D body | 42 | 6 | 2 | 59.20% | 0.2753 | 29.41% | 0.00% | Fail |
| R3D body | 89 | 7 | 3 | 58.99% | 0.2710 | 28.96% | 1.40% | Fail |
| R3D body | 20261014 | 10 | 6 | 58.85% | 0.2733 | 29.18% | 0.00% | Fail |
| VideoMAE body | 42 | 10 | 6 | 57.10% | 0.2674 | 28.56% | 0.00% | Fail |
| VideoMAE body | 89 | 9 | 5 | 56.12% | 0.2890 | 30.61% | 0.70% | Fail |
| VideoMAE body | 20261014 | 5 | 1 | 58.57% | 0.2675 | 28.79% | 0.00% | Fail |

Class-0 recall is zero for every row and for the current baseline. The body view won R3D's seed-42 screening by the predeclared ranking and was therefore replicated. The face variant was not independently established across three seeds.

### Why no replacement was allowed

- R3D's mean accuracy improved by 3.52 percentage points, but its mean macro-F1 fell from 0.2970 to 0.2732. Its mean class-1 recall fell from 8.39% to 0.47%.
- VideoMAE's mean accuracy improved by 1.77 percentage points, but its mean macro-F1 fell to 0.2746. Its mean class-1 recall fell to 0.23%.
- Neither family had even one passing selected seed; at least two passing seeds and a passing mean were required.
- No selected checkpoint passed all requirements: higher accuracy and macro-F1, nondecreasing balanced accuracy, and nondecreasing recall in both scarce classes.

## 3. Test results — current model only

Because both candidate families failed validation, candidate test predictions were deliberately **not generated**. `selection.json` contains `selected: null`; `test-comparison.json` contains `candidate: null`, `eligible_for_runtime_verification: false`, and `promoted: false`.

| Complete historical test, 1,784 clips | Current model |
|---|---:|
| Correct classifications | 947 / 1,784 |
| Accuracy | 53.08% |
| Macro-F1 | 0.3038 |
| Balanced accuracy | 30.36% |
| Majority-class accuracy | 49.44% |
| Class-0 recall | 0 / 4 = 0.00% |
| Class-1 recall | 10 / 84 = 11.90% |
| Class-2 recall | 590 / 882 = 66.89% |
| Class-3 recall | 347 / 814 = 42.63% |

Confusion matrix, rows = true label and columns = predicted label:

| True / predicted | 0 | 1 | 2 | 3 |
|---|---:|---:|---:|---:|
| 0 | 0 | 0 | 3 | 1 |
| 1 | 0 | 10 | 57 | 17 |
| 2 | 0 | 38 | 590 | 254 |
| 3 | 0 | 15 | 452 | 347 |

The stored baseline accuracy Wilson interval is 50.76%–55.39%. This is a descriptive **clip-level** interval; it does not account for correlations between clips from the same participant and is not the promotion gate.

The planned paired participant-bootstrap test gate was **not reached**, not passed. It requires a validation-eligible candidate and matched baseline/candidate predictions, with the lower bound of the 95% accuracy-improvement interval above zero. We did not evaluate a rejected candidate just to produce a test score or search for a favourable result.

`selection.json` is the saved pre-test decision snapshot; its `test_opened: false` field should not be interpreted as saying that the baseline test was never evaluated. The baseline-only evaluation appears separately in `test-comparison.json` and `report.json`.

## 4. Training execution

- Hardware: NVIDIA GeForce RTX 5070 Ti; CUDA training with BF16 and PyTorch 2.11.0+cu128. No CPU training fallback.
- Effective batch size: 16. R3D used batch 16; VideoMAE used batch 8 with two-step gradient accumulation and gradient checkpointing.
- Progressive unfreezing: head first, late blocks second, full backbone from epoch three; R3D BatchNorm remained frozen.
- Moderate class-weighted cross-entropy, label smoothing 0.02, cosine learning-rate schedule, and bounded early stopping were used as locked before the runs.
- Recorded study duration: 4,720.40 seconds, approximately **78.7 minutes**, excluding prior cache preparation and checkpoint download.
- R3D run durations totalled approximately 14.5 minutes; VideoMAE run durations totalled approximately 61.2 minutes. The remaining study time includes baseline evaluation and final cache/evaluation work.
- All seven runs produced complete histories, selected checkpoints, resumable checkpoints, result JSON files and validation predictions. No retraining was launched after completion.
- A process check after completion found no remaining study training process. GPU utilization was 4% at that check; other desktop/GPU processes were not stopped.

## 5. Final verification and unchanged runtime

The reproducible audit is `scripts/verify_engagement_backbone_results.py`. It performs no training, network calls or new inference. It independently reconstructs confusion counts, accuracy, macro-F1, balanced accuracy and recalls from the frozen saved predictions, checks official labels and clip ordering, and validates checkpoint selection and the three-seed gates.

Verified on 14 October 2026:

- All seven checkpoint hashes match their result records.
- The two protocol-pinned training/data source hashes and three pretrained-file hashes match.
- All validation predictions align with the same 1,429 official IDs and labels; baseline test predictions align with all 1,784 test IDs and labels.
- Dataset fingerprints, participant disjointness, cached IDs/labels, frame counts and array shapes match the protocol.
- Selected epochs match the locked ranking, saved histories are consistent, and family means/gates recompute correctly.
- No candidate test prediction file exists; no eligible candidate or promotion is recorded.
- **21 focused regression tests passed in 3.44 seconds** after training. These include frame sampling, data completeness/leakage, minority-class nonregression, three-seed requirements, VideoMAE attention-bias conversion, progressive unfreezing, and paired participant-bootstrap safeguards.

Commands, from the repository root:

```powershell
.\.venv\Scripts\python.exe -m scripts.verify_engagement_backbone_results
.\.venv\Scripts\python.exe -m pytest tests/test_engagement_backbone_study.py tests/test_engagement_data_quality.py tests/test_model_quality.py -q
```

Machine-readable audit receipt: `output/engagement-backbone-audit/final-verification.json`. This validates saved evidence; it is not a fresh replay of every model's inference. The earlier full application preflight (331 tests) is recorded in the protocol document; it was not rerun as part of this final targeted check.

The active artifacts still match their pre-study SHA256 values:

```text
model.pt      8c4d3a91ee56b5908aa6355d736b80ceaeadbd8942d87b929c860ad5c561565f
model.ts      5b166a33f0596e51b14d10729bd3a483a6f46cd4c56941f9a55c48e9424b46df
metadata.json 14e73aad1df7985dc0cab5dfbe3584825ced33cbdac15c315af61a0dca3fb8af
```

No backup-and-replacement procedure or candidate export/inference parity test was necessary because no candidate was eligible. **No candidate has been declared runtime-compatible.** Keeping the current artifacts unchanged does not resolve existing live-capture limitations.

## 6. Remaining limitations and suggested next decisions

1. **Address weak minority-class evidence before assuming a larger network will help.** There are only 34 very-low and 213 low-engagement training clips, and every selected model missed the very-low validation class. A train/validation label and crop audit, plus additional consented independently annotated minority-class examples, is a more evidence-based next investigation than another unrestricted architecture sweep. Do not relabel examples simply because a model disagrees with them.
2. **Correct and test the live temporal window in a separate scoped change.** The application currently captures eight frames about 110 ms apart, approximately 0.77 seconds first-to-last. Dataset sampling spans roughly 8.8 seconds. A sixteen-frame candidate would also need changes to the eight-frame API limit, camera capture, preprocessing, and export/runtime parity. Neither the frame-count nor temporal-window change was made here.
3. **Use a genuinely new participant-disjoint evaluation before real-world claims.** The existing test was used historically and contains only four class-0 clips. These results cannot demonstrate reliable very-low-engagement recognition or calibrated performance in actual student use.
4. **Any new training should be a separately recorded, bounded experiment.** Preserve these checkpoints and this completed protocol. Define the hypothesis, validation gates, seeds and runtime requirements before training; do not silently loosen the gate, tune against this test result, or rerun the completed study.
5. **Keep predictions opt-in and assistive.** Camera appearance is not direct evidence of a student's understanding or motivation. Do not use these scores for grading, discipline, or definitive individual judgments. VideoMAE's pinned checkpoint also carries a non-commercial licence restriction documented in the protocol.

## 7. Evidence locations

- Protocol and final artifacts: `data/models/engagement/backbone-study-20261014/`.
- Per-run evidence: `<variant>-seed<seed>/history.json`, `result.json`, `best.pt`, `resume.pt`, and `validation-predictions.npz`.
- Current-model evaluation: `baseline-validation.json`, `baseline-validation-predictions.npz`, and `baseline-test-predictions.npz`.
- Final decisions: `selection.json`, `test-comparison.json`, `report.json`, and `status.json`.
- Logs: `data/logs/engagement-backbones-20261014-010007.stdout.log` and `.stderr.log`.
- Train-only visual audit: `output/engagement-backbone-audit/train-contact-sheet.jpg` and its JSON diagnostics.
- Final integrity receipt: `output/engagement-backbone-audit/final-verification.json`.

The bounded study and final review are complete. All original data, caches, checkpoints and logs were retained. The completed study should not be resumed or automatically rerun.
