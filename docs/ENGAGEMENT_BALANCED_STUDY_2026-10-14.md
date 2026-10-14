# Bounded class-imbalance follow-up

User authorized further model improvement on 14 October 2026. This is a **new** experiment, not a rerun or alteration of the completed R3D/VideoMAE study. Status and measured results will be written to `data/models/engagement/balanced-study-20261014/`. No accuracy improvement is claimed before evaluation.

**Completion update:** all six runs finished and the independent audit passed. No candidate passed the replacement gate; active weights are unchanged. See [measured results and runtime fix](ENGAGEMENT_IMPROVEMENT_RESULTS_2026-10-14.md). The protocol below is retained as originally declared; do not rerun the completed experiment.

## Hypothesis and fixed scope

Prior studies showed modest overall accuracy gains with much worse rare-class recall. This experiment isolates a different imbalance objective: training-prior logit-adjusted cross-entropy, `CE(z + tau log(p_train), y)`. Natural sampling is used, without stacking class weighting, oversampling, focal loss or label smoothing. The method is motivated by [Menon et al., Long-tail learning via logit adjustment, ICLR 2021](https://arxiv.org/abs/2007.07314); the paper's results on other datasets are not expected accuracy claims for DAiSEE.

- Two fixed values: tau 0.5 and 1.0; three seeds each: 42, 89, 20261014.
- At most 12 epochs per run, patience 4; six runs maximum, no automatic search expansion.
- Current R3D weights; complete official training split; exact native YuNet eight-frame preprocessing. The existing network repeats those eight frames to sixteen internally. This deliberately preserves architecture/input compatibility while testing the loss change.
- AdamW: backbone 1e-5, head 1e-4, weight decay 0.01; cosine schedule; head then late-block then full-backbone training, with BatchNorm frozen.
- CUDA RTX 5070 Ti only; BF16; batch size 16. No paid resources, personal data uploads, or external datasets needed for this pass.
- Separate protocol/source/active-weight hashes, saved per-epoch optimizer/RNG checkpoints, and a Windows file lock. Existing experiment artifacts remain untouched.

## Evaluation safeguards

The same replacement gate remains in force: strictly higher accuracy and macro-F1, no decrease in balanced accuracy or class-0/class-1 recall; at least two of three seeds and the family mean must pass validation. Select family and seed before candidate test evaluation. If no family passes, do not generate candidate test predictions. A selected candidate must then pass the same matched test gate, beat majority accuracy, and have a strictly positive lower bound for paired participant-bootstrap accuracy improvement.

Validation has been repeatedly used for development and the test has been examined historically. Neither is fresh prospective evaluation. No claim of reliable classroom accuracy is justified without new participant-disjoint consented evaluation. No relabelling or selective deletion based on model errors is authorized by this experiment.

No model is automatically installed. Export/inference parity and application compatibility must be verified first. Preserve/back up active artifacts before any eligible replacement. The configured target stays 63.59%; do not lower it to claim success.

## Related runtime correction

The app's eight frames were sampled over roughly 0.77 seconds despite training's roughly 8.8-second span. A separate tested frontend change will sample eight frames over 8.8 seconds, show progress, release the camera on cancellation/failure, and stop cancelled submissions. This is a preprocessing-alignment fix, not evidence that classification accuracy improved. Camera use remains explicit and optional; no user camera is activated for development tests.

## Run / inspect

```powershell
.\.venv\Scripts\python.exe -u -m scripts.train_engagement_balanced
Get-Content data/models/engagement/balanced-study-20261014/status.json
```

Do not launch duplicate jobs. Reuse the same command only for a genuine interruption; saved epochs resume. Completed studies refuse to rerun. The PC must remain awake during GPU training.
