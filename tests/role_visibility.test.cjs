const assert = require('node:assert/strict');
const test = require('node:test');
const { canOpenPage, pageLabel } = require('../app/static/roles.js');

const users = {
  student: { role: 'student', can_advise: false },
  teacher: { role: 'teacher', can_advise: false },
  advisingTeacher: { role: 'teacher', can_advise: true },
  advisor: { role: 'advisor', can_advise: true },
  admin: { role: 'admin', can_advise: false },
};
const pages = ['overview', 'courses', 'coursework', 'materials', 'tools', 'people', 'analytics', 'advisees', 'audit', 'privacy'];
const visible = (user) => pages.filter((page) => canOpenPage(page, user));

test('each role sees only its own pages', () => {
  assert.deepEqual(visible(users.student), ['overview', 'courses', 'coursework', 'materials', 'tools', 'privacy']);
  assert.deepEqual(visible(users.teacher), ['overview', 'courses', 'coursework', 'materials', 'tools', 'people', 'analytics', 'privacy']);
  assert.deepEqual(visible(users.advisingTeacher), ['overview', 'courses', 'coursework', 'materials', 'tools', 'people', 'analytics', 'advisees', 'privacy']);
  assert.deepEqual(visible(users.advisor), ['overview', 'advisees', 'privacy']);
  assert.deepEqual(visible(users.admin), ['overview', 'courses', 'people', 'analytics', 'audit', 'privacy']);
});

test('unknown pages and signed-out visitors are refused', () => {
  assert.equal(canOpenPage('nonsense', users.admin), false);
  assert.equal(canOpenPage('overview', null), false);
});

test('pages use each role\'s vocabulary', () => {
  assert.equal(pageLabel('tools', users.student), 'Study assistant');
  assert.equal(pageLabel('tools', users.teacher), 'Teaching assistant');
  assert.equal(pageLabel('people', users.admin), 'Users');
  assert.equal(pageLabel('courses', users.teacher), 'My units');
});
