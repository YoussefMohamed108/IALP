const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const script = fs.readFileSync(path.join(root, 'app/static/tool-results.js'), 'utf8');
const css = fs.readFileSync(path.join(root, 'app/static/app.css'), 'utf8');
const escapeHtml = (value) => String(value ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
const label = (value) => String(value ?? '').replaceAll('_', ' ');
const render = new Function('escapeHtml', 'label', `${script}; return renderToolResult;`)(escapeHtml, label);

const summary = render('slide-summarizer', { summary: 'A grounded summary.', key_points: ['Point'], study_cards: [{ question: 'Q?', answer: 'A.' }], degraded: true }, 'degraded-baseline');
assert.match(summary, /Limited/);
assert.doesNotMatch(summary, />Complete</);
assert.match(summary, /<details[^>]*>\s*<summary>.*Study cards/);

const adaptive = render('adaptive-difficulty', { mastery_probability: 0.5, response_count: 0, ability_estimate: 0, standard_error: 1, notice: 'No responses' }, 'service');
assert.match(adaptive, /Not assessed/);
assert.doesNotMatch(adaptive, /50% mastery|<strong>50%<\/strong>/);

const originality = render('plagiarism-detector', { model_version: 'v1', reference_count: 0, matched_text_percent: 0, ai_likelihood: null, matches: [], notice: 'No references' }, 'service');
assert.match(originality, /No comparison sources/);
assert.doesNotMatch(originality, /<strong>0%<\/strong>/);

const unavailable = render('plagiarism-detector', { available: false, notice: 'Model unavailable' }, 'baseline');
assert.match(unavailable, /Unavailable/);
assert.doesNotMatch(unavailable, /<pre>/);

const partialQuiz = render('quiz-generator', { model_version: 'ollama:qwen3.5:9b', grounded: true, partial: true,
  notice: 'Only 1 of 2 requested questions passed lecture validation.',
  questions: [{ id: 'q1', type: 'mcq', bloom: 'remember', prompt: 'Where is the principal point?', options: ['A', 'B', 'C', 'D'], answer: 'A', rationale: 'Lecture supported.' }],
}, 'ollama');
assert.match(partialQuiz, /Limited/);
assert.match(partialQuiz, /Only 1 of 2 requested/);

const evidencedQuiz = render('quiz-generator', { grounded: true,
  questions: [{ type: 'mcq', bloom: 'remember', prompt: 'How many points?', options: ['Four', 'One', 'Two', 'Three'],
    answer: 'Four', rationale: 'The lecture states four correspondences.',
    evidence_excerpt: 'Get four point correspondences randomly.', source_refs: ['lecture.pptx'], source_sections: ['Slide 90'] }],
}, 'ollama');
assert.match(evidencedQuiz, /Lecture evidence:/);
assert.match(evidencedQuiz, /lecture.pptx · Slide 90/);

const evidencedSummary = render('slide-summarizer', { summary: 'Camera geometry.', key_points: ['The matrix maps coordinates.'],
  key_point_sources: [{point_index: 0, source_ref: 'lecture.pptx', source_section: 'Slide 12', evidence_excerpt: '<script>proof</script>'}],
  study_cards: [{front: 'What maps coordinates?', back: 'The matrix.', source_ref: 'lecture.pptx', source_section: 'Slide 12', evidence_excerpt: 'The matrix maps coordinates.'}],
}, 'ollama');
assert.match(evidencedSummary, /lecture.pptx · Slide 12/);
assert.match(evidencedSummary, /&lt;script&gt;proof&lt;\/script&gt;/);
assert.doesNotMatch(evidencedSummary, /<script>/);

assert.doesNotMatch(css, /\.result-content\s*\{[^}]*max-height:\s*380px/);
console.log('AI result UI checks passed');

// Generated MCQs are interactive practice: options are buttons tagged with the
// concept, question id and Bloom-based difficulty sent to adaptive difficulty.
const practice = render('quiz-generator', { title: 'Image stitching', model_version: 'llamacpp:qwen3-vl-8b', grounded: true,
  questions: [{ id: 'q7', type: 'mcq', bloom: 'apply', prompt: 'Which?', options: ['Wrong one', 'Right one'], answer: 'Right one', rationale: 'Because.', source_refs: ['L1'] }] }, 'ollama');
assert.match(practice, /data-practice-question="q7"/);
assert.match(practice, /data-practice-concept="Image stitching"/);
assert.match(practice, /data-practice-difficulty="0"/);
assert.match(practice, /data-practice-correct="0">Wrong one<\/button>/);
assert.match(practice, /data-practice-correct="1">Right one<\/button>/);
