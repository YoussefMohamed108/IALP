// Opt-in isolated test server only. Does not modify the website database.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('C:/Users/yousu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const { expect } = require('C:/Users/yousu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/test');
const url = process.env.IALP_STUDY_TEST_URL;
if (url !== 'http://127.0.0.1:8896') throw new Error('Run only against the explicitly isolated study test server on port 8896.');
(async () => {
  const browser = await chromium.launch({headless: true, executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
  const context = await browser.newContext({viewport: {width: 1440, height: 1000}});
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    const login = await context.request.post(url + '/api/auth/login', {data: {email: 'teacher@ialp.local', password: 'Teacher123!'}});
    const teacher = {Authorization: 'Bearer ' + (await login.json()).token};
    const course = (await (await context.request.get(url + '/api/courses', {headers: teacher})).json())[0].id;
    const lectures = [];
    for (const name of ['Camera principles.txt', 'Homography principles.txt']) {
      const upload = await context.request.post(`${url}/api/courses/${course}/materials`, {headers: teacher, multipart: {
        file: {name, mimeType: 'text/plain', buffer: Buffer.from('A camera matrix projects three-dimensional world coordinates into image coordinates. Intrinsic parameters describe the camera focal length and principal point. Extrinsic parameters describe camera rotation and translation relative to the world. A homography maps corresponding points between two planes. Perspective projection divides the projected coordinates by depth.')},
      }});
      assert.equal(upload.status(), 201);
      lectures.push(await upload.json());
    }
    await context.request.post(`${url}/api/activities`, {headers: teacher, data: {
      course_id: course, kind: 'assignment', title: 'Study workflow test deadline', description: 'Controlled test activity',
      due_at: new Date(Date.now() + 86400000).toISOString(), is_published: true,
    }});
    await page.goto(url, {waitUntil: 'domcontentloaded'});
    await page.getByRole('button', {name: 'Student', exact: true}).click();
    await page.getByRole('button', {name: /Enter workspace/}).click();
    await expect(page.locator('#studyToday')).toContainText('Study workflow test deadline');
    await expect(page.locator('#calendarGrid')).toBeHidden();
    await page.getByRole('button', {name: /AI study support/}).first().click();
    await page.getByRole('button', {name: '+ New chat', exact: true}).click();
    await expect(page.getByRole('button', {name: '+ New chat', exact: true})).toBeEnabled();
    await page.getByText('Lecture context · choose what the AI uses', {exact: true}).click();
    for (const checkbox of await page.locator('[data-context-document]').all()) await checkbox.uncheck();
    await page.locator(`[data-context-document="${lectures[0].id}"]`).check();
    await page.getByRole('button', {name: 'Use selected lectures', exact: true}).click();
    await expect(page.locator('#assistantSavedContext')).toContainText('1 lecture(s) selected');
    const selected = await page.evaluate(async () => {
      const response = await fetch(`/api/assistant/context?course_id=${document.querySelector('#assistantCourse').value}&conversation_id=${state.assistantConversationId}`, {headers: authHeaders()});
      return (await response.json()).selected_document_ids;
    });
    assert.deepEqual(selected, [lectures[0].id]);
    await page.locator('#assistantFiles').setInputFiles([
      {name: 'draft1.txt', mimeType: 'text/plain', buffer: Buffer.from('Draft lecture one')},
      {name: 'draft2.txt', mimeType: 'text/plain', buffer: Buffer.from('Draft lecture two')},
    ]);
    await page.getByRole('button', {name: 'Remove draft1.txt', exact: true}).click();
    assert.equal(await page.locator('#assistantFiles').evaluate(input => input.files.length), 1);
    await page.locator('#assistantFiles').setInputFiles([]);
    await page.locator('#assistantLevel').selectOption('beginner');
    await expect(page.locator('#toast')).toContainText('Learning preferences saved');
    await page.evaluate(() => scrollTo(0, 0));
    await page.screenshot({path: path.join('output', 'study-experience-desktop.png'), fullPage: true});
    for (const width of [1024, 768, 390]) {
      await page.setViewportSize({width, height: 844});
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, 'Overflow at ' + width);
    }
    await page.evaluate(() => scrollTo(0, 0));
    await page.screenshot({path: path.join('output', 'study-experience-mobile.png'), fullPage: true});
    await page.getByRole('button', {name: 'Open menu', exact: true}).click();
    await page.locator('#mainNav [data-page="privacy"]').click();
    await expect(page.getByRole('heading', {name: 'Who can see what?'})).toBeVisible();
    await page.route('**/api/health', route => route.abort());
    await page.evaluate(() => checkBackendAvailability());
    await expect(page.locator('#backendAvailability')).toContainText('unreachable');
    await expect(page.locator('#assistantSend')).toBeDisabled();
    await page.unroute('**/api/health');
    await page.getByRole('button', {name: 'Check again', exact: true}).click();
    await expect(page.locator('#backendAvailability')).toContainText('connected');
    await page.setViewportSize({width: 1440, height: 1000});
    await page.locator('#mainNav [data-page="materials"]').click();
    await page.locator(`[data-study-material="${lectures[0].id}"][data-study-action="summary"]`).click();
    await expect(page.locator('#assistantCancel')).toBeVisible();
    await expect(page.locator('#assistantCancel')).toBeEnabled();
    await page.waitForFunction(() => Boolean(state.assistantTaskId && state.assistantConversationId));
    await expect(page.locator('#assistantSavedContext')).toContainText('1 lecture(s) selected');
    const taskId = await page.evaluate(() => state.assistantTaskId);
    const chatId = await page.evaluate(() => state.assistantConversationId);
    assert.ok(taskId && chatId);
    await page.locator('#mainNav [data-page="privacy"]').click();
    await expect(page.getByRole('heading', {name: 'Who can see what?'})).toBeVisible();
    await page.locator('#mainNav [data-page="tools"]').click();
    await page.locator('#assistantCancel').click();
    await expect(page.locator('#assistantMessages')).toContainText('Cancelled by you', {timeout: 60000});
    const cancelled = await page.evaluate(async ({taskId, chatId, course}) => {
      const [task, messages] = await Promise.all([
        fetch(`/api/web/tasks/${taskId}`, {headers: authHeaders()}).then(reply => reply.json()),
        fetch(`/api/assistant/messages?course_id=${course}&conversation_id=${chatId}`, {headers: authHeaders()}).then(reply => reply.json()),
      ]);
      return {status: task.status, count: messages.length};
    }, {taskId, chatId, course});
    assert.deepEqual(cancelled, {status: 'cancelled', count: 0});
    assert.deepEqual(errors, []);
    console.log('Study browser workflow passed: deadlines, lecture selection, attachments, preferences, privacy, offline recovery, responsive layout, direct lecture study, browse while waiting and real task cancellation.');
  } finally { await context.close(); await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
