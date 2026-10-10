# Recent research supporting six core IALP features

Prepared: 27 September 2026.

## Selection and date requirement

The supervisor's wording is interpreted as papers published **within the last three years**, rather than papers at least three years old. The strict window is 27 September 2023–27 September 2026. All six selections below fall within that window and are published journal or conference research, rather than unreviewed preprints.

The proposed six features are quiz generation, automated grading, lecture summarization, personalized learning paths, dropout prediction, and engagement recognition. This is a recommended selection based on the project's assessment, learning support, personalization, and early-warning goals; it is not a supervisor-approved ranking. Tutoring, originality checking, and adaptive difficulty remain project features but are outside this six-paper shortlist. Personalized learning paths are treated as one feature; the selected paper does not separately validate our adaptive-difficulty implementation.

Sources were checked against publisher/proceedings pages. Where full text is restricted, the summary is based on the available abstract and publisher metadata; it is not a full methodological review. The papers support research directions, not claims that IALP reproduced their methods or achieved their results.

## 1. Automatic quiz generation

**Reference:** Mucciaccia, S. S., Meireles Paixão, T., Wall Mutz, F., Santos Badue, C., Ferreira de Souza, A., & Oliveira-Santos, T. (2025). *Automatic Multiple-Choice Question Generation and Evaluation Systems Based on LLM: A Study Case With University Resolutions.* Proceedings of the 31st International Conference on Computational Linguistics, 2246–2260.

**Publication:** January 2025, COLING; refereed conference paper.

**Research contribution:** Combines LLM prompting, question review, and automated evaluation to generate and assess MCQs from university regulations.

**Relevance to IALP:** Supports generating questions from uploaded source documents and checking answer options and question integrity before teacher review. Its domain is university regulations, so transfer to lecture content needs evaluation. It does not establish the performance of our Qwen model.

**Suggested project evaluation:** Teacher-rated relevance, answerability, correct answer, distractor quality, and duplicate rate.

**Access:** [Official record](https://aclanthology.org/2025.coling-main.154/) · [Free PDF](https://aclanthology.org/2025.coling-main.154.pdf).

## 2. Automated grading

**Reference:** Lee, S., Cai, Y., Meng, D., Wang, Z., & Wu, Y. (2024). *Unleashing Large Language Models’ Proficiency in Zero-shot Essay Scoring.* Findings of the Association for Computational Linguistics: EMNLP 2024, 181–198. DOI: 10.18653/v1/2024.findings-emnlp.10.

**Publication:** November 2024; refereed conference findings paper.

**Research contribution:** Multi Trait Specialization scores distinct writing traits through separate prompts and combines them. Evaluation uses TOEFL11 and ASAP and reports better quadratic weighted kappa than straightforward prompting.

**Relevance to IALP:** Supports rubric-based grading with criterion-level scores. The study covers essay scoring, not every assignment type, and does not validate Qwen3-4B. Teacher-scored local submissions remain necessary.

**Suggested project evaluation:** Agreement with teachers using quadratic weighted kappa and Pearson correlation, plus feedback correctness and consistency across repeat runs.

**Access:** [Official record](https://aclanthology.org/2024.findings-emnlp.10/) · [Free PDF](https://aclanthology.org/2024.findings-emnlp.10.pdf).

## 3. Lecture and slide summarization

**Reference:** Xie, T., Kuang, Y., Tang, Y., Liao, J., & Yang, Y. (2025). *Using LLM-supported lecture summarization system to improve knowledge recall and student satisfaction.* Expert Systems with Applications, 269, 126371. DOI: 10.1016/j.eswa.2024.126371.

**Publication:** April 2025 journal issue. The DOI contains 2024; use the 2025 journal citation.

**Research contribution:** Combines theme segmentation, LLM summaries, and consistency evaluation. An eight-week study with 46 undergraduates reports improved knowledge recall and satisfaction.

**Relevance to IALP:** Supports summarizing lecture materials by topic and checking consistency with the source. IALP's document-based summaries are not a reproduction of this theme-segmentation system.

**Suggested project evaluation:** Professor-rated factuality and coverage, unsupported claims, and student recall with versus without summaries.

**Access:** [Publisher page](https://www.sciencedirect.com/science/article/abs/pii/S095741742403238X) · [DOI](https://doi.org/10.1016/j.eswa.2024.126371). Full text may require university access.

## 4. Personalized learning path recommendation

**Reference:** Zhang, F., Feng, X., & Wang, Y. (2024). *Personalized process–type learning path recommendation based on process mining and deep knowledge tracing.* Knowledge-Based Systems, 303, 112431. DOI: 10.1016/j.knosys.2024.112431.

**Publication:** November 2024 journal issue.

**Research contribution:** Builds branching learning paths using process mining and deep knowledge tracing, adapting recommendations as a learner's knowledge state changes.

**Relevance to IALP:** Supports recommending resources based on mastery and prerequisites. Our current deterministic/collaborative recommendation and Rasch logic differ from the paper's learned approach; it offers a research basis and extension direction.

**Suggested project evaluation:** Knowledge gain, time to mastery, recommendation relevance, and a controlled comparison against a fixed learning sequence.

**Access:** [Publisher page](https://www.sciencedirect.com/science/article/pii/S0950705124010657) · [DOI](https://doi.org/10.1016/j.knosys.2024.112431). Full text may require university access.

## 5. Dropout risk prediction and early warning

**Reference:** Zhang, L., & Duan, S. (2026). *Artificial intelligence-driven early warning for online learner dropout: temporal explainability and theory-grounded intervention.* Scientific Reports. DOI: 10.1038/s41598-026-68508-4.

**Publication:** 26 August 2026. The checked publisher record describes an early, peer-reviewed accepted version with a permanent DOI; recheck final citation details before submission.

**Research contribution:** Uses 32,593 OULAD registrations, temporal features, six algorithms, and SHAP explanations. LightGBM reaches AUC 0.911 at day 120, but prospective analysis of still-enrolled learners gives AUC 0.72–0.75.

**Relevance to IALP:** Supports explainable advisor alerts and evaluation before dropout occurs. It uses LightGBM/OULAD, while our trained model uses XGBoost/UCI data; scores are not directly comparable.

**Suggested project evaluation:** Precision-recall, calibration, lead time, and temporal/course holdouts without future-data leakage.

**Access:** [Open-access publisher page](https://www.nature.com/articles/s41598-026-68508-4).

## 6. Student engagement recognition

**Reference:** Bei, Y., Guo, S., Gao, K., & Feng, Z. (2025). *Behavior capture guided engagement recognition.* Pattern Recognition, 164, 111534. DOI: 10.1016/j.patcog.2025.111534.

**Publication:** August 2025 journal issue.

**Research contribution:** Behavior Capture-guided Transformer models eye, head, and trunk regions over time and detects disengagement behaviors. The publisher abstract reports 64.51% accuracy on DAiSEE and 0.0602 MSE on EmotiW-EP.

**Relevance to IALP:** Directly matches our DAiSEE-based feature and offers a possible route beyond the current R3D-18 candidate. The reported accuracy is a reference result, not IALP's accuracy; compare preprocessing and evaluation protocols before benchmarking.

**Suggested project evaluation:** Official test-split accuracy, macro-F1, balanced accuracy, per-class recall, and robustness under different camera conditions.

**Access:** [Publisher page](https://www.sciencedirect.com/science/article/abs/pii/S0031320325001943) · [DOI](https://doi.org/10.1016/j.patcog.2025.111534). Full text may require university access.

## Suggested presentation to the supervisor

For each feature, present the problem, the selected paper's method, its evaluation, its relevance to IALP, and the difference between its method and ours. Use the references as related work and identify what IALP must still validate. Two papers have free ACL PDFs and the dropout paper is open access; the other three have publisher abstracts and may require library access for a complete review.
