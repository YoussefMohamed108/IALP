const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const context = {};
vm.createContext(context);
vm.runInContext(fs.readFileSync(require('node:path').join(__dirname, '../app/static/chat-output.js'), 'utf8'), context);
const message = {content: 'Ready', result: {outputs: [
  {tool: 'slide-summarizer', result: {summary: 'Camera geometry.', key_points: ['The matrix projects coordinates.'], study_cards: [{front: 'What projects?', back: 'The matrix.'}]}},
  {tool: 'quiz-generator', result: {questions: [{prompt: 'How many?', options: ['Four', 'One'], answer: 'Four', rationale: 'Four correspondences.', source_refs: ['lecture.pptx'], evidence_excerpt: 'Use four points.'}], notice: '1 of 2 validated.'}}
]}};
const output = context.formatChatOutput(message);
for (const part of ['Camera geometry.', 'The matrix projects', 'What projects?', 'How many?', 'A. Four', 'Answer: Four', 'Four correspondences.', 'lecture.pptx', 'Use four points.', '1 of 2 validated.']) assert.ok(output.includes(part), part);
assert.ok(!output.includes('[object Object]'));
assert.equal(context.formatChatOutput({content:'<script>plain text</script>'}), '<script>plain text</script>');
console.log('Complete chat output copy checks passed');
