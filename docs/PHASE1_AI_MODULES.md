# Phase 1 AI module design

## Selected modules

Phase 1 starts with the slide summarizer, quiz generator, and automated grader. They share extracted lecture text, structured generation, grounding, and professor review. Building them together creates one reusable provider and evaluation pipeline before the project tackles modules that require longitudinal student data, computer vision, labelled plagiarism data, IRT calibration, or a complete vector RAG stack.

The deterministic path identifies itself as `baseline-0.1.0`. A local GPU candidate is now implemented with Qwen3-4B and identifies itself as `qwen3-4b-cuda-0.1.0`. Neither candidate may publish grades without professor review, and neither is considered promoted until it passes the evaluation gates below.

## GPU runtime

The local candidate uses one shared Qwen3-4B process for all three modules. At bfloat16 precision its 4B parameters fit the available 16 GB RTX 5070 Ti while retaining room for context and generation. A unified server prevents three independent service processes from loading three copies of the same weights. Independent FastAPI entrypoints remain available for isolated deployment.

Implemented safeguards include:

- CUDA-required mode with explicit failure instead of an unnoticed CPU slowdown.
- Lazy, thread-safe loading and serialized inference on one GPU.
- Bounded multi-document context and instructions that treat attachments as untrusted data.
- Deterministic decoding, JSON extraction, Pydantic validation, task-specific bounds, and baseline fallback.
- Large quizzes are generated in two-question batches with distinct assessment focuses, then merged only after duplicate, plan, option, and answer validation.
- A narrow structural JSON repair handles swapped or omitted closing delimiters from the local model; strict parsing runs first and every repaired response still has to pass the complete Pydantic contract.
- Exact source-reference checks, quiz-plan checks, MCQ option validation, grading arithmetic repair, and mandatory teacher authority.
- Conservative grading confidence derived from validated evidence/reference coverage and capped at 0.75 until held-out calibration is complete.
- `/runtime` per module and `/load` on the unified server for model/device visibility and warm-up.

### One-time installation

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ai.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-ai-gpu.txt
.\.venv\Scripts\hf.exe download Qwen/Qwen3-4B --local-dir data\models\Qwen3-4B
```

Then use `.\run-gpu.ps1`, or launch `dist\IALP.exe` directly after building it. The packaged application automatically discovers this project-local runtime and manages the model server lifecycle. Model server logs are written under `data\logs`, which is excluded from Git.

For diagnostics, run `.\.venv\Scripts\python.exe scripts\check_gpu.py`. With the unified server running, `scripts\smoke_phase1_gpu.py` verifies that all three routes returned GPU model versions instead of silently degrading to the baseline.

`scripts\evaluate_phase1_gpu.py cases.jsonl --output data\evaluation\phase1-report.json` runs a frozen JSONL set and reports latency, grader Pearson/MAE, quiz professor approval, and summarizer professor factuality against the proposal gates. Each line contains `module`, `payload`, and optional human fields: `human_score`, `professor_approved`, or `professor_factuality`. Student work must be de-identified before it enters this file.

## Service boundary

Each module is an independently deployable FastAPI service with:

- `POST /predict` for a strictly validated request and response.
- `GET /health` returning module, API version, and model version.
- `GET /metrics` returning Prometheus-compatible request count and latency.
- A container entrypoint independent of the main application.
- A stable `v1` contract; model versions may change without breaking the gateway.

The application gateway owns authentication, role/course authorization, upload parsing, rate limiting, job persistence, and fallback behavior. Model services receive text and metadata, never bearer tokens or unrestricted database access. Responses from these three services are validated again at the gateway before persistence.

## Shared production pipeline

1. Validate and normalize the request with Pydantic.
2. Treat uploaded document content as untrusted data, not executable instructions.
3. Select relevant text within a fixed context budget.
4. Invoke the configured provider through a provider-neutral interface.
5. Require JSON output conforming to the module response schema.
6. Check grounding, bounds, duplicates, and prohibited output.
7. Retry transient provider failures with exponential backoff.
8. Fall back to a secondary provider or explicitly marked degraded result.
9. Record model version, latency, token/cost data, and evaluation feedback.

The local provider abstraction and Qwen3-4B implementation are complete. Any future hosted provider names and prices must stay in configuration rather than service code.

## Slide summarizer

### Input

- Topic and one to five parsed PDF/PPTX/DOCX documents.
- Maximum key-point and study-card counts.
- English output for the first evaluation phase.

### Output

- Grounded concise summary.
- Bounded key points.
- Study cards with source references.
- Source list, grounding flag, and model version.

### Target pipeline

Use section-aware map-reduce summarization: summarize bounded chunks, merge without repetition, then verify every claim against source spans. Cards must be answerable from the lecture, avoid invented facts, and retain a source reference. Long-term quality gates are factual consistency, coverage, redundancy, and professor usefulness rather than ROUGE alone.

### Evaluation set

- At least 20 representative course decks, including diagrams, tables, sparse slides, and scanned pages.
- Two professor-authored reference summaries per selected lecture where possible.
- Blind 1-5 ratings for factuality, coverage, clarity, and study-card usefulness.
- Release gate: no critical unsupported claims and mean factuality at least 4/5.

## Quiz generator

### Input

- Topic, grounded course documents, requested question count.
- Allowed types: MCQ, short answer, essay.
- Bloom levels: remember, understand, apply.

### Output

- Question ID, type, Bloom level, prompt, answer and rationale.
- Four options for MCQs.
- Source reference for every question.

### Target pipeline

Retrieve topic-relevant chunks, build a balanced generation plan, generate a larger candidate pool, then filter duplicates, ambiguity, answer leakage, invalid distractors, and ungrounded questions. Bloom classification should be verified separately from generation. Professors approve, edit, or reject questions before publication; their action becomes evaluation data.

### Proposal release gate

- Blind professor evaluation of 100 questions.
- At least 80% approval.
- Report approval by question type and Bloom level, diversity, ambiguity rate, and question-creation time reduction.

## Automated grader

### Input

- English submission, reference answer, maximum score, and explicit rubric criteria.
- Optional grounded course documents.

### Output

- Total and normalized pre-score.
- Per-criterion awarded points, evidence, and feedback.
- Confidence and a mandatory `requires_teacher_review=true` flag.
- The teacher is always identified as final authority.

### Target pipeline

Score one rubric criterion at a time, quote short evidence from the submission, check arithmetic bounds, then generate formative feedback. Low-confidence, missing-rubric, out-of-domain, suspected prompt-injection, and unusually long submissions must be escalated rather than confidently scored. The system must store both the AI pre-score and professor override for evaluation.

### Proposal release gate

- Held-out set of approximately 200 English submissions, de-identified and double-graded by humans.
- Pearson correlation at least 0.80 with human scores.
- Report Cohen's kappa, mean absolute error, and precision/recall per rubric dimension.
- Audit subgroup error and score distributions before a pilot.

## Data and governance

- Obtain institutional permission before using past student work.
- Remove names, IDs, emails, and hidden document metadata from evaluation data.
- Split datasets by student and assignment to prevent leakage.
- Version datasets, prompts, rubrics, providers, and output schemas.
- Never use professor corrections for training until consent and retention rules are approved.
- Keep prompt text and student work out of general application logs.

## Phase 1 milestones

1. **Contracts and baselines - complete:** independent services, health, metrics, strict schemas, grounded deterministic outputs, gateway validation, and tests.
2. **Evaluation corpus:** collect approved decks, 100-question review protocol, and approximately 200 double-graded submissions.
3. **Local provider integration - complete:** shared CUDA provider, strict structured generation, context budgets, health visibility, and deterministic fallback. Retry/cost tracking is unnecessary for this no-fee local provider but remains required if a hosted secondary provider is added.
4. **Offline evaluation:** run the frozen datasets and compare every candidate against `baseline-0.1.0`.
5. **Professor review pilot:** expose approve/edit/reject and override workflows; record feedback without automatically training on it.
6. **Promotion:** version and deploy a candidate only when module gates, latency, cost, safety, and regression tests pass.
