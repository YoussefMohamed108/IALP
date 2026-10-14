# Corrected R3D and VideoMAE engagement study

Status: **completed on 14 October 2026 at 02:18:51 Africa/Cairo**. Neither candidate passed the replacement gate; the current model remains unchanged. See [the final verified results report](ENGAGEMENT_BACKBONE_RESULTS_2026-10-14.md). The protocol below is retained as the experiment record; do not restart this completed study.

## Scope and safeguards

User authorized CUDA training of corrected R3D followed by VideoMAE and replacement **only if better**. The study does not write to the deployed `model.pt`, `model.ts`, or `metadata.json`. It checks their SHA256 digests before and after the study. A candidate must pass runtime compatibility/parity checks before a separate promotion; training never installs a checkpoint automatically.

The current model remains `daisee-r3d18-k400-yunet-1.0.0`. Its older 1,638-clip test result must not be compared directly with a new 1,784-clip result.

## Data and models

- Official DAiSEE participant-disjoint splits: 5,358 training / 1,429 validation / 1,784 test clips. Both AVI and MP4 are included. Missing labels, duplicate IDs, participant overlap, and failed frame reads abort the experiment.
- Training cache: sixteen different positions covering 6%-94% of each clip. Separate native-resolution YuNet face crops (112 px) and full-frame 224 px inputs; the body models apply their upper-central crop inside the network. No frozen image embeddings.
- Current-model baseline: its original eight-frame/native YuNet preprocessing, evaluated on the same complete clip IDs as the candidate.
- R3D: initialize from the current accepted video weights; screen face versus upper-body input using seed 42, then repeat the validation-selected input with seeds 89 and 20261014.
- VideoMAE: three seeds (42, 89, 20261014), Kinetics-pretrained base checkpoint, four-class replacement head. Pinned checkpoint revision, SHA256s and licence are saved under `data/models/pretrained/videomae-base-kinetics/source.json`.
- The VideoMAE checkpoint uses CC BY-NC 4.0: non-commercial research only unless appropriate rights are obtained. No public redistribution/deployment is part of this study.
- Transformers 5 changed attention-bias tensor names. The loader explicitly maps the pretrained query/value biases, supplies the original zero key bias, and refuses missing backbone weights. Only the 400-to-4-class head is newly initialized.

## Training protocol

- RTX 5070 Ti CUDA; BF16 mixed precision. No silent CPU fallback.
- Effective batch 16: R3D batch 16; VideoMAE batch 8 with two-step accumulation and gradient checkpointing. Batch sizes are CUDA-probed before the protocol is locked.
- Epoch 1 trains the head; epoch 2 adds the last backbone block(s); epoch 3 onward trains the complete backbone, except frozen BatchNorm statistics/parameters.
- AdamW backbone LR 1e-5 / head LR 1e-4, cosine decay, weight decay 0.01, gradient clipping 1.0.
- Moderate inverse-frequency weighting (exponent 0.25), cross-entropy with 0.02 label smoothing. No combined oversampling/focal/ordinal/contrastive stack.
- Temporally consistent horizontal flips, brightness and contrast augmentation.
- R3D maximum 12 epochs per run; VideoMAE maximum 10; early stopping after four non-improving epochs.
- Epoch checkpoints include optimizer and RNG state for resumption. Interrupted epochs repeat from the previous saved epoch. An OS file lock prevents concurrent study runners.

## Selection and replacement gate

1. Checkpoint selection uses validation only. Prefer checkpoints passing the nonregression gate, then rank by 0.6 accuracy + 0.4 macro-F1.
2. A model family requires all three seeds, at least two passing seeds, and a passing mean validation result.
3. Passing means strictly higher accuracy and macro-F1 than the current baseline, no decrease in balanced accuracy, and no decrease in either class-0 or class-1 recall.
4. Select one family by mean validation score and one passing checkpoint within that family. Save the selection before opening candidate test predictions.
5. Evaluate the selected checkpoint and current model on identical complete test clip IDs. Repeat the same nonregression gate and require beating the test majority baseline.
6. Require the paired participant-bootstrap 95% interval for the test accuracy improvement to be strictly positive. This guards against replacing the model for a tiny/noisy gain.
7. If the selected candidate fails, retain the current model. Do not try runner-ups against the same test results. If all families fail validation, do not open candidate test predictions; still measure the complete baseline test set.
8. Even a statistically better checkpoint is not installed until runtime preprocessing, frame count, API limits, CPU/GPU inference, and export parity have been verified. The existing UI/API currently collects/accepts eight frames and needs coordinated changes for a sixteen-frame replacement.

Runtime inspection also found a temporal-window mismatch: `app/static/app.js` captures eight frames at approximately 110 ms intervals (roughly 0.77 s between first and last), while DAiSEE cache sampling spans about 8.8 s. Any deployment parity check must address capture duration as well as frame count. The existing UI and live model are unchanged by this training study.

Configured reference: 63.59%; the cited ResNet+TCN paper reports 63.9%. Both are recorded separately. Neither is a guarantee or sufficient evidence of minority-class usefulness.

## Run and inspect

### Verified preflight (14 October 2026)

- `python -m pytest tests -q`: **331 passed**, seven dependency deprecation warnings, 110.81 seconds. A first unscoped pytest invocation also collected an archived `tmp/source-check-.../tests` copy and failed its isolation assertion; the intended `tests/` suite was then run explicitly.
- Twenty-one targeted engagement/data-quality/model-quality checks passed. They cover the participant boundary, unique temporal positions, checkpoint bias conversion, progressive unfreezing, three-seed gate, and participant-cluster uncertainty calculation.
- CUDA probes passed with finite losses and backward gradients after exact VideoMAE backbone loading. Warm R3D batch-16 forward/backward times: 0.080 / 0.073 s. Warm VideoMAE batch-8 times: 0.230 / 0.232 s. These are synthetic probes, not full epoch or application latency measurements.
- Complete train/validation caches prepared: 5,358 / 1,429 clips. Training cache logged three fallback face frames out of 85,728 sampled frames. This does not prove absence of all visual artefacts.
- Visually inspected a train-only contact sheet covering the four labels and low-sharpness/fallback examples. Inspected crops were usable; labels were not modified.
- The legacy-preprocessing validation cache emitted MPEG4 decoder warnings while still returning frames. This limitation is retained rather than silently excluding hard clips.
- The hidden study process was launched at 01:00 local time on 14 October 2026. Initial logs: `data/logs/engagement-backbones-20261014-010007.stdout.log` and `.stderr.log`. Consult `status.json` for current state; this launch record is not evidence of completion.

From the repository directory:

```powershell
.\scripts\start-engagement-study.ps1
Get-Content .\data\models\engagement\backbone-study-20261014\status.json
Get-Content .\data\logs\engagement-backbones-<timestamp>.stdout.log -Tail 15
```

The launcher returns while a hidden training process continues. Keep the PC awake; shutdown/sleep pauses computation. Rerun the launcher after an interruption to resume saved epochs. Do not start it while a separate cache-builder is still writing the same caches. Do not change the protocol/source/deployed model during an active study. Completed experiments are locked against silent retuning.

The full sequence can take hours; estimate only after observing full-backbone epoch timings, not the faster frozen-head epoch.

Artifacts:

- `data/models/engagement/backbone-study-20261014/protocol.json`: locked protocol, source hashes, dataset fingerprints, baseline hashes.
- `status.json`: running phase or final/failure state.
- `<variant>-seed<seed>/history.json`, `best.pt`, `resume.pt`, `result.json`: training evidence.
- `selection.json`: validation-only selection.
- `test-comparison.json`: matched final test metrics or baseline-only result.
- `report.json`: final decision; `promoted` remains false until separate runtime verification.
- `output/engagement-backbone-audit/`: train-only contact sheet and selected crop diagnostics.

## Limitations

The official test has already been examined in earlier experiments, so it is a historical regression benchmark, not independent prospective validation. Only four test clips are class 0. Decoder warnings and ambiguous visual labels still require care; a sample contact sheet is not an exhaustive corruption audit. No labels are changed based on a model's mistakes. Fresh consented, independently annotated participants remain necessary before claiming real-world accuracy. Camera predictions are opt-in assistive signals, not grounds for grading or discipline.
