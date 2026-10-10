const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const script = fs.readFileSync(path.join(__dirname, '../app/static/app.js'), 'utf8');
const escapeHtml = value => String(value ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const label = value => String(value).replaceAll('-', ' ');
function extract(name, next) {
  const start = script.indexOf(`function ${name}(`);
  assert(start >= 0, `${name} is missing`);
  return script.slice(start, script.indexOf(`\n${next}`, start));
}
const renderProgress = new Function('escapeHtml', 'label', 'renderToolResult',
  `${extract('renderChatProgress', 'function renderSavedLectureContext(')}; return renderChatProgress;`)(escapeHtml, label,
  (_tool, result) => `<p>${escapeHtml(result.summary)}</p>`);
const html = renderProgress({stage: 'generating', detail: '<img>reading', elapsed_seconds: 15,
  tools: {'quiz-generator': 'generating', 'slide-summarizer': 'completed'},
  outputs: [{tool: 'slide-summarizer', source: 'ollama', result: {summary: '<script>validated</script>'}}],
  raw_tokens: 'MUST NOT BE SHOWN'});
assert.match(html, /15s|15 s/);
assert.match(html, /quiz generator/);
assert.match(html, /&lt;script&gt;validated/);
assert.doesNotMatch(html, /<script>|<img>|MUST NOT BE SHOWN/);
const readingLabel = new Function(`${extract('lectureReadingLabel', 'function studyMaterialActions(')}; return lectureReadingLabel;`)();
const renderContext = new Function('escapeHtml', 'lectureReadingLabel',
  `${extract('renderSavedLectureContext', 'async function loadAssistantContext(')}; return renderSavedLectureContext;`)(escapeHtml, readingLabel);
assert.match(renderContext([{name: '<saved.pdf>'}], false), /&lt;saved.pdf&gt;/);
assert.match(renderContext([{name: 'saved.pdf'}], false), /No re-upload|no re-upload/);
assert.match(renderContext([{name: 'saved.pdf'}], true), /replace/);
assert.match(renderContext([], false), /No saved/);
console.log('Chat progress and saved-lecture UI checks passed');
