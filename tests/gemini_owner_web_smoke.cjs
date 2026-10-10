// Read-only UI smoke: never saves a key, changes providers or calls Google.
const fs = require('node:fs');
const { chromium, expect } = require('C:/Users/yousu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/test');

(async () => {
  if (!process.env.IALP_SMOKE_URL) throw new Error('Set IALP_SMOKE_URL to the website being tested.');
  const owner = JSON.parse(fs.readFileSync('deployment/private/owner-login.json', 'utf8'));
  const browser = await chromium.launch({ headless: true, executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
  try {
    for (const privateOwner of [true, false]) {
      const context = await browser.newContext({baseURL: process.env.IALP_SMOKE_URL});
      try {
        const page = await context.newPage();
        await page.goto('/');
        await page.getByLabel('Local username or email', {exact: true}).fill(privateOwner ? owner.email : 'admin@ialp.local');
        await page.getByLabel('Password', {exact: true}).fill(privateOwner ? owner.password : 'Admin123!');
        await page.getByRole('button', {name: /Enter workspace/}).click();
        await page.getByRole('button', {name: 'AI model settings', exact: true}).click();
        const setup = page.getByRole('button', {name: 'Configure Gemini API', exact: true});
        if (privateOwner) {
          await expect(setup).toBeVisible();
          const provider = page.getByRole('combobox', {name: /^Provider/});
          await expect(provider).toBeEnabled();
          await provider.selectOption('ollama');
          await expect(page.locator('#llmModel')).toBeEnabled();
          await expect(page.locator('#llmModel option')).not.toHaveCount(0);
          await expect(page.locator('#saveLLMSettings')).toBeEnabled();
          await expect(page.locator('#llmOwnerHint')).toHaveText(/key is kept encrypted/);
          console.log('PASS owner can select installed Ollama models without saving');
          await setup.click();
          await expect(page.getByLabel('Replace Gemini API key', {exact: true})).toBeVisible();
          await expect(page.getByLabel('Replace Gemini API key', {exact: true})).toBeEditable();
          await expect(page.getByRole('button', {name: 'Save Gemini for all accounts', exact: true})).toBeEnabled();
          console.log('PASS owner can switch back to Gemini key setup without saving');
        } else {
          await expect(page.locator('#llmOwnerHint')).toHaveText(/private owner.*demo Admin/i);
          await expect(setup).toBeHidden();
          await expect(page.getByRole('combobox', {name: /^Provider/})).toBeDisabled();
          console.log('PASS demo Admin remains locked with an explanatory message');
        }
      } finally { await context.close(); }
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
