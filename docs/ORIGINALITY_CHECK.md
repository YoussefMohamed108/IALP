# Originality and AI-content review module

The originality module is a teacher/admin screening tool. It compares a submission against uploaded reference documents and visible course materials, highlights the exact passages that require review, and optionally estimates whether the writing resembles the module's machine-generated training examples.

It does not search the public internet and it does not prove plagiarism or AI authorship. Quotations, templates, permitted collaboration, translated writing, editing tools, and shared course terminology can all create legitimate overlap. A teacher remains the final authority.

## Models and benchmark results

### Evidence matching

The matcher combines normalized seven-word shingles, character n-gram TF-IDF similarity, and `all-MiniLM-L6-v2` semantic embeddings. On 150 annotated English PAN-PC-11 passages paired with 150 rotated unrelated controls:

| Metric | Result |
|---|---:|
| Precision | 1.0000 |
| Recall | 0.7933 |
| F1 | 0.8848 |

The semantic model raised recall substantially for paraphrased passages while retaining perfect precision on this sample. This is candidate-source passage evaluation, not open-web retrieval.

### AI-text likelihood

The conservative classifier combines word and character TF-IDF features with logistic regression. HC3 and multiple M4 domains form the training set; HC3 Wiki-CSAI is the validation domain; M4 PeerRead is held out completely as the academic test domain.

| Held-out PeerRead metric | Result |
|---|---:|
| Precision | 0.9820 |
| Recall | 0.6297 |
| F1 | 0.7674 |
| ROC-AUC | 0.9758 |

The 0.66 review threshold was selected for at least 90% validation precision. Lower recall is intentional: uncertain cases remain inconclusive rather than being aggressively flagged. The training generators predate many current language models, so institutional validation and periodic drift evaluation are mandatory.

## App workflow

1. A teacher or admin opens **AI learning tools > Originality check**.
2. Choose a course.
3. Paste the submission text, then optionally attach comparison sources; or leave the text blank and upload the submission as the first file followed by reference files.
4. Visible course materials are included automatically as additional reference sources.
5. The report shows matched-text coverage, AI likelihood or an insufficient-length notice, source-specific evidence passages, and the model version.

Raw pasted submission text is not stored in the AI job record. The database stores its SHA-256 hash, character count, attachment metadata, and the generated review report. Uploaded files follow the existing authenticated attachment-storage policy.

## Training and evaluation

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-originality.txt
.\.venv\Scripts\python.exe scripts\train_ai_text_detector.py
.\.venv\Scripts\python.exe scripts\evaluate_pan_originality.py --samples 150 --device cuda
```

Artifacts are stored in `data/models/originality/` and excluded from Git. The independent FastAPI service runs on port 8015 and exposes `/health`, `/predict`, `/metadata`, and `/metrics`.
