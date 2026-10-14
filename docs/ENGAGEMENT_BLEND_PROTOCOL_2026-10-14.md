# Fixed ensemble follow-up

Declared while the six-run imbalance study is still in progress, before inspecting combined predictions. This is a separate local evaluation; the running training protocol and original backbone study remain unchanged.

**Completion update:** all twelve fixed validation evaluations finished and passed independent calculation/identity audits. No mixture passed the replacement gate; no candidate test predictions were generated. See the [final results](ENGAGEMENT_IMPROVEMENT_RESULTS_2026-10-14.md). Do not rerun or expand the completed study.

Hypothesis: a class-balanced model may make complementary errors to the original model. Fixed arithmetic probability pooling may retain some minority-class improvement without the full accuracy penalty. This is an engineering hypothesis, not an established improvement on this dataset.

- No additional training or fitted calibration parameters.
- Candidate weight is exactly 0.25 or 0.50, with the rest assigned to the current model.
- Apply both weights to each tau family (0.5 and 1.0), paired by the three prescribed training seeds: four mixture families, twelve deterministic validation evaluations maximum.
- No coefficient sweep, no additional ratios, and no test-based tuning or runner-up testing.
- Require the same unchanged validation gate, >=2/3 passing seeds, passing mean, then matched historical test improvement with the paired participant-bootstrap lower bound above zero.
- Keep the same four labels and 63.59% reference target. Do not collapse classes to inflate reported accuracy.
- Preserve source/input/model hashes and official clip ordering. Save validation selection before test evaluation. No test evaluation at all when all mixtures fail validation.
- A mixture uses two eight-frame models and approximately doubles inference work. It is not installed automatically: both constituent artifacts, preprocessing and export/inference parity need verification, followed by backup of the active files, before replacement.
- Repeated validation use increases development overfitting risk; this still needs fresh, independently annotated participant-disjoint evaluation before real-world claims.

Command after all six training runs finish:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_engagement_blends
```

Evidence is written only under `data/models/engagement/blend-study-20261014/`. Completed blend studies refuse to rerun.
