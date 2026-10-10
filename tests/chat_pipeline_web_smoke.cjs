// Opt-in deployed UI check. Uses the explicitly enabled testing admin preset.
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('C:/Users/yousu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const {expect} = require('C:/Users/yousu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/test');
const url = process.env.IALP_SMOKE_URL;
if (!url) throw new Error('Set IALP_SMOKE_URL explicitly; this test submits one real summary/quiz request.');
const output = path.join(process.cwd(), 'output/chat-pipeline-ui');
fs.mkdirSync(output, {recursive: true});
(async () => {
  const browser = await chromium.launch({headless: true, executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
  const context = await browser.newContext({viewport: {width: 1440, height: 1100}});
  const page = await context.newPage();
  const report = {url, polls: [], errors: []};
  page.on('pageerror', error => report.errors.push(error.message));
  page.on('response', async response => {
    if (!/\/api\/web\/tasks\/[a-f0-9]+$/.test(response.url()) || !response.ok()) return;
    const task = await response.json().catch(() => ({}));
    report.polls.push({status: task.status, progress: task.progress});
    if (task.status === 'completed') report.result = task.result;
  });
  try {
    await page.goto(url, {waitUntil: 'domcontentloaded', timeout: 60000});
    await page.getByRole('button', {name: 'Admin', exact: true}).click();
    await page.getByRole('button', {name: /Enter workspace/}).click();
    await page.getByRole('button', {name: /AI study support/}).click();
    const lectures = page.getByText('Lecture context · reuse saved material', {exact: true});
    await expect(lectures).toBeVisible({timeout: 10000});
    if (process.env.IALP_UI_LAYOUT_ONLY === '1') return;
    await page.getByRole('combobox', {name: 'Chat course', exact: true}).selectOption({label: 'CV-VALIDATION · Computer Vision — Deployment Check'});
    await expect(page.getByText('Saved course lectures · no re-upload needed', {exact: true})).toBeVisible();
    const saved = page.locator('#assistantSavedContext');
    await expect(saved.getByRole('listitem')).toHaveCount(3);
    await page.getByRole('textbox', {name: 'Your message', exact: true}).fill('summarize the lectures and generate 10 MCQs');
    const started = Date.now();
    await page.getByRole('button', {name: /Send/}).click();
    await expect(page.getByRole('status').filter({hasText: /Results appear as each tool finishes/})).toBeVisible();
    await page.screenshot({path: path.join(output, 'progress.png'), fullPage: true});
    await expect(page.getByRole('button', {name: /Send/})).toBeEnabled({timeout: 180000});
    report.elapsed_seconds = (Date.now()-started)/1000;
    const latest = page.getByRole('log', {name: 'Conversation'}).getByRole('article')
      .filter({has: page.getByText('IALP', {exact: true})}).last();
    await expect(latest.getByRole('heading', {name: 'Slide Summarizer', exact: true})).toBeVisible();
    await expect(latest.getByRole('heading', {name: 'Quiz Generator', exact: true})).toBeVisible();
    if (report.result?.result?.outputs?.find(item=>item.tool==='quiz-generator')?.result?.questions?.length !== 10) throw new Error('Expected ten validated MCQs');
    if (!report.polls.some(item=>item.status==='running' && item.progress?.outputs?.length===1)) throw new Error('No intermediate single-tool completion observed');
    if (report.errors.length) throw new Error('Browser errors: '+report.errors.join('; '));
    await page.screenshot({path: path.join(output, 'completed-desktop.png'), fullPage: true});
    await page.setViewportSize({width: 390, height: 844});
    await page.screenshot({path: path.join(output, 'completed-mobile.png'), fullPage: true});
    console.log('Live chat: saved lectures, tool-by-tool progress, summary + ten MCQs verified', report.elapsed_seconds);
  } finally {
    await page.setViewportSize({width: 1440, height: 1100}).catch(()=>{});
    await page.getByRole('button', {name: /Sign out/}).click({timeout: 3000}).catch(()=>{});
    fs.writeFileSync(path.join(output, 'report.json'), JSON.stringify(report,null,2));
    await context.close();
    await browser.close();
  }
})().catch(error=>{console.error(error); process.exitCode=1;});
