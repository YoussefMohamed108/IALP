# AI dataset acquisition

Raw datasets live under `data/datasets/raw/`. The complete `data/` tree is ignored by Git and must remain outside the source repository.

Run the resumable acquisition script from the project root:

```powershell
./scripts/download_ai_datasets.ps1
```

The script skips completed files, downloads only from the dataset owners' official distribution points, extracts the smaller ZIP datasets, and retains the large EdNet archives for streaming ingestion.

## Acquired datasets

| Area | Dataset | Local directory | Usage/license note |
|---|---|---|---|
| Quiz generation | SciQ | `quiz/sciq` | CC BY-NC 3.0 |
| Automated grading | ASAP 2.0 | `grading/asap2` | CC BY 4.0 |
| Summarization | SciTLDR | `summarization/scitldr` | Apache 2.0 |
| Dropout prediction | UCI Student Dropout | `dropout/uci_student_dropout` | CC BY 4.0 |
| Dropout prediction | OULAD | `dropout/oulad` | CC BY 4.0 |
| Knowledge tracing and recommendation | EdNet KT1-KT4 and content metadata | `knowledge_tracing/ednet` | Retain the provider documentation and citation |
| Knowledge tracing and recommendation | XES3G5M | `knowledge_tracing/xes3g5m` | MIT; open alternative to gated FoundationalASSIST |
| Plagiarism evaluation | PAN-PC-11 | `integrity/pan_pc_11` | Free for research; retain its citation |
| Machine-generated text detection | M4 | `integrity/m4` | Preserve the licenses and attribution of each included source |
| Machine-generated text detection | HC3 | `integrity/hc3_dataset` | CC BY-SA 4.0; `integrity/hc3` contains the official code |
| Grounded tutor evaluation | RAGTruth | `rag/ragtruth` | MIT |
| Retrieval evaluation | BEIR SciFact | `rag/beir_scifact` | Claims are CC BY 4.0; abstracts are ODC-By 1.0 |

## Gated/manual downloads

These providers require the researcher to personally accept their terms. Do not automate or bypass the acceptance step.

FoundationalASSIST requires provider approval and is not required by this project. XES3G5M and EdNet provide the knowledge-tracing and recommendation data needed for development.

DAiSEE was acquired through its official form and is stored in `data/datasets/raw/engagement/daisee/`. It is research-only and must not be supplied to third parties.

## Institutional data

MSA lecture material, rubrics, submissions, student histories, and consented engagement data are not public benchmark data. Store de-identified institutional datasets separately under `data/institutional/`, restrict access, and never commit them to Git. Public benchmarks support development; proposal claims must be evaluated on permissioned, course-specific data.
