# Model quality audit and improvement pass

Date: 13 October 2026. Status: **partial improvements, not all proposal targets met**.

This record supersedes broad interpretations of older “approved candidate” or
“finalized” labels. A passing software test or structured response is not measured
educational accuracy. No human ratings or pilot outcomes were fabricated.

## What changed in the application source

- Knowledge retrieval now combines MiniLM semantic ranks with lexical TF-IDF
  ranks using reciprocal rank fusion. On BEIR SciFact's 300 test queries,
  Recall@5 improved from **0.7413 to 0.7766**, and nDCG@10 from **0.6484 to
  0.6840**. The fusion constant was selected using 809 training queries, not
  test labels. This is retrieval quality, not a tutoring satisfaction score.
- The new knowledge index is course-scoped, RAM-only, capped to 5,000 chunks
  and four courses, and invalidated on insertion/deletion. A real isolated
  Chroma/MiniLM integration check passed relevance, course isolation and cache
  invalidation. Larger collections retain dense retrieval.
- Quiz evidence can reserve several independently stated facts from one slide.
  Previously, both a one-passage-per-slide limitation and mismatched predicate
  filters silently excluded normal statements such as “classification predicts”.
  Selection and validation now share the same rule. Source quotations and IDs
  remain server-owned; question type, Bloom level and ID are constrained to the
  actual batch/repair plan. Reordered model output is matched by ID.
- Fully self-contained split facts no longer reserve a duplicate whole-slide
  slot. Visual or dependent procedural context is retained. Local Ollama
  generation prefers one question per call after larger constrained batches
  produced type/level errors and truncation; other providers retain their
  existing batch defaults. This fixes software defects but does not guarantee
  the requested count or meaningful Bloom-level application.
- Summary/quiz/tutor guards reject near-identical statements with reversed
  negation. Checks are clause-scoped to avoid rejecting a valid positive fact
  merely because a later clause is negative. The quiz wrapper cannot bypass
  contradiction checks. These remain lexical safeguards, not complete semantic
  entailment or an independent factual-accuracy measurement.
- A real model's positive grading marks are refused if its supposed submission
  evidence is blank or fabricated. Five of 200 Qwen essay requests were refused
  for this reason instead of displaying unsupported scores.
- OULAD aggregation now counts globally unique active days/resources across CSV
  chunks. Summing per-chunk distinct counts could inflate behavioral evidence.
- Learning paths no longer describe a neutral default as an observed
  “similar learners” statistic when no peers exist.
- Adaptive uncertainty is evaluated at the final estimate. The response explains
  the actual item-information limit rather than reporting artificial convergence.

## All nine modules and their real targets

| Module | Target / evidence | Current conclusion |
| --- | --- | --- |
| Quiz generator | >=80% professor approval on 100 blind-reviewed questions | Evidence selection and generation contracts improved; faculty approval remains unmeasured. Latest fixture counts are in the machine-readable report, not an approval score. |
| Automated grader | Pearson >=0.80 on 200 human-scored submissions | Current Qwen 3.5 9B: r=0.4236 on 195 accepted public ASAP2 essays; 5 refused. A separate newly trained essay scorer reached r=0.8073 on all 200 held-out essays, but is limited to seven public school-essay prompts and was not substituted into generic university grading. |
| Dropout warning | F1 >=0.75 on behavioral data | Applied UCI first-semester academic model revalidated at F1=0.8702, precision=0.8671, recall=0.8732. A corrected day-60 OULAD behavioral candidate reached only F1=0.3574. These are different populations and prediction horizons; the UCI result must not be claimed as a day-60 behavioral result. |
| Learning paths | >=10% quiz-score uplift after four-week controlled use | Deterministic behavior checked and misleading rationale fixed. Uplift requires a real controlled pilot. |
| Originality screening | Labeled plagiarism F1; AI-text accuracy (no numeric threshold specified in proposal) | Larger PAN evaluation: precision=1.0000, recall=0.7833, F1=0.8785 on 300 positive/300 rotated control pairs. Existing ChatGPT academic F1=0.7674/precision=0.9820 does not generalize across other generators. A multi-generator candidate improved several cohorts but failed validation/non-regression checks and was not promoted. |
| Socratic RAG tutor | >=85% student-rated relevance and factual QA | Retrieval improved; extractive fallback is still possible. Student relevance and independent answer accuracy remain unmeasured. |
| Adaptive difficulty | SE <0.3 within ten questions/topic | With prior variance 1, best-case SE after ten Rasch items is 0.5345. At least 41 perfectly targeted items are needed for <0.3; real items may require more. This target needs a supervisor-approved revision or a separately validated model/prior, not a fabricated smaller SE. |
| Engagement | External reference 63.59%; proposal itself has no numeric engagement accuracy target | Applied four-class model remains about 52.9% accuracy / 0.301 macro-F1. Three GPU candidates failed acceptance. Vision remains opt-in, behavior-primary and experimental. |
| Slide summarizer | Source-grounded summaries; operational faculty factuality gate >=4/5 | Evidence-bank and contradiction fixes applied. Structured fixture checks are not faculty factuality ratings. |

Qwen was run through the actual local tool functions on this PC's GPU. Gemini
keys, quota and user model preferences were not touched. A synthetic printed
vision fixture transcribed both 3x4 and 3x3 dimensions correctly; one fixture is
not general vision/OCR accuracy on complex lecture diagrams.

The final local study fixture produced **7 validated MCQs out of 10 requested**,
with no detected structural errors, repeated prompts or missing quotations.
Earlier iterations returned 2–8; these are successive debugging runs on the
same small fixture, **not independent accuracy estimates**. Remaining items
were refused because their answers/rationales exceeded the assigned evidence.
The final quiz took about 66 seconds while the packaging/test process was also
running; that is not a controlled latency benchmark. The summary returned five
grounded points and three study cards after bounded repairs. The tutor used its
cited extractive fallback. Reliable quiz completion, Bloom-level quality,
general tutoring quality and faculty factuality are therefore still open.

## Trained candidates and promotion decisions

### Essay scorer: bounded benchmark success

`scripts/train_essay_quality_candidate.py` trains word/character TF-IDF plus
Ridge regression, using **19,622 training essays**, **4,906 validation essays**
and **200 frozen test essays**. The same 200 essays were excluded from all
training/selection in the Qwen comparison. Normalized exact-text duplicates of
the test cases were removed from training. Demographic attributes were not
loaded. Regularization was selected on validation only.

- Validation r: 0.8211.
- Test r: **0.8073**; MAE **0.5030** on the 1–6 scale.
- Approximate Fisher 95% correlation interval: 0.752–0.852. The point estimate
  crosses the target, but this interval does not establish r>=0.80 with 95%
  confidence in the population.
- Artifact: `data/models/grading/asap2-candidate-20261013/model.joblib`.
- **Not promoted.** It learns prompt-specific writing/wording patterns, not
  factual grading against arbitrary university rubrics. Real lecturer-scored
  university assignments and unseen-prompt testing are required before applying
  it generally. It must not award official grades automatically.

### Engagement: three honest failed experiments

| Candidate | Test accuracy | Test macro-F1 | Decision |
| --- | --- | --- | --- |
| Regularized head on frozen locally fine-tuned R3D features | 0.5061 | 0.2958 | Reject: regression. |
| Late-layer GPU fine-tuning with frozen BatchNorm | 0.5403 | 0.2837 | Reject: accuracy increase hid worse class discrimination. |
| Frozen spatial MobileNet features + native eight-frame temporal convolution | 0.4890 | 0.2133 | Reject: poor transfer to test clips. |

Selections used validation only. The historical test set has already been
evaluated in earlier project work; these results are regression checks, not a
new independent university validation. Severe imbalance includes only four
usable level-0 test clips. We did not merge labels into a binary task to inflate
accuracy, tune on test labels, or promote a weaker model. After three failed
acceptance runs, the debugging process requires a data/architecture review
before a fourth blind retuning attempt.

### Originality: generalization is the bottleneck

The applied detector was freshly tested on PeerRead ChatGPT, BLOOM, Cohere,
Davinci, Dolly and Llama cohorts. BLOOM's original alternate schema and blank
JSONL lines are now handled, rather than silently excluding that cohort.

The existing classifier's recall falls as low as 0.0218 on Llama and 0.1085 on
BLOOM. Its ChatGPT precision must not be advertised as universal authorship
accuracy. Human reviews repeat across generator cohorts, so these cohort rows
must not be pooled as independent samples.

A new **30,790-row** multi-generator training set and **6,945-row** validation
set were used. PeerRead was excluded from fitting and model selection; exact
normalized duplicate hashes were removed across split boundaries. The new
candidate improved matched-cohort ChatGPT F1 from 0.7629 to 0.9280 and Cohere F1
from 0.4076 to 0.8616, but its validation F1 regressed from 0.9440 to 0.8709,
and BLOOM precision dropped to 0.3879. **It was rejected**, not substituted
merely because some headline scores looked better. Cohort subsets differ from
the original full benchmark after deduplication; compare baseline and candidate
only within the same reported rows.

## Verification and saved evidence

The detailed consolidated record is generated by
`scripts/build_model_quality_report.py` as
`data/evaluations/all-model-quality-20261013.json`.

Other reproducible evidence:

- `classifier-audit-20261013.json`: applied classifier and generator-cohort checks.
- `retrieval-quality-20261013.json`: MiniLM/lexical/fusion selection and test metrics.
- `knowledge-integration-20261013.json`: real isolated vector-service integration.
- `pan-quality-20261013.json`: larger passage-matching evaluation.
- `local-llm-quality-20261013.json`: 200 attempted grades, refusals and study-tool outputs.
- Separate candidate directories under `data/models/`: no deployed trained
  artifact was overwritten by these experiments.
- `tests/test_model_quality.py` and `tests/test_quality_regressions.py`: quality
  gates, uncertainty, exact aggregation, source selection and contradiction tests.

Reports/weights are intentionally local and git-ignored. No dataset, API key or
private student database was published. The public website's download is not
changed by these model experiments. Specialist-runtime distribution remains
separate from the lightweight EXE; training candidates were not bundled or
promoted as active models.

The full regression suite passed **310 tests** after the final evidence fix
(80.84 seconds, seven dependency deprecation warnings). The final PyInstaller
build completed successfully, including the custom icon. Its packaged smoke
check passed startup, chat/memory settings and campus/UI availability in an
isolated disposable SQLite database in **4.24 seconds**.

- Local executable: `dist-desktop/IALP.exe`, rebuilt 13 October 2026 at 23:17
  local host time, 78,438,879 bytes.
- SHA256: `F229A4BF60ABF48FB29C63ED48AE9B63EC3852B8F9169BFB8B4C158D37282EF4`.
- This is a verified local source release, not a declaration that every model
  has reached educational accuracy targets. The public website download and
  the older `IALP-Desktop-Icon.exe` copy were not updated in this pass.
- Restart the application and relevant local AI services to load source
  changes. Existing accepted trained weights remain unchanged.

## Next work that can genuinely close the remaining gates

1. Have lecturers blind-review 100 generated questions and mark a frozen set of
   actual university submissions; approve an explicit grading rubric and prompt
   generalization protocol before promoting any scorer.
2. Redesign engagement evaluation around the scarce classes, full temporal
   evidence and independent consented validation. Do not infer reliable learner
   engagement from a single face or use it for grading/discipline.
3. Evaluate originality on diverse recent generators and legitimate translated,
   edited and multilingual writing. Preserve an inconclusive outcome and
   teacher review instead of optimizing raw accuracy at the expense of false
   accusations.
4. Obtain supervisor agreement on the adaptive SE/item budget and run the real
   four-week path/tutor pilot. A script cannot create genuine student ratings
   or learning gains.

## Method references

- [Sentence Transformers retrieve-and-rerank guidance](https://sbert.net/examples/sentence_transformer/applications/retrieve_rerank/README.html)
  motivates separating retrieval evidence from answer generation; the local
  measured fusion experiment above is not a claim that a cross-encoder was added.
- [Abedi and Khan, ResNet+TCN engagement study](https://arxiv.org/abs/2104.10122)
  motivates explicit spatial/temporal modeling. Our compact frozen-MobileNet
  experiment is not a reproduction of its jointly trained ResNet architecture.
