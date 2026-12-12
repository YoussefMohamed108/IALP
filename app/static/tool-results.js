/* Safe AI-result presentation shared by chat and specialized tools.
 * Depends only on ui-utils.js; never inserts raw model-generated HTML.
 */
function renderToolResult(slug, result, source) {
  if (result.presentation_original) {
    const translated = {...result};
    delete translated.presentation_original;
    return `<p class="result-note">${escapeHtml(result.presentation_notice || "Translated presentation; original lecture evidence is unchanged.")}</p><div ${result.presentation_language === "Arabic" ? 'lang="ar" dir="rtl"' : 'dir="auto"'}>${renderToolResult(slug, translated, source)}</div><details class="result-original"><summary>Original grounded English response</summary>${renderToolResult(slug, result.presentation_original, source)}</details>`;
  }
  const modelLabel = result.llm_model || result.model_version;
  const names = {"quiz-generator": "Quiz", "slide-summarizer": "Lecture summary", "automated-grader": "Answer review", "plagiarism-detector": "Originality screening", "path-recommender": "Learning path", "tutoring-chatbot": "Course answer", "adaptive-difficulty": "Practice adjustment", "engagement-detector": "Engagement reflection"};
  const unavailable = result.available === false;
  const limited = result.degraded || result.partial || String(source).startsWith("degraded") || result.grounded === false || (slug === "plagiarism-detector" && !result.reference_count) || (slug === "adaptive-difficulty" && !result.response_count) || (slug === "path-recommender" && !(result.recommendations || []).length);
  const status = unavailable ? "Unavailable" : limited ? "Limited" : result.requires_teacher_review ? "Review" : "Ready";
  const heading = `<div class="result-heading"><div><span>${escapeHtml(names[slug] || "AI result")}</span><small>${escapeHtml(modelLabel || source || "Local service")}</small></div><strong class="result-status result-status-${status.toLowerCase()}">${status}</strong></div>`;
  const note = (message) => message ? `<p class="result-warning">${escapeHtml(message)}</p>` : "";
  if (unavailable) return `${heading}<div class="result-content">${note(result.notice || "This model is unavailable. No result was produced.")}</div>`;
  if (slug === "quiz-generator" && Array.isArray(result.questions)) {
    const notice = note(result.notice);
    // Answering a question records it with the adaptive-difficulty model, which
    // updates mastery for the learning path and the advising dashboard.
    const difficulty = {remember: -1, understand: -0.5, apply: 0, analyze: 0.5, evaluate: 1, create: 1.5};
    const concept = String(result.title || "Course foundations").slice(0, 160);
    const isCorrect = (question, option, position) => {
      const answer = String(question.answer || "").trim();
      return option.trim() === answer || answer.toUpperCase() === String.fromCharCode(65 + position);
    };
    const questions = result.questions.map((question, index) => {
      const options = Array.isArray(question.options) && question.options.length
        ? `<ol class="result-options practice-options" type="A" data-practice-question="${escapeHtml(question.id || `q${index + 1}`)}" data-practice-concept="${escapeHtml(concept)}" data-practice-difficulty="${difficulty[question.bloom] ?? 0}">${question.options.map((option, position) => `<li><button type="button" class="practice-option" data-practice-correct="${isCorrect(question, String(option), position) ? "1" : "0"}">${escapeHtml(option)}</button></li>`).join("")}</ol><p class="practice-feedback result-muted" aria-live="polite">Choose an answer to check it.</p>`
        : "";
      const evidence = question.evidence_excerpt ? `<p><strong>Lecture evidence:</strong> ${escapeHtml(question.evidence_excerpt)}</p>` : "";
      const references = [...(question.source_refs || []), ...(question.source_sections || [])];
      const citation = references.length ? `<p class="result-muted">Source: ${escapeHtml(references.join(" · "))}</p>` : "";
      return `<article class="result-item"><div class="result-labels"><span>Question ${index + 1}</span><small>${escapeHtml(label(question.type || "question"))} · ${escapeHtml(label(question.bloom || "general"))}</small></div><h4>${escapeHtml(question.prompt || question.question)}</h4>${citation}${options}<details><summary>Show answer and rationale</summary><p><strong>Answer:</strong> ${escapeHtml(question.answer)}</p><p>${escapeHtml(question.rationale)}</p>${evidence}</details></article>`;
    }).join("");
    return `${heading}<div class="result-content">${notice}<p class="result-intro">${result.questions.length}${result.requested_count ? ` of ${result.requested_count}` : ""} question${result.questions.length === 1 ? "" : "s"} generated${result.grounded === false ? " without lecture evidence" : " from the available material"}. Review the answer, explanation and lecture evidence for each question.</p>${questions || '<p class="muted">No grounded questions could be generated. Attach relevant lecture material and retry.</p>'}</div>`;
  }
  if (slug === "slide-summarizer") {
    const sourceEvidence = (citation) => citation?.evidence_excerpt
      ? `<details><summary>Lecture evidence</summary><p>${escapeHtml(citation.evidence_excerpt)}</p><p class="result-muted">Source: ${escapeHtml([citation.source_ref, citation.source_section].filter(Boolean).join(" · "))}</p></details>` : "";
    const points = Array.isArray(result.key_points) ? `<ul>${result.key_points.map((point, index) => `<li>${escapeHtml(point)}${sourceEvidence((result.key_point_sources || []).find((citation) => citation.point_index === index))}</li>`).join("")}</ul>` : "";
    const cards = Array.isArray(result.study_cards) ? result.study_cards.map((card) => `<article class="result-item"><h4>${escapeHtml(card.question || card.front)}</h4><p>${escapeHtml(card.answer || card.back)}</p>${sourceEvidence(card)}</article>`).join("") : "";
    const sources = (result.sources || []).length ? `<p class="result-source-summary"><strong>Lectures used:</strong> ${escapeHtml(result.sources.join(" · "))}. Expand key-point evidence to check the supporting passage.</p>` : "";
    return `${heading}<div class="result-content">${note(result.notice)}<section class="result-primary"><h4>Summary</h4><p>${escapeHtml(result.summary || "No reliable summary was produced.")}</p></section>${sources}${points ? `<section class="result-secondary"><h4>Key points</h4>${points}</section>` : ""}${cards ? `<details class="result-expand"><summary>Study cards (${result.study_cards.length})</summary><div class="result-expand-body">${cards}</div></details>` : ""}</div>`;
  }
  if (slug === "automated-grader") {
    const rubric = Array.isArray(result.rubric_results) ? result.rubric_results.map((item) => `<article class="result-item"><div class="result-labels"><span>${escapeHtml(item.name || item.criterion)}</span><small>${escapeHtml(item.awarded_points)} / ${escapeHtml(item.max_points)}</small></div><p>${escapeHtml(item.feedback || item.evidence)}</p></article>`).join("") : "";
    return `${heading}<div class="result-content"><p class="review-notice">AI pre-score only. A teacher must verify the answer against the rubric before publishing a grade.</p><div class="grade-score"><strong>${escapeHtml(result.score)}</strong><span>/ ${escapeHtml(result.max_score)} proposed points</span></div><p>${escapeHtml(result.feedback)}</p>${rubric ? `<details class="result-expand"><summary>Rubric evidence (${result.rubric_results.length})</summary><div class="result-expand-body">${rubric}</div></details>` : ""}</div>`;
  }
  if (slug === "plagiarism-detector" && result.model_version) {
    const aiValue = result.ai_likelihood === null || result.ai_likelihood === undefined ? "Not assessed" : `${Math.round(result.ai_likelihood * 100)}%`;
    const matches = Array.isArray(result.matches) ? result.matches.map((match) => `<article class="result-item originality-match"><div class="result-labels"><span>${escapeHtml(match.source_name)}</span><small>${Math.round(match.similarity * 100)}% · ${escapeHtml(label(match.method))}</small></div><p><strong>Submission:</strong> ${escapeHtml(match.submission_excerpt)}</p><p><strong>Source:</strong> ${escapeHtml(match.source_excerpt)}</p></article>`).join("") : "";
    const hasSources = Number(result.reference_count) > 0;
    return `${heading}<div class="result-content">${!hasSources ? note("No comparison sources were available. Similarity cannot be assessed; add reference documents.") : ""}<div class="originality-metrics"><article><small>Matched against sources</small><strong>${hasSources ? `${escapeHtml(result.matched_text_percent)}%` : "Not assessed"}</strong></article><article><small>AI writing signal</small><strong>${escapeHtml(aiValue)}</strong></article><article><small>Sources checked</small><strong>${escapeHtml(result.reference_count)}</strong></article></div><p class="review-notice">Screening evidence only, not proof of plagiarism or AI authorship. Teacher review is required.</p>${result.notice ? `<p class="result-muted">${escapeHtml(result.notice)}</p>` : ""}${matches ? `<details class="result-expand"><summary>Matched passages (${result.matches.length})</summary><div class="result-expand-body">${matches}</div></details>` : hasSources ? '<p class="muted">No strong passage matches were found in the available references.</p>' : ""}</div>`;
  }
  if (slug === "path-recommender") {
    const items = (result.recommendations || []).map((item) => `<article class="result-item"><div class="result-labels"><span>#${item.rank} ${escapeHtml(item.concept)}</span><small>${Math.round(item.current_mastery * 100)}% mastery · ${item.estimated_minutes} min</small></div><p>${escapeHtml(item.rationale)}</p></article>`).join("");
    return `${heading}<div class="result-content">${note(result.notice)}${items || '<p>No course concepts or learning evidence are available yet. Upload lecture material and complete a practice activity first.</p>'}</div>`;
  }
  if (slug === "tutoring-chatbot") {
    const hints = (result.hints || []).map((hint) => `<li>${escapeHtml(hint)}</li>`).join("");
    const passages = (result.retrieved_passages || []).map((passage) => `<article class="result-item"><strong>${escapeHtml(passage.source_name)}</strong><p>${escapeHtml(passage.excerpt)}</p></article>`).join("");
    return `${heading}<div class="result-content">${result.grounded === false ? note("No supporting course passage was found. This is not a verified answer.") : ""}<section class="result-primary"><h4>${result.grounded === false ? "Response" : "Course-supported response"}</h4><p>${escapeHtml(result.answer)}</p></section>${hints ? `<details class="result-expand"><summary>Study hints</summary><ul>${hints}</ul></details>` : ""}${result.follow_up_question ? `<p class="result-next"><strong>Try next:</strong> ${escapeHtml(result.follow_up_question)}</p>` : ""}${passages ? `<details class="result-expand"><summary>Lecture evidence (${result.retrieved_passages.length})</summary><div class="result-expand-body">${passages}</div></details>` : ""}${result.notice ? `<p class="result-muted">${escapeHtml(result.notice)}</p>` : ""}</div>`;
  }
  if (slug === "adaptive-difficulty") {
    const next = result.next_item ? `<article class="result-item"><h4>Next activity</h4><p>${escapeHtml(result.next_item.prompt || result.next_item.item_id)}</p><small>Rasch difficulty ${Number(result.next_item.difficulty).toFixed(2)} · expected success ${Math.round(result.expected_success_probability * 100)}%</small></article>` : "";
    const assessed = Number(result.response_count) > 0;
    return `${heading}<div class="result-content">${!assessed ? note("Not assessed yet. Complete a published practice activity to estimate mastery.") : ""}<div class="originality-metrics"><article><small>Mastery estimate</small><strong>${assessed ? `${Math.round(result.mastery_probability * 100)}%` : "Not assessed"}</strong></article><article><small>Responses</small><strong>${escapeHtml(result.response_count || 0)}</strong></article><article><small>Next activity</small><strong>${result.next_item ? "Available" : "Not available"}</strong></article></div>${next}${result.notice ? `<p class="result-muted">${escapeHtml(result.notice)}</p>` : ""}</div>`;
  }
  if (slug === "engagement-detector") {
    return `${heading}<div class="result-content"><p class="review-notice">A study-session reflection, not a diagnosis or a measure of ability.</p><div class="originality-metrics"><article><small>Observed engagement</small><strong>${Math.round(result.engagement_index * 100)}%</strong></article><article><small>Signal</small><strong>${escapeHtml(label(result.status))}</strong></article><article><small>Confidence</small><strong>${Math.round(result.confidence * 100)}%</strong></article></div>${result.notice ? `<p class="result-muted">${escapeHtml(result.notice)}</p>` : ""}<details class="result-expand"><summary>How this was estimated</summary><p>Signals: ${escapeHtml((result.signals_used || []).join(", ") || "none")} · image retained: no</p></details></div>`;
  }
  return `${heading}<div class="result-content">${note(result.notice || "This result is not available in a readable format. Please try again or contact the course administrator.")}</div>`;
}
