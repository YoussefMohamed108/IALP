const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const script = fs.readFileSync('app/static/llm-settings.js', 'utf8');
const html = fs.readFileSync('app/static/index.html', 'utf8');

function controls(owner, enabled = false) {
  const elements = {};
  const $ = selector => elements[selector] ||= {
    value: selector === '#llmProvider' ? 'ollama' : '', hidden: true,
    disabled: false, textContent: '',
    classList: {toggle(name, hidden) { elements[selector].hidden = hidden; }},
  };
  const context = {$, geminiCanManage: owner, geminiEnabled: enabled, llmSettingsLocked: true};
  const start = script.indexOf('function updateLLMOptions()');
  const end = script.indexOf('async function refreshLLMModels', start);
  vm.createContext(context);
  vm.runInContext(script.slice(start, end), context);
  vm.runInContext('updateLLMOptions()', context);
  return {elements, context, $};
}

const tests = [
  ['Gemini models use discovery dropdowns instead of hand-typed model IDs', () => {
    assert.match(html, /<select id="geminiTextModel"/);
    assert.match(html, /<select id="geminiVisionModel"/);
    assert.match(script, /cloud-settings\/models/);
    assert.match(html, /id="refreshGeminiModels"/);
  }],
  ['owner has explicit Gemini key setup despite fixed local preset', () => {
    const { $, elements } = controls(true);
    assert.match(html, /id="configureGeminiBtn"[^>]*type="button"/);
    assert.equal($('#configureGeminiBtn').hidden, false);
    assert.equal(elements['#llmProvider'].disabled, false);
    assert.match($('#llmOwnerHint').textContent, /Configure Gemini API/);
  }],
  ['demo/non-owner sees why key settings are locked', () => {
    const { $ } = controls(false);
    assert.equal($('#configureGeminiBtn').hidden, true);
    assert.equal($('#llmProvider').disabled, true);
    assert.match($('#llmOwnerHint').textContent, /private owner.*demo Admin/i);
  }],
  ['owner can open Gemini key fields directly without saving or generating', () => {
    const { context, $ } = controls(true);
    const start = script.indexOf('$("#configureGeminiBtn").onclick =');
    assert.ok(start >= 0, 'explicit Gemini setup handler exists');
    const end = script.indexOf('\n};', start) + 3;
    vm.runInContext(script.slice(start, end), context);
    $('#configureGeminiBtn').onclick();
    assert.equal($('#llmProvider').value, 'gemini');
    assert.equal($('#geminiOptions').hidden, false);
    assert.equal($('#geminiAdminOptions').hidden, false);
    assert.equal($('#saveLLMSettings').disabled, false);
  }],
  ['owner can choose and save an installed local model while Gemini is active', () => {
    const { $ } = controls(true, true);
    assert.equal($('#llmProvider').disabled, false);
    assert.equal($('#llmModel').disabled, false);
    assert.equal($('#refreshLLMModels').disabled, false);
    assert.equal($('#saveLLMSettings').disabled, false);
    assert.match($('#llmOwnerHint').textContent, /key.*kept|key.*retain|preserv.*key/i);
  }],
  ['vision selection is independent of the text provider', () => {
    const {context, $} = controls(true, true);
    assert.match(html, /id="visionProvider"/);
    assert.match(html, /id="localVisionModel"/);
    $('#llmProvider').value = 'gemini';
    $('#visionProvider').value = 'ollama';
    vm.runInContext('updateLLMOptions()', context);
    assert.equal($('#localVisionOptions').hidden, false);
    assert.equal($('#geminiVisionOptions').hidden, true);
    assert.equal($('#localVisionModel').disabled, false);
    assert.equal($('#localVisionModel').required, true);
    assert.equal($('#visionProvider').disabled, false);
    $('#visionProvider').value = 'gemini';
    vm.runInContext('updateLLMOptions()', context);
    assert.equal($('#localVisionOptions').hidden, true);
    assert.equal($('#localVisionModel').required, false);
    assert.equal($('#geminiVisionOptions').hidden, false);
  }],
  ['non-owner cannot change the shared vision selection', () => {
    const {$} = controls(false, true);
    assert.equal($('#visionProvider').disabled, true);
    assert.equal($('#localVisionModel').disabled, true);
    assert.equal($('#refreshVisionModels').disabled, true);
  }],
];
let failures = 0;
for (const [name, test] of tests) {
  try { test(); console.log('PASS', name); }
  catch (error) { failures++; console.error('FAIL', name, error.message); }
}
if (failures) process.exitCode = 1;
