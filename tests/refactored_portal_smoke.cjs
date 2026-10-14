/* Opt-in real browser smoke against an isolated local test server.
 * Never invokes a live model or modifies the user's database/settings.
 */
const assert = require('node:assert/strict');
const path = require('node:path');
const {chromium} = require(process.env.IALP_PLAYWRIGHT_PATH || 'playwright');
const baseURL = process.env.IALP_SMOKE_URL || 'http://127.0.0.1:8877';

(async () => {
  const browser = await chromium.launch({headless: true,
    ...(process.env.IALP_BROWSER_EXECUTABLE ? {executablePath: process.env.IALP_BROWSER_EXECUTABLE} : {})});
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
    const errors = [], missing = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('response', response => {
      if (response.url().includes('/static/') && response.status() >= 400) missing.push(response.url());
    });
    await page.route('**/api/llm/cloud-settings', route => route.fulfill({json: {
      can_manage: true, personal_mode: true, enabled: false, key_configured: false,
      text_model: 'gemini-fixture', vision_model: 'gemini-fixture',
      vision_provider: 'off', local_vision_model: '',
    }}));
    await page.route('**/api/llm/settings', route => route.fulfill({json: {provider: 'ollama', model: 'fixture:latest', locked: false}}));
    await page.route('**/api/llm/models', route => route.fulfill({json: {models: ['fixture:latest']}}));
    await page.goto(baseURL);
    await page.locator('[data-demo="student"]').click();
    await page.locator('#loginForm button[type="submit"]').click();
    await page.locator('#appView').waitFor({state: 'visible'});
    await page.locator('.nav-item[data-page="courses"]').click();
    await page.locator('.course-card').first().waitFor();
    await page.locator('.nav-item[data-page="tools"]').click();
    await page.locator('#assistantPrompt').fill('/summary Explain the lecture');
    await page.locator('#llmSettingsBtn').click();
    await page.waitForFunction(() => document.querySelector('#llmModel').value === 'fixture:latest');
    assert.equal(await page.locator('#llmProvider').inputValue(), 'ollama');
    await page.locator('#configureGeminiBtn').click();
    assert.equal(await page.locator('#llmProvider').inputValue(), 'gemini');
    assert.equal(await page.locator('#geminiApiKey').isVisible(), true);
    await page.locator('#llmSettingsDialog [data-close-dialog]').click();
    await page.locator('#llmSettingsDialog').waitFor({state: 'hidden'});
    const rendered = await page.evaluate(() => renderToolResult('quiz-generator', {
      model_version: 'fixture', grounded: true, questions: [{id:'q1', type:'mcq', bloom:'remember',
        prompt:'Which mapping is taught?', options:['World to camera','Camera to world','Image to image','Pixel to sensor'],
        answer:'World to camera', rationale:'Supported by this synthetic fixture.',
        source_refs:['Fixture lecture'], source_sections:['Slide 1'], evidence_excerpt:'World to camera.'}],
    }, 'fixture'));
    assert.ok(rendered.includes('Which mapping is taught?'));
    assert.ok(rendered.includes('Lecture evidence:'));
    assert.deepEqual(errors, []);
    assert.deepEqual(missing, []);
    if (process.env.IALP_SCREENSHOT_DIR) {
      await page.screenshot({path: path.join(process.env.IALP_SCREENSHOT_DIR, 'refactored-desktop.png'), fullPage: true});
      await page.setViewportSize({width: 390, height: 844});
      await page.screenshot({path: path.join(process.env.IALP_SCREENSHOT_DIR, 'refactored-mobile.png'), fullPage: true});
    }
    console.log('Real browser smoke passed: login, courses, chat, model dialog and result rendering; no JS/static asset errors.');
  } finally { await browser.close(); }
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
