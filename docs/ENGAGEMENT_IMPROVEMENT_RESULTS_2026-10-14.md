# Engagement improvement pass — measured results and local app fix

Completed and audited on 14 October 2026 (Africa/Cairo).

## Decision

**Keep the current engagement weights. The 63.59% target has not been reached.** Six new GPU training runs and twelve fixed ensemble evaluations did not establish an eligible replacement. No model was promoted and no rejected candidate was evaluated on the test set.

There is a useful implementation improvement: the camera now samples eight images across **8.8 seconds**, matching the current model's training-time temporal span, instead of squeezing them into approximately 0.77 seconds. This fixes an input mismatch; it is **not a measured increase in classroom or benchmark accuracy**.

A separate local review build is available at [dist-engagement-review/IALP.exe](../dist-engagement-review/IALP.exe). Existing release files, the website and GitHub were not updated. The build uses the existing local project/model setup; it is not a new standalone model distribution.

## 1. Experiments performed

The earlier [corrected R3D/VideoMAE study](ENGAGEMENT_BACKBONE_RESULTS_2026-10-14.md) remains intact. This follow-up tested a different loss, not another run of the same experiment.

### New training: class-prior logit adjustment

The objective is `CE(logits + tau * log(training_class_prior), labels)`, motivated by [Menon et al., Long-tail learning via logit adjustment, ICLR 2021](https://arxiv.org/abs/2007.07314). That paper motivates the method; it does not establish an expected DAiSEE accuracy for this implementation.

- Tau 0.5 and 1.0, each with seeds 42, 89 and 20261014: six runs, no additional search.
- Current R3D initialization; original eight-frame YuNet face preprocessing; the existing network repeats the eight frames internally to sixteen.
- Natural sampling, with no extra class weighting, oversampling, focal loss or label smoothing stacked onto the new loss.
- Head/late-block/full-backbone unfreezing; frozen BatchNorm; AdamW, cosine schedule and bounded early stopping.
- Maximum 12 epochs, patience four; **53 epochs actually completed** across all runs.
- NVIDIA RTX 5070 Ti, CUDA, BF16, batch 16. No CPU training or paid compute.
- Recorded study duration: **1,788.03 seconds (29.8 minutes)**, including preparation of the missing eight-frame training cache and evaluation.
- Locked protocol/source/model hashes, complete checkpoint histories, resumable states and a duplicate-process lock.

See the [fixed training protocol](ENGAGEMENT_BALANCED_STUDY_2026-10-14.md). All original labels and videos were preserved.

### Separate fixed ensembles

After the six runs, the current model's probabilities were combined with each new model at candidate weights 0.25 and 0.50. These were declared before inspecting combined predictions. This produced four mixture families, each evaluated across the three seeds: twelve validation evaluations, **not twelve additional trained models**.

No mixture coefficients were fitted, no extra ratios were tried, and no test-based selection was used. An ensemble would approximately double inference work. See the [ensemble protocol](ENGAGEMENT_BLEND_PROTOCOL_2026-10-14.md).

## 2. Data and evaluation safeguards

Four DAiSEE engagement labels: 0 = very low, 1 = low, 2 = high, 3 = very high. All AVI and MP4 clips in the official labelled inventory were included.

| Split | Clips | Participants | Class 0 | Class 1 | Class 2 | Class 3 |
|---|---:|---:|---:|---:|---:|---:|
| Train | 5,358 | 69 | 34 | 213 | 2,617 | 2,494 |
| Validation | 1,429 | 19 | 23 | 143 | 813 | 450 |
| Historical test | 1,784 | 21 | 4 | 84 | 882 | 814 |

The audits verified disjoint participants across splits, clip identities, exact prediction ordering, labels, cache fingerprints, selected checkpoint hashes, histories and family means. No examples were removed to improve the reported scores.

Replacement requirements were unchanged: strictly higher accuracy and macro-F1, no loss of balanced accuracy or class-0/class-1 recall, a passing three-seed mean and at least two passing seeds. Only a validation-eligible selection could proceed to the matched historical test, where it would also need to beat majority-class accuracy and have a strictly positive lower bound for its paired participant-bootstrap accuracy improvement. Runtime/export checks and backups would then be required before installation.

**No family passed validation, so the candidate test/bootstrap gate was not reached—not passed.**

## 3. Validation results

All rows use the same 1,429 validation clips. Accuracy, balanced accuracy and recalls are percentages. Macro-F1 is on a 0–1 scale. Family rows are arithmetic means of three seed-specific results, not a three-model ensemble.

| Model / family | Accuracy | Macro-F1 | Balanced accuracy | Class-0 recall | Class-1 recall | Passing seeds |
|---|---:|---:|---:|---:|---:|---|
| Current model | 55.49% | 0.2970 | 29.88% | 0.00% | 8.39% | Baseline |
| New logit adjustment, tau 0.5 | 52.88% | 0.2954 | 29.86% | 0.00% | 13.29% | 0/3 |
| New logit adjustment, tau 1.0 | 49.27% | 0.2866 | 28.83% | 1.45% | 15.38% | 0/3 |
| 75% current + 25% tau-0.5 candidate | 55.17% | 0.3002 | 30.14% | 0.00% | 9.79% | 0/3 |
| 50% current + 50% tau-0.5 candidate | 54.40% | 0.3016 | 30.34% | 0.00% | 12.12% | 0/3 |
| 75% current + 25% tau-1.0 candidate | 54.02% | 0.2962 | 29.76% | 0.00% | 10.96% | 0/3 |
| 50% current + 50% tau-1.0 candidate | 52.23% | 0.2934 | 29.47% | 0.00% | 13.29% | 0/3 |

The best ensemble family by mean accuracy was 0.33 percentage points below the current model. Some minority-class and macro-F1 metrics improved, but the improvement was not an acceptable all-round replacement under the declared gate. Even the most accurate single mixture only tied the current model's accuracy.

Always predicting the most frequent validation class scores **56.89%**. Retaining the current model is a nonregression decision, not a declaration that it is sufficiently accurate or ready for consequential classroom use.

### Every new trained checkpoint

The selected epoch follows the locked rule: first prefer a passing gate, then rank by `0.6 * accuracy + 0.4 * macro-F1`. It is not necessarily the last epoch or the highest-accuracy epoch.

| Tau | Seed | Epochs completed | Selected epoch | Accuracy | Macro-F1 | Balanced accuracy | Class-0 recall | Class-1 recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.5 | 42 | 8 | 4 | 53.25% | 0.2952 | 29.56% | 0.00% | 10.49% |
| 0.5 | 89 | 7 | 3 | 51.64% | 0.3092 | 31.05% | 0.00% | 14.69% |
| 0.5 | 20261014 | 6 | 2 | 53.74% | 0.2819 | 28.97% | 0.00% | 14.69% |
| 1.0 | 42 | 8 | 4 | 47.80% | 0.2958 | 29.86% | 4.35% | 19.58% |
| 1.0 | 89 | 12 | 8 | 48.43% | 0.2869 | 28.65% | 0.00% | 14.69% |
| 1.0 | 20261014 | 12 | 11 | 51.57% | 0.2769 | 27.99% | 0.00% | 11.89% |

All six selected checkpoints failed the replacement gate. Their histories and predictions are retained for inspection, not installed.

## 4. Test results — no new candidate test claims

The current model's previously measured **complete historical test** result remains:

| Measure | Current model |
|---|---:|
| Accuracy | 53.08% (947/1,784) |
| Macro-F1 | 0.3038 |
| Balanced accuracy | 30.36% |
| Class-0 recall | 0/4 = 0.00% |
| Class-1 recall | 10/84 = 11.90% |
| Majority-class accuracy | 49.44% |

This pass checked the saved baseline predictions against the complete test identities and labels; it did not retrain or rerun the baseline to choose a favourable score. Both new studies have `selected: null`, no candidate test prediction files, `eligible_for_runtime_verification: false` and `promoted: false`.

Do not compare candidate validation scores with the baseline test score as if they used the same data. The configured **63.59%** target remains unmet. The previously documented published reference of 63.9% is a separate number, not a verified deployment promise.

## 5. Camera/input correction implemented

Changed source files: `app/static/engagement-capture.js`, `app/static/app.js`, `app/static/index.html`, `ai_services/contracts.py` and the privacy-safe audit flag in `app/routers/tools.py`.

- Capture eight samples evenly over 8.8 seconds, with visible progress and truthful approximately-nine-second wording.
- Preserve aspect ratio at a maximum 640-pixel long edge; JPEG quality 0.85.
- Detect stalled video frames, disconnected cameras and delayed/background capture timing instead of submitting duplicate or burst frames.
- Stop capture on cancellation, dialog close, logout, page hide, capture deselection or consent withdrawal. Release tracks and clear video/canvas buffers, including when permission arrives after cancellation.
- Bound camera permission/readiness waits; do not silently replace a failed camera request with a behavioural-only submission.
- Send timestamps with the new eight-frame sequence. The API validates count, finite timestamps, total span and spacing when timestamps are present.
- Keep camera use optional/explicit. No camera was activated during development tests, and the audit record stores only whether a snapshot was provided—not image pixels or timestamps.

**Compatibility limit:** older untimed clients remain accepted. They are not automatically fixed by the new timestamp checks. The current model still uses its existing eight-frame input/repeat-to-sixteen implementation; the rejected sixteen-distinct-frame candidates were not integrated.

The longer capture is intentional temporal alignment, not slower neural-network inference. Actual accuracy with the updated camera flow still needs independent, consented live evaluation.

## 6. Verification and local EXE

- Final full Python suite: **348 passed**, seven dependency deprecation warnings, 76.52 seconds (`python -m pytest tests -q`).
- Final JavaScript suite: **14 passed** test entries, including eight capture tests. `node --check app/static/app.js` also passed.
- Independent training-result audit passed: confusion counts, metrics, IDs/labels, cache/protocol/checkpoint hashes, selected epochs and all three-seed gates.
- Independent ensemble audit passed: arithmetic probability pooling, confusion counts, input hashes, identities and decisions.
- Current PyTorch versus TorchScript parity passed on four fixed eight-frame validation inputs, CPU float32: maximum absolute logit difference **0.0**, identical predicted classes. This is a small compatibility check, not a webcam accuracy study or latency benchmark. Training itself used CUDA.
- Separate PyInstaller build completed. Packaged-app smoke test passed using an isolated disposable database; startup was 4.32 seconds. The smoke check verified the new capture asset and timing/frozen-frame guards were bundled. No paid API calls or real camera were used.

Local EXE: `dist-engagement-review/IALP.exe`, 78,452,165 bytes.

SHA-256: `afd85357506059ed0e2ab9d056228351410f84af0baea725fc994aaec69d82ba`.

The existing active artifacts remain byte-for-byte unchanged:

| File | SHA-256 |
|---|---|
| `data/models/engagement/model.pt` | `8c4d3a91ee56b5908aa6355d736b80ceaeadbd8942d87b929c860ad5c561565f` |
| `data/models/engagement/model.ts` | `5b166a33f0596e51b14d10729bd3a483a6f46cd4c56941f9a55c48e9424b46df` |
| `data/models/engagement/metadata.json` | `14e73aad1df7985dc0cab5dfbe3584825ced33cbdac15c315af61a0dca3fb8af` |

No website deployment, GitHub push, paid resource, external video upload, model replacement or automated relabelling occurred.

## 7. Data work and the next useful step

A local-only review pack covers all **247 training clips** in classes 0 and 1: [review page](../output/engagement-minority-review/index.html) and [editable CSV](../output/engagement-minority-review/training-minority-review.csv). Class 0 has 34 clips from 16 participants; class 1 has 213 clips from 55 participants. Three sample face crops per clip help check preprocessing, but are not a substitute for watching the original video.

**Zero human ratings have been entered. No labels were changed.** The pack displays original labels and is therefore an unblinded quality-review aid, not a new independently annotated ground-truth set. Proper new annotation should use an agreed rubric, independent reviewers, uncertainty/disagreement handling and no access to model predictions. Do not relabel merely to agree with a model.

The next higher-value path is better labelled, participant-diverse data and independent evaluation—not an unbounded sweep of larger models on the same small minority classes. [EngageNet's official repository](https://github.com/engagenet/engagenet_baselines) and [paper](https://arxiv.org/abs/2302.00431) describe a larger engagement dataset with participant-independent splits. Access requires contacting its authors, and its class balance, label compatibility and usage terms must be verified before use. Larger does not automatically mean better or compatible.

An [unsent access-request draft](ENGAGENET_ACCESS_REQUEST_DRAFT.md) is prepared. No author has been contacted. Do not assume the repository's code license licenses the dataset videos or distribution of trained weights.

## 8. Limitations and evidence locations

- Only four very-low-engagement test clips make rare-class test estimates extremely unstable.
- Validation has been used repeatedly for development. The test is historical, not fresh prospective evidence. More tuning on these same splits increases overfitting risk.
- The training stderr retained two MPEG4 decoder-warning lines (`I cbpy damaged` / `Error at MB`). The cache completed with the full inventory; completeness does not prove every decoded frame is visually perfect. No files were silently repaired or removed.
- A sample train contact sheet was inspected; this was not an exhaustive corruption or annotation audit.
- Visual engagement estimates are experimental assistive signals, not reliable measurements of a person's mental state and not appropriate for grading or disciplinary decisions.

Evidence retained locally:

- `data/models/engagement/balanced-study-20261014/`: locked protocol, status, all six checkpoints/histories/predictions, selection and final report.
- `data/models/engagement/blend-study-20261014/`: locked mixture protocol/input hashes, all twelve validation outputs, selection and report.
- `data/logs/engagement-balanced-20261014-095130.stdout.log` and `.stderr.log`.
- `output/engagement-minority-review/final-verification.json`, `blend-verification.json`, `runtime-parity.json` and `audit.json`.
- `scripts/verify_engagement_balanced_results.py` and `scripts/verify_engagement_blends.py`: read-only reproducible result audits. They write verification receipts, not new model predictions or weights.

Both studies are complete and refuse a silent rerun. Any future training requires a separately declared experiment; do not alter the completed protocols or use test outcomes to retune them.
