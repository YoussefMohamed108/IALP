# IALP model release record

This release uses six model bundles across nine application modules. “Finalized” means the artifact is versioned, reproducible, contract-tested, checksummed, integrated, and assigned an honest deployment status. It does not mean every research metric has been achieved or that an institutional pilot has occurred.

| Bundle | Origin | Applied modules | Release status | Held-out evidence |
|---|---|---|---|---|
| Qwen3-4B | Pretrained, unchanged weights | Quiz, grader, summarizer, Socratic tutor | Approved local GPU candidate | Live CUDA structured-output smoke; human review remains mandatory |
| UCI XGBoost | Trained locally on GPU | Dropout warning | Approved research candidate | F1 0.8702, ROC-AUC 0.9502 |
| HC3/M4 stylometry | Trained locally | Originality screening | Approved screening candidate | Academic precision 0.982; PAN matching F1 0.8848 |
| all-MiniLM-L6-v2 | Pretrained, unchanged weights | Originality, RAG tutor, knowledge index | Approved local embedding | Retrieval and semantic-matching integration tests |
| DAiSEE face-aligned R3D-18 | Kinetics-pretrained, fine-tuned locally on GPU | Opt-in engagement | Experimental/assistive only | Four-class accuracy 0.5293, balanced accuracy 0.3006, macro-F1 0.3013 on 1,638 official test clips; above the 0.5183 majority baseline but below the 0.6359 research reference |
| Collaborative path + MAP Rasch | Deterministic algorithms, no training | Path and adaptive difficulty | Experimental research candidate | Recommendation smoke passes; the proposed SE < 0.3 within 10 Rasch items is mathematically unreachable with prior variance 1 (best case approximately 0.5345) |

The machine-readable registry is `data/models/registry.json`; it is regenerated with `python scripts/finalize_models.py`. That process exports `data/models/engagement/model.ts`, calculates SHA-256 checksums, runs representative artifact inference, and writes `data/evaluations/model_release_report.json`. Run `python scripts/validate_models.py` to create the proposal-aligned nine-module record at `data/evaluations/model_validation_report.json`.

Run the unified Qwen server and then `python scripts/smoke_phase1_gpu.py --output data/evaluations/qwen_gpu_smoke.json` to verify all four Qwen-backed routes on CUDA. Run the complete application test suite before packaging.

## Non-negotiable limitations

- The engagement vision model improved through YuNet five-landmark face alignment and Kinetics-pretrained R3D-18 temporal features, but it did not pass the external research quality gate. It cannot be used for grading, discipline, attendance, or automated intervention. It consumes an eight-frame consented burst; the behavioral signal remains primary and no image is retained.
- Originality and AI-writing scores are screening evidence, never proof of misconduct.
- Dropout scores support an assigned advisor and cannot automatically restrict a student.
- Generated grades require teacher approval. Tutor and quiz output must remain grounded in course material.
- Pilot outcomes, fairness across institutional subgroups, longitudinal drift, and observed uptime require deployment and real participants.
