# Remaining-module release-candidate notes

Historical note: the MobileNetV3 section below predates the face-aligned temporal R3D-18 candidate. Use [MODEL_RELEASE.md](MODEL_RELEASE.md) for the later engagement release status and [HANDOVER.md](../HANDOVER.md) for current app/provider/deployment behavior.

## Learning path recommender

`ai_services.path_recommender` combines live concept gaps, prerequisite readiness, attempt history, and cosine-similar peer outcomes. Stable database-backed A/B assignment compares `gap_first` control with adaptive ranking. Recommendations never hide published content. `recommendation_events`, interactions, and staff feedback provide the evaluation trail.

## Socratic RAG tutor

Uploaded course chunks are embedded by local MiniLM in Chroma, cached in Redis, and retrieved in course scope. Qwen receives only bounded passages and must return passage citations, hints, and a follow-up question. If retrieval fails, the tutor refuses an unsupported answer; if Qwen fails, a lexical grounded response remains available. Tutor history is stored as text/citations, not binary attachments.

## Adaptive difficulty

The engine uses a one-parameter Rasch model with a normal-prior MAP estimate and Newton updates. It selects the unanswered item closest to a configurable target success probability and reports standard error; convergence requires at least ten responses and error below 0.3. This is an adaptive practice recommendation, not a final grade.

## Opt-in engagement

The visual candidate is a MobileNetV3-Small multi-head model trained with official DAiSEE train/validation/test partitions on this machine's CUDA GPU. The available artifact decoded 2,900 training, 1,133 validation, and 1,473 test clips. Held-out engagement balanced accuracy is 0.2578 and macro-F1 is 0.2222, so it is not treated as a reliable standalone classifier. Its measured reliability caps its influence and displayed confidence; behavioral activity/focus signals dominate. A consenting student may send one frame for a single request. The API persists only aggregate probabilities and `image_retained=false`; withdrawal has no academic penalty.

These are research release candidates. Institutional subgroup/fairness review and the proposal's controlled pilot remain mandatory before production decisions or outcome claims.
