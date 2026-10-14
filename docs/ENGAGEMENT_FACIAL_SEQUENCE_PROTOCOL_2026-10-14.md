# Facial behaviour sequence study — prospective protocol

Declared 14 October 2026 before any candidate training/validation. User approved the minority-data audit, compatible CMOSE feature investigation and controlled GPU experiment. Existing studies, original data and the active model are preserved.

## Hypothesis and fixed scope

Richer facial measurements over an approximately 8.8-second window may supply useful evidence beyond the accepted R3D classifier. Supervised contrastive pretraining with CMOSE's measurements may improve that evidence, particularly for scarce engagement levels. Compare two conditions, each with seeds 42, 89 and 20261014: **DAiSEE-only** and **DAiSEE + CMOSE**. Maximum six new models, with no additional loss/architecture sweeps after results.

## Sources and quality decisions

CMOSE official public `secondFeature.zip`, pinned revision `5e951240767f68fd454673b4f7606354fb28f63f`, 3,947,566,077 bytes, SHA-256 `78c29e2b010bf6c780f14e8a22ba8bee825c9859744c58ca063b706bce5c0a0a`. [Dataset](https://huggingface.co/datasets/cwuau/CMOSE), [project](https://jasonwuchi.github.io/CMOSE/), [paper](https://arxiv.org/abs/2312.09066). CC BY-SA 4.0 attribution retained. Read compressed members directly; do not unpack 16.95 GB of CSVs. No audio, remote uploads or credentials used.

A public range probe found 12,199 CSVs and a CSV for every one of the 12,197 labelled JSON IDs. Only original **train** CSVs enter preparation, learning and normalization. Extra/unlabel/test CSVs do not enter the model. The authors' exact OpenFace version/model is not specified: column semantics are compatible, but exact estimator equivalence is not established. Do not claim otherwise or claim CMOSE held-out accuracy. Session-person IDs are not global identities; the source random split is not participant-disjoint.

The previous 8,522-row I3D subset was for a different experiment. Empty or duplicated I3D embeddings do not automatically invalidate a distinct facial time series. This experiment therefore starts from the original official CMOSE training identities. Before fitting, record exclusions only for malformed/nonmonotonic/too-short time series, non-distinct 64-frame windows, or exact duplicated reduced sequences (all members excluded). Missing required schema/CSV IDs fails the preparation rather than guessing a mapping. No confidence-rate, agreement-score or model-prediction based row exclusion. Preserve manifests and original archive. Failed tracking is explicitly masked, not relabelled or reconstructed.

DAiSEE: complete official train 5,358, validation 1,429, historical test 1,784; retain participants, IDs and labels. Existing inventory routine verifies participant/clip disjointness. All target rows remain in the feature cache, including tracking failures. An unprocessable video stops extraction for diagnosis; no silent dropping or new relabeling.

The completed train-only technical audit of all **247 minority clips** found matching full decode/container counts, and 32 clips with multiple face detections at sampled times. These are review flags, not grounds for automatic exclusion. Original label review remains pending two independent human reviewers; no ratings are invented. Preserve `output/engagement-minority-review/training-minority-review.csv` and new technical audit/review output.

## Local extractor and feature schema

Official [OpenFace 2.2.0 Windows x64 release](https://github.com/TadasBaltrusaitis/OpenFace/releases/tag/OpenFace_2.2.0), release commit `658a6a1`, archive SHA-256 `4201e96f3bc561a0e3a7fa50d2e12ce782b8a685746d63062572cd5296478dec`. Native extraction uses **bundled CLNF** (`model/main_clnf_general.txt`) with pose, gaze, AU and 2D-landmark outputs. CEN experts are not shipped with the release and are not required for this fixed CLNF experiment. Preserve all bundled license notices. OpenFace permits local academic/noncommercial internal research; it is not an unrestricted redistributable dependency. No EXE/public distribution of it is authorized by this protocol.

For DAiSEE, make a temporary MJPEG input containing **64 distinct frames** centered over 8.8 seconds, retaining original source timestamps. Keep native aspect ratio, maximum width 480 pixels, no face-selecting label-based crop. Run video-only extraction with one BLAS/OpenMP thread per worker and six workers; this is CPU preprocessing, while all learned training uses CUDA. No camera is opened. Remove only each explicitly validated, newly generated temporary MJPEG/CSV after reduced features, hashes and receipts are saved; keep original video, logs, per-clip NPZ and receipts.

For CMOSE, select 64 nearest distinct timestamps in a centered 8.8-second window from its native OpenFace sequence. Reject short/nonmonotonic windows prospectively. This is denser than the old 16-frame geometric proxies; it is still sparse sampling and does not establish calibrated blink frequency or true attention.

Shared 52-dimensional schema:

- 25 continuous values: gaze angles x/y, pose Rx/Ry/Rz, 17 AU intensities, two eye aspect ratios, one mouth-opening ratio.
- 25 temporal derivatives per second, zeroed across invalid tracking gaps.
- Tracking confidence and valid-tracking indicator.
- Validity requires `success=1`, confidence >=0.8 and finite required measurements. Invalid physical values become zero with an explicit mask; no forward filling or gap interpolation. Fixed physical clipping: angles ±pi, AU 0–5, eye ratios 0–2, mouth ratio 0–4.
- Mean/std comes from **DAiSEE training only**, valid physical/consecutive derivative observations; confidence/mask kept unstandardized. Apply the same normalization to both datasets. No target-validation fitting. Record schema/data checksums before training.

## Architecture and training

Both conditions use the identical model and recipe. A temporal encoder projects 52→64 channels, followed by four residual blocks with two kernel-3 convolutions, GroupNorm, GELU and dropout 0.1, dilations 1/2/4/8. Masked mean/max pooling gives 128-dimensional representations. The contrastive projection is 128→128→64.

Stage one: train this encoder with supervised contrastive loss, temperature 0.15, **15 epochs**, batch 128, 42 steps per epoch. Each batch has equal class representation. DAiSEE-only: 32 target examples per class. Transfer: 16 target + 16 source examples per class. Sampling with replacement supplies positives, but does not create new independent people or change held-out distributions. Two independent augmentation views: standardized physical jitter 0.02 training std and temporal shift up to two frames with explicit missing padding; preserve mask/gap structure. Do not permute physical time or augment validation/test. AdamW lr 0.0003, wd 0.01, gradient clipping 1, CUDA float32, TF32 disabled. Freeze encoder after this stage.

Stage two: learn a small ordinal evidence head from the frozen 128-dimensional facial representation plus a 32-dimensional projection of the frozen current R3D's 512-dimensional features. Ordered cut points are initialized from target training priors; the final scalar score layer starts at zero. Four ordered probabilities supply log evidence relative to training priors. Add this to the **frozen current R3D logits**, weighted by learnable positive strength `2*sigmoid(parameter)` initialized at parameter -3, and by valid-tracking fraction. This begins at baseline predictions (verify logit tolerance) and supplies zero correction for an empty tracking window.

Train only the evidence head: at most **40 epochs**, patience eight, natural target sampling, batch 128, AdamW lr 0.0003/wd 0.01. Loss: moderate inverse-frequency^0.25 class-weighted final CE + 0.2 weighted ordinal BCE + 0.1 temperature-2 baseline KL (including T²). Ordinal BCE positive weights use target-training threshold counts, square-root imbalance ratio clipped 0.25–4. No coefficients tuned after outcomes. Classifier checkpoints selected by unchanged gate first, then 0.6 accuracy + 0.4 macro-F1. Save optimizer/RNG/epochs for safe resume.

Reference motivation: [Safa et al., supervised contrastive ordinal engagement, 2025](https://arxiv.org/abs/2505.20676). This is a distinct controlled implementation, not a reproduction of its affect encoder or a promise of its reported accuracy. Its validation augmentation is not adopted.

## Evaluation and promotion

Matched float32 baseline and R3D target embeddings are the immutable audited artifacts from the completed CMOSE feature-transfer study. Validate exact target IDs/labels/ordering, precision and active weight hash. Only train/validation inference during development. Do not extract target test facial features until a candidate passes validation and selection is frozen.

Each condition is eligible only if its three-seed mean has strictly higher accuracy and macro-F1, no loss in balanced accuracy or class-0/class-1 recall, and >=2 individually passing seeds. CMOSE transfer additionally must exceed the DAiSEE-only mean accuracy with no lower macro-F1. If transfer fails this source-specific requirement but the target-only condition passes, the target-only condition may be considered on its own merit (do not attribute its gain to CMOSE). Freeze the single eligible winning checkpoint by validation score; no runner-up test search.

Require the selected candidate to beat the matched baseline on the same metrics on all 1,784 historical test clips, exceed majority accuracy, and have a positive lower bound of paired participant-bootstrap 95% accuracy gain (2,000 resamples, seed 20261014). The 63.59% target is separate from relative improvement. Repeated development validation and previously examined historical test are not fresh prospective evidence; the test contains only four class-0 clips.

No automatic model installation. Before any locally usable replacement: back up the active three files, independently reproduce candidate inference, verify export/CPU/GPU parity and application compatibility, and coordinate 64-frame live capture, original timestamps and matching CLNF/MJPEG preprocessing alongside the existing eight-frame R3D branch. Respect the extractor's research-use license and retain the original model if any metric/runtime requirement fails. A better research checkpoint alone is not a deployable replacement.

No paid compute, external data uploads, GitHub push, website/EXE release, or uncontrolled extra training. If data/extraction fails, diagnose and resume completed artifacts without changing this protocol against model scores. Separate final results/report from this immutable protocol.
