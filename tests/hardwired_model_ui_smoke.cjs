const assert = require('node:assert/strict');
const { chromium } = require('C:/Users/yousu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');

(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
  try {
    const page = await browser.newPage();
    await page.goto(process.env.IALP_SMOKE_URL || 'http://127.0.0.1:8877');
    await page.getByRole('button', { name: 'Student', exact: true }).click();
    await page.getByRole('button', { name: /Enter workspace/ }).click();
    await page.getByRole('button', { name: 'AI model settings' }).click();
    await page.waitForFunction(() => document.querySelector('#llmProvider').value === 'ollama');
    await page.waitForFunction(() => document.querySelector('#llmSettingsStatus').textContent.startsWith('Fixed local model:'));
    assert.equal(await page.locator('#llmProvider').isDisabled(), true);
    assert.equal(await page.locator('#llmModel').isDisabled(), true);
    assert.equal(await page.locator('#saveLLMSettings').isDisabled(), true);
    assert.match(await page.locator('#llmSettingsStatus').textContent(), /fixed.*qwen3\.5:9b/i);
    process.stdout.write('Hardwired model settings UI passed\n');
  } finally { await browser.close(); }
})().catch((error) => { process.stderr.write(error.stack || String(error)); process.exit(1); });
