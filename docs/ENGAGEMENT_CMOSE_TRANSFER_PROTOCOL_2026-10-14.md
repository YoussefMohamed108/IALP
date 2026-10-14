# CMOSE public-feature transfer — fixed prospective protocol

Declared 14 October 2026 before training or viewing candidate validation scores. This is a new local study, not a rerun of a completed experiment. Current model files remain unchanged unless the full evaluation and runtime gate passes.

## Dataset selection and access

Selected: [CMOSE official dataset](https://huggingface.co/datasets/cwuau/CMOSE), linked from the [authors' project](https://jasonwuchi.github.io/CMOSE/), [CVPR Workshops 2024 paper](https://arxiv.org/abs/2312.09066). The unauthenticated API reports `gated: false`, `private: false`, license **CC BY-SA 4.0**. The public source file was successfully probed without credentials. Pin revision `5e951240767f68fd454673b4f7606354fb28f63f`.

Download only `final_data_1.json` (257,198,845 bytes) and its README, not the 13.6 GB entire repository. The JSON contains four-level engagement labels, split assignments and 1024-dimensional I3D visual embeddings. Verify SHA-256 `65ef301538bb2d5f8419d45ea6ccbbf971eab4ac0b501b38b7aae216e3c60ef0`. Retain attribution and source license; no data or derived artifacts are published in this task. Distribution of any derived dataset or weights would need a separate license review and appropriate notices.

Important: the release contains **features, not downloadable raw videos**. Do not pretend these can fine-tune the R3D pixel encoder directly or that I3D and R3D feature dimensions mean the same thing. The exact author-side feature stream/preprocessing is not fully pinned. This study explicitly treats CMOSE as a separate feature domain with a separate learned input adapter.

Only rows whose original split is `train` enter training or normalization. Original `unlabel` (validation) and `test` rows are inventory-audited but not used for learning, calibration, model selection or performance claims. The original split is random and is not assumed participant-disjoint. Session-person IDs do not prove global identity. Unknown labels, malformed IDs, nonfinite features and duplicate training vectors fail closed.

Other leads checked: EngageNet and MHHRI require author access; DIPSER's paper specifies access applications; the Boston University Student Engagement dataset's linked page currently returns 404. CMOSE is the verified no-request route for this experiment.

### Data-audit amendment, before any training

The checksum-verified release contains 12,197 rows (four more than the paper's 12,193), of which 295 have **empty** embeddings; all other vectors have 1,024 finite values. Empty rows include 212 training entries, including two very-low-engagement examples. Their visual features cannot be reconstructed because raw videos are not released. Exclude only these objectively missing vectors, with an explicit `--exclude-empty` preparation flag and a complete ID/split/label/reason manifest. Preserve the original JSON, make no zero-imputations, do not change labels, and do not filter examples by agreement or model predictions. All non-empty malformed vectors and duplicate training vectors still fail closed. Actual released counts—not the paper's headline counts—will be reported.

A second pretraining audit found 21 exact-duplicate groups with multiple training rows, including several conflicting labels. Explicitly enable `--exclude-duplicate-groups` to exclude **all members** of every exact-duplicate embedding group across the source inventory. Do not choose a preferred label/row or impute data; retain the complete duplicate/exclusion manifest and unmodified original release. This conservative, outcome-independent cleaning rule is fixed before any model training. No further source-quality exclusions will be introduced based on validation/test scores.

Final source preparation: 295 empty records plus 60 records in 30 duplicate groups (compared at float32, the training representation) are excluded. The training-only artifact contains **8,522 rows**, class counts **246 / 1,560 / 5,911 / 805**. Its SHA-256 is `94684e41d8206f2e75ec59175ca3c71c7f0f235e8c4c8eae61de8f986807615f`. The unchanged original remains available, and no human labels were modified.

## Hypothesis and architecture

Auxiliary four-level CMOSE supervision may improve the decision head for scarce DAiSEE classes. Keep the accepted R3D encoder frozen; preserve its exact eight-frame YuNet preprocessing and approximately 8.8-second input span. Extract 512-dimensional DAiSEE features on CUDA in float32.

Separate adapters map native 512-dimensional R3D features and 1024-dimensional CMOSE features into a shared 512-dimensional class space. The target branch has a small 512→128→512 residual MLP with its last layer initialized to zero. The classifier is initialized to reproduce the current model's logits exactly after target standardization. The source branch is a 1024→512→512 MLP. Only the four ordered class meanings are shared; raw features are never treated as interchangeable.

Feature means/stds and class centroids come exclusively from the appropriate training split. Source pretraining aligns its adapter to frozen DAiSEE training class centroids and the initial classifier. No speech, audio, protected demographic labels, private user data or image uploads are used.

## Fixed scope

- Seeds: 42, 89, 20261014.
- Two conditions: DAiSEE-only control and CMOSE-assisted transfer; six head-training runs maximum.
- Source-only warmup: 10 epochs for the transfer condition, source adapter only, AdamW 0.0003.
- Joint/target training: at most 30 epochs, patience six, batch 128, AdamW 0.0001 for shared/target head and 0.0003 for source adapter, weight decay 0.01, gradient clipping 1, float32 CUDA.
- Natural sampling. Cross-entropy class weights are inverse-frequency to power 0.25, normalized to mean one, computed separately from each domain's training counts; no oversampling or label smoothing.
- Target loss: target CE + 0.2 × KL to frozen baseline probabilities at temperature 2 (including temperature-squared scaling).
- Transfer adds 0.5 × source CE + 0.1 × mean-squared source-class-centroid alignment to fixed target-training centroids. Warmup uses source CE + 0.1 × alignment.
- Fixed dropout 0.2; no coefficient sweeps or extra architectures after results.
- Checkpoint selection: same nonregression gate, then `0.6 × accuracy + 0.4 × macro-F1`. Selected epochs and optimizer/RNG state saved. Duplicate-job lock and immutable source/data/model hashes.
- No CPU training fallback, no paid services, external upload, website deployment or GitHub push.

## Acceptance and test discipline

Recompute a matched float32 baseline on the same complete 1,429 DAiSEE validation clips. Check feature-head versus full-model baseline logits, since previous study used BF16 evaluation and tiny precision changes must not be mistaken for training gains.

Only the CMOSE condition is a deployment candidate. It must have a strictly better three-seed mean accuracy and macro-F1 than the current model, nondecreasing balanced accuracy and class-0/class-1 recall, and at least two individually passing seeds. Its mean accuracy must also exceed the DAiSEE-only control mean, with no worse macro-F1, to establish evidence that adding CMOSE helped this configuration.

Select the passing seed by the locked validation ranking, then freeze selection before candidate test access. Evaluate only that one candidate and the matched float32 baseline on the full 1,784-clip historical DAiSEE test. Require the same metric gate, accuracy above the majority baseline, and a strictly positive lower paired-participant-bootstrap 95% accuracy-delta bound (2,000 resamples, seed 20261014). If any check fails, keep the current model. No runner-up testing or relaxing criteria.

The target stays 63.59%, reported separately from whether a candidate is a safe improvement. Validation has been repeatedly reused and the test is historical; neither proves prospective classroom accuracy. Four very-low-engagement test clips are a serious limitation.

## Runtime gate

No automatic replacement. If eligible, back up `model.pt`, `model.ts`, `metadata.json`; integrate only the target adapter/classifier into a compatible eight-frame model, not the source training branch. Verify PyTorch/TorchScript and CPU/GPU predictions, feature/pixel preprocessing parity, application compatibility and relevant regressions before promotion. Record hashes and keep rollback copies. Otherwise leave active artifacts untouched.

## Evidence

- Download/audit: `scripts/prepare_cmose_transfer.py`, `data/datasets/raw/engagement/cmose-visual-20261014/`.
- Model: `ai_services/engagement_transfer.py` (research-only until promotion).
- Study: `scripts/train_engagement_cmose_transfer.py`, `data/models/engagement/cmose-transfer-study-20261014/`.
- Existing studies and original DAiSEE data remain intact.
