// Explicit opt-in: browse the authorized demo site, never execute AI jobs.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('C:/Users/yousu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const {expect} = require('C:/Users/yousu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/test');
const url = process.env.IALP_SMOKE_URL;
if (!url) throw new Error('Set IALP_SMOKE_URL explicitly. This checks layout and dialog opening only.');
const output = path.join(process.cwd(), 'output/specialized-tools-ui');
fs.mkdirSync(output, {recursive:true});
(async () => {
  const browser = await chromium.launch({headless:true, executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
  const context = await browser.newContext({viewport:{width:1440,height:1000}});
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error=>errors.push(error.message));
  try {
    await page.goto(url, {waitUntil:'domcontentloaded',timeout:60000});
    await page.getByRole('button', {name:'Admin',exact:true}).click();
    await page.getByRole('button', {name:/Enter workspace/}).click();
    await page.locator('#mainNav [data-page="tools"]').click();
    const tool = page.getByRole('article').filter({has:page.getByRole('heading',{name:'Automated grader',exact:true})});
    await expect(tool).toBeVisible();
    const chat = page.getByRole('region', {name:'Academic assistant chat'});
    const toolBox = await tool.boundingBox(), chatBox = await chat.boundingBox();
    assert.ok(toolBox.x >= chatBox.x + chatBox.width, 'Specialized tools must sit beside the chat, not underneath it');
    assert.ok(toolBox.y < 450, 'Specialized tools should be reachable without scrolling to the chat bottom');
    await tool.getByRole('button',{name:/Open tool/}).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await page.getByRole('dialog').getByRole('button',{name:/Close/}).first().click();
    await expect(page.getByRole('dialog')).toBeHidden();
    await page.screenshot({path:path.join(output,'desktop.png'),fullPage:true});
    for (const width of [1024,768,390]) {
      await page.setViewportSize({width,height:844});
      const toggle = page.getByRole('button',{name:'Show specialized tools',exact:true});
      await expect(toggle).toBeVisible();
      await expect(toggle).toHaveAttribute('aria-expanded','false');
      await expect(tool).toBeHidden();
      await toggle.focus();
      await page.keyboard.press('Enter');
      await expect(tool).toBeVisible();
      await expect(page.getByRole('button',{name:'Hide specialized tools',exact:true})).toHaveAttribute('aria-expanded','true');
      const mobileTool = await tool.boundingBox(), mobileChat = await chat.boundingBox();
      assert.ok(mobileTool.y < mobileChat.y, 'Collapsed tools panel should be above the chat on narrow screens');
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth > innerWidth),false,'Horizontal overflow at '+width);
      await page.screenshot({path:path.join(output,`width-${width}.png`),fullPage:true});
      await page.getByRole('button',{name:'Hide specialized tools',exact:true}).click();
      await expect(tool).toBeHidden();
    }
    await page.setViewportSize({width:1440,height:1000});
    await expect(tool).toBeVisible();
    await expect(page.getByRole('button',{name:'Hide specialized tools',exact:true})).toBeHidden();
    assert.deepEqual(errors,[]);
    console.log('Specialized tools: desktop right rail, narrow-screen keyboard toggle, dialog opening and no overflow passed.');
  } finally {
    await page.getByRole('button',{name:/Sign out/}).click({timeout:3000}).catch(()=>{});
    await context.close(); await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
