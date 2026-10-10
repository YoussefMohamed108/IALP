const assert = require('node:assert/strict');
const fs = require('node:fs');
const html = fs.readFileSync('app/static/index.html', 'utf8');
const script = fs.readFileSync('app/static/app.js', 'utf8');
const vm = require('node:vm');
const tests = [
  ['dashboard prioritizes deadlines over calendar', () => assert.ok(html.indexOf('id="studyToday"') < html.indexOf('id="calendarGrid"') && html.includes('id="studyToday"'))],
  ['language and level controls exist', () => { assert.match(html, /id="assistantLanguage"/); assert.match(html, /id="assistantLevel"/); }],
  ['cancel button is accessible', () => assert.match(html, /id="assistantCancel"[^>]*type="button"/)],
  ['backend availability is announced', () => assert.match(html, /id="backendAvailability"[^>]*role="status"/)],
  ['individual attachments can be removed', () => assert.match(script, /data-remove-attachment/)],
  ['partial quizzes have targeted retry', () => assert.match(script, /data-retry-quiz/)],
  ['course lectures have direct study actions', () => assert.match(script, /data-study-material/)],
];
let failures = 0;
for (const [name, test] of tests) { try { test(); console.log('PASS', name); } catch (error) { failures++; console.error('FAIL', name, error.message); } }
if (failures) process.exitCode = 1;
// Creating a first chat reloads the context panel. Preserve the user's selection
// before that reload, rather than capturing whichever checkboxes it renders.
(async () => {
  let selection = [17];
  let saved;
  const panel = {};
  const start = script.indexOf('$("#assistantSavedContext").onclick =');
  const end = script.indexOf('\n};', start) + 3;
  vm.runInNewContext(script.slice(start, end), {
    $: () => panel, $$: () => selection.map(id => ({dataset: {contextDocument: String(id)}})),
    state: {assistantBusy: false, assistantConversationId: null},
    createAssistantChat: async () => { selection = [99]; },
    api: async (url, options) => { saved = JSON.parse(options.body); },
    loadAssistantContext: async () => {}, toast: () => {},
  });
  await panel.onclick({target: {closest: selector => selector === '[data-save-lecture-context]' ? {} : null}});
  assert.deepEqual(saved.document_ids, [17]);
  console.log('PASS first-chat lecture choice survives context reload');
})().catch(error => { console.error('FAIL first-chat lecture selection:', error.message); process.exitCode = 1; });
