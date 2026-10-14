# Facial behaviour sequence study — final results

Completed and independently audited on 14 October 2026. Six GPU experiments, a matched full-test comparison and the final local review are complete.

## Decision

**Keep the current engagement model.** Richer facial features produced a small numerical improvement, but the selected candidate failed the participant-level uncertainty gate. Adding CMOSE did not outperform the DAiSEE-only control. The configured 63.59% accuracy reference remains unmet.

The selected DAiSEE-only candidate classified **951/1,784 test clips correctly (53.31%)**, versus **944/1,784 (52.91%)** for its matched float32 baseline. The gain is seven clips, or **0.39 percentage points**. Its paired participant-bootstrap 95% improvement interval is **−0.15 to +0.93 percentage points**, which includes regression. This is insufficient evidence for replacement under the prospectively declared gate.

Active `model.pt`, `model.ts` and `metadata.json` retain their original hashes. No new model was integrated into the application or EXE, and no website/GitHub release was made. Rejected research artifacts are retained for inspection.

## 1. Data review completed and remaining human work

The automated technical audit decoded all **247 minority training clips** (34 very low, 213 low). All matched their container frame counts and yielded the requested sampled images. **32 clips** had multiple face detections at sampled times and are flagged for inspection; this does not prove their foreground tracking or labels are wrong.

Local review output:

- `output/engagement-minority-technical-20261014/index.html`: original-frame thumbnails, technical flags and original video links.
- `output/engagement-minority-technical-20261014/audit.json` and `technical-review.csv`: per-clip counts, source hashes and detection diagnostics.
- `output/engagement-minority-review/training-minority-review.csv`: existing 247-row human-review sheet, preserved unchanged.

**Human label review remains pending: zero rows have reviewer ratings.** No human judgments, label agreements or revised ground truth were invented. You and your partner should independently review ambiguous clips before any annotation changes. The experiments used the existing published labels.

Some full-inventory training reads emitted MPEG decoding warnings while still returning requested frames. Successful reads and matching counts do not prove every image is free of compression corruption. Original videos were preserved, no target examples were silently dropped, and these warnings remain a data-quality limitation.

## 2. Public CMOSE facial features

Source: [CMOSE official dataset](https://huggingface.co/datasets/cwuau/CMOSE), [authors' project](https://jasonwuchi.github.io/CMOSE/), [CVPR Workshops 2024 paper](https://arxiv.org/abs/2312.09066).

- Public, ungated download; no access request or credentials.
- Pinned revision `5e951240767f68fd454673b4f7606354fb28f63f`.
- `secondFeature.zip`: **3,947,566,077 bytes**, SHA-256 `78c29e2b010bf6c780f14e8a22ba8bee825c9859744c58ca063b706bce5c0a0a`.
- Archive contains 12,199 CSVs, including every one of the 12,197 labelled JSON IDs. Extra CSVs were not used.
- Original official training inventory: **8,783** identities. Original validation/test CSVs did not enter learning or normalization.
- Retained training sequences: **7,984**, class counts **231 / 1,459 / 5,550 / 744**.
- Fixed objective exclusions, recorded before fitting: **650 short windows**, **63 insufficient/nonmonotonic timestamp sequences**, and **86 members of exact duplicated reduced-sequence groups**, with all duplicate members excluded.
- Every exclusion is recorded in `data/cache/engagement/facial-openface64-20261014/cmose-exclusions.json`. No outcome-, agreement- or confidence-rate-based row filtering.
- Prepared NPZ SHA-256: `187a59fa1830b0fcdd8f0883dafb5870c2a3ccec989c3fbe87f062e1d3f9ba33`.

Only compressed source members were read; approximately 16.95 GB of CSVs were not unpacked onto disk. The original archive is preserved. An optimized selected-column reader was verified to produce **byte-identical common features** for original training probes from all four classes before source preparation.

CMOSE publishes extracted facial measurements. Its exact extractor model/version is unpinned, and its session-person identifiers do not establish global participant identities. Shared column meanings do not prove identical estimators or identical annotation thresholds across datasets. No CMOSE held-out accuracy or cross-dataset identity guarantee is claimed.

License: CMOSE **CC BY-SA 4.0**, with source attribution retained. The [official OpenFace 2.2.0 dependency](https://github.com/TadasBaltrusaitis/OpenFace/releases/tag/OpenFace_2.2.0) permits local academic/noncommercial internal research; its bundled notices are retained. It was not redistributed through an EXE or website. A future public integration needs an appropriate dependency/distribution plan.

## 3. Compatible feature preparation

DAiSEE uses the official complete inventories: train **5,358** clips/69 participants, validation **1,429**/19, test **1,784**/21. The test facial cache was prepared only after the selected checkpoint was frozen. The audit verified participant separation, clip ordering and original labels.

Each clip provides **64 distinct samples across approximately 8.8 seconds**. DAiSEE extraction uses the bundled OpenFace CLNF detector on aspect-preserving MJPEG samples with maximum width 480 pixels. Source timestamps are preserved. CMOSE measurements are selected at nearest distinct timestamps in the same-length centered window. This is denser than the older geometric feature experiment; it does not establish calibrated blink frequency or attention.

The shared 52 channels comprise 25 physical measurements, their 25 time derivatives, tracking confidence and a valid-tracking mask. Measurements include gaze estimates, head rotation, 17 facial-action intensities, eye aspect ratios and mouth opening. Invalid tracking is masked and derivatives do not bridge missing intervals. Normalization comes from **valid DAiSEE training observations only**.

| Dataset/split | Retained clips | Mean valid-tracking fraction | Clips below 50% tracking |
|---|---:|---:|---:|
| DAiSEE train | 5,358 | 99.15% | 35 |
| DAiSEE validation | 1,429 | 99.30% | 4 |
| DAiSEE test | 1,784 | 99.10% | 8 |
| CMOSE training subset | 7,984 | 96.97% | Not separately summarized |

All target clips remain represented, including poor-tracking windows. After reduced measurements, checksums and logs were saved, only the newly generated temporary MJPEG/CSV copies were removed. Originals, reduced caches and review files remain available.

## 4. Fixed GPU experiment

See the [prospective protocol](ENGAGEMENT_FACIAL_SEQUENCE_PROTOCOL_2026-10-14.md), which remains hash-locked.

Two conditions, each with seeds **42, 89, 20261014**: DAiSEE-only and DAiSEE + CMOSE facial transfer. Both use the same temporal encoder and ordinal evidence head. Six new models were trained; the existing R3D pixel encoder stayed frozen.

1. Supervised contrastive representation learning: **15 epochs** per seed, class-balanced sampling, two training-only augmentation views. This trains a small temporal convolutional encoder over the 64-frame measurements.
2. Freeze that encoder and train an ordered engagement-evidence head alongside frozen R3D features/logits. Initialize the evidence to reproduce baseline predictions, and weight its correction by tracking coverage.

All six runs completed 15 representation epochs and **nine evidence epochs**, selecting evidence epoch one under the fixed ranking/early-stopping rule. Total: 90 representation epochs and 54 evidence epochs. Their recorded run durations sum to approximately **59.37 seconds**, excluding earlier CPU preprocessing. The main study recorded **962.91 seconds (16.05 minutes)**, including selected-test feature preparation/evaluation; this is not total download/preprocessing wall time.

Hardware: **NVIDIA RTX 5070 Ti**, PyTorch 2.11.0+cu128, CUDA float32, TF32 disabled. OpenFace preprocessing ran on the CPU; learned model training ran on the GPU. No extra seeds, coefficients or test-based tuning were attempted after outcomes.

Method motivation: [Safa et al., supervised contrastive ordinal engagement measurement, 2025](https://arxiv.org/abs/2505.20676). This is a distinct controlled implementation, not a reproduction or guarantee of that paper's reported score.

## 5. Validation — complete matched 1,429 clips

Family means average three independently seeded models; they are not ensembles. Accuracy, balanced accuracy and recall are percentages; macro-F1 is on a 0–1 scale.

| Condition | Accuracy | Macro-F1 | Balanced accuracy | Very-low recall | Low recall | Passing seeds |
|---|---:|---:|---:|---:|---:|---:|
| Current model, matched float32 | 55.42% | 0.2985 | 29.97% | 0.00% | 9.09% | Baseline |
| DAiSEE-only facial evidence, mean | **55.61%** | 0.2994 | 30.05% | 0.00% | 9.79% | 3/3 |
| CMOSE facial transfer, mean | 55.56% | **0.2994** | 30.05% | 0.00% | 9.79% | 3/3 |

Both conditions passed the baseline-relative validation gate, but CMOSE did **not** beat the DAiSEE-only control's accuracy. Its extra source-specific gate failed. CMOSE therefore supplied no demonstrated additional improvement in this configuration and did not proceed to candidate test evaluation.

| Condition | Seed | Selected epoch | Accuracy | Macro-F1 |
|---|---:|---:|---:|---:|
| DAiSEE-only | 42 | 1 | 55.63% | 0.2998 |
| DAiSEE-only | 89 | 1 | 55.63% | 0.2995 |
| DAiSEE-only | 20261014 | 1 | 55.56% | 0.2989 |
| CMOSE transfer | 42 | 1 | 55.49% | 0.2996 |
| CMOSE transfer | 89 | 1 | 55.56% | 0.2989 |
| CMOSE transfer | 20261014 | 1 | 55.63% | 0.2998 |

The selected checkpoint was **DAiSEE-only, seed 42**, frozen before test access. Every selected validation model still missed all 23 very-low examples. Always predicting the validation majority scores 56.89%; the small gains do not establish adequate overall engagement discrimination.

## 6. Test — single selected candidate, 1,784 matched clips

| Measure | Matched current model | Selected candidate |
|---|---:|---:|
| Correct clips | 944 | 951 |
| Accuracy | 52.91% | 53.31% |
| Macro-F1 | 0.3031 | 0.3035 |
| Balanced accuracy | 30.27% | 30.45% |
| Very-low recall | 0/4 = 0.00% | 0/4 = 0.00% |
| Low recall | 10/84 = 11.90% | 10/84 = 11.90% |
| High recall | 587/882 = 66.55% | 603/882 = 68.37% |
| Very-high recall | 347/814 = 42.63% | 338/814 = 41.52% |

The candidate gains 16 correct high-class examples while losing nine correct very-high examples, for a net seven. Its NLL also worsens from 0.8899 to 0.8931. It passes the simple test metric/nonregression gate and exceeds the 49.44% majority baseline, but **fails the required paired participant-bootstrap gate**: 2,000 resamples across 21 participants, seed 20261014, accuracy-gain interval **−0.1485 to +0.9313 percentage points**.

Thus `eligible_for_runtime_verification=false`, `meets_configured_reference=false`, `promoted=false`. Export, camera/API changes and application replacement were not pursued.

The earlier current-model test report gave 53.08% using different numerical precision. This study recomputed the baseline in the same float32 execution as the new candidate; near-tied predictions can change with precision. Do not substitute 53.08% into this matched comparison or interpret the different baseline number as changed weights.

The historical test has been examined previously and includes only four very-low examples. These findings are not fresh prospective classroom validation and do not justify grading/disciplinary judgments from camera appearance.

## 7. Independent verification and preserved artifacts

The completed pipeline ran `scripts/verify_engagement_facial_results.py`. It checked original source checksums, preparation/source code hashes, target participant separation, train-only source membership, exact clip IDs/labels, all per-clip receipts, training-only normalization, checkpoint selection, family gates and the selected test/bootstrap result.

Fresh GPU inference reproduced all six selected validation checkpoints within **1.44e-6 maximum absolute logit difference**, with identical classification metrics. The selected full-test prediction was also reproduced. This is an inference/data audit, not an independent accuracy dataset.

Full Python regression suite: **361 passed, seven deprecation warnings**, 127.90 seconds. Five new focused tests include tracking-gap handling, timestamp/schema validation, baseline initialization, finite contrastive gradients and two-stage CUDA checkpoint/reuse behavior.

Final active SHA-256 values remain:

```text
model.pt      8c4d3a91ee56b5908aa6355d736b80ceaeadbd8942d87b929c860ad5c561565f
model.ts      5b166a33f0596e51b14d10729bd3a483a6f46cd4c56941f9a55c48e9424b46df
metadata.json 14e73aad1df7985dc0cab5dfbe3584825ced33cbdac15c315af61a0dca3fb8af
```

No study training/preparation process remained at final review. No heartbeat was created for this run. Completion guards prevent accidental rerunning; do not launch another seed or tune against these test outcomes.

## 8. Continuation files and practical next step

- Results/selection/checkpoints/audit: `data/models/engagement/facial-sequence-study-20261014/`.
- Reduced features and extraction receipts: `data/cache/engagement/facial-openface64-20261014/`.
- Public source archive/provenance: `data/datasets/raw/engagement/cmose-openface-20261014/`.
- Research model: `ai_services/engagement_facial_temporal.py`.
- Shared schema: `scripts/engagement_facial_features.py`.
- Preparation: `scripts/prepare_engagement_facial_sequences.py`, `scripts/prepare_cmose_facial_fast.py`.
- Trainer/auditor: `scripts/train_engagement_facial_study.py`, `scripts/verify_engagement_facial_results.py`.
- Coordinator/launcher: `scripts/run_engagement_facial_pipeline.py`, `scripts/start-facial-engagement-study.ps1`.
- Pipeline log: `data/logs/engagement-facial-20261014-113938.stdout.log` and `.stderr.log`. Per-clip native extractor logs are retained in the reduced cache. Not every child training progress print is present in the parent log; selected histories/resume files/results supply the saved training evidence.

The next useful action is **independent human annotation review and additional genuinely labelled minority-class video**, rather than another unrestricted architecture sweep. The original training set still has only 34 very-low examples, and the new approach still recognizes none of that class in validation or test. Source-feature transfer alone has not resolved that shortage or annotation ambiguity. Keep the existing model experimental while that evidence is improved.

To verify saved results without training or changing the active model:

```powershell
.\.venv\Scripts\python.exe -m scripts.verify_engagement_facial_results
```

Any future study should have a fresh prospective protocol and separate outputs. Preserve this completed selection and historical test; do not quietly relax its gate.
