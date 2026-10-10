const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('C:/Users/yousu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');

const url = process.env.IALP_SMOKE_URL || 'http://127.0.0.1:8877';
const output = path.join(process.cwd(), 'build', 'screenshots', 'msa-portal');
fs.mkdirSync(output, { recursive: true });
const settlePage = async (page, selector) => {
  await page.locator(selector).waitFor();
  await page.locator(selector).evaluate((element) => Promise.all(element.getAnimations().map((animation) => animation.finished)));
};

(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  try {
    await page.goto(url);
    await page.getByRole('button', { name: 'Teacher' }).click();
    await page.getByRole('button', { name: /Enter workspace/ }).click();
    await settlePage(page, '#overviewPage.active');
    await page.locator('#startupBanner').evaluate((element) => { element.textContent = 'Preparing AI tools'; element.classList.remove('hidden'); });
    const statusLayout = await page.evaluate(() => ({ banner: document.querySelector('#startupBanner').getBoundingClientRect().bottom, navigation: document.querySelector('.sidebar').getBoundingClientRect().top }));
    if (statusLayout.navigation < statusLayout.banner) throw new Error('Startup status overlaps navigation');
    await page.locator('#startupBanner').evaluate((element) => element.classList.add('hidden'));
    await page.locator('[data-page="courses"]').click();
    await settlePage(page, '#coursesPage.active');
    if (await page.locator('#addCourseBtn').isVisible()) throw new Error('Lecturer can see unit creation');
    await page.getByRole('button', { name: /Open unit/ }).first().click();
    await settlePage(page, '#courseDetailPage.active');
    await page.screenshot({ path: path.join(output, 'lecturer-unit.png'), fullPage: true });
    await page.getByRole('button', { name: 'Participants' }).first().click();
    await settlePage(page, '#peoplePage.active');
    if (await page.locator('#addUserBtn').isVisible()) throw new Error('Lecturer can see account creation');
    await page.getByRole('button', { name: /Sign out/ }).click();

    await page.getByRole('button', { name: 'Student' }).click();
    await page.getByRole('button', { name: /Enter workspace/ }).click();
    await settlePage(page, '#overviewPage.active');
    await page.waitForFunction(() => document.querySelector('#welcomeHeading')?.textContent === 'Your learning dashboard');
    if (await page.locator('#metricGrid').getByText('My students').count()) throw new Error('Previous role metrics leaked into student dashboard');
    const currentMonth = await page.locator('#calendarMonthLabel').textContent();
    await page.getByRole('button', { name: 'Next month' }).click();
    if (await page.locator('#calendarMonthLabel').textContent() === currentMonth) throw new Error('Calendar did not advance');
    await page.screenshot({ path: path.join(output, 'student-dashboard.png'), fullPage: true });
    await page.locator('[data-page="tools"]').click();
    await settlePage(page, '#toolsPage.active');
    await page.locator('#assistantPrompt').fill('/');
    if (await page.locator('#assistantCommandMenu [data-chat-command]').count() !== 3) throw new Error('Chat slash menu did not show the three supported tools');
    await page.screenshot({ path: path.join(output, 'student-slash-menu.png'), fullPage: true });
    await page.locator('#assistantPrompt').press('ArrowDown');
    await page.locator('#assistantPrompt').press('Enter');
    if (await page.locator('#assistantPrompt').inputValue() !== '/summary ') throw new Error('Keyboard slash selection failed');
    await page.locator('#assistantPrompt').fill('/tu');
    await page.locator('#assistantCommandMenu [data-chat-command="/tutor"]').click();
    if (await page.locator('#assistantPrompt').inputValue() !== '/tutor ') throw new Error('Click slash selection failed');
    await page.locator('[data-page="courses"]').click();
    await settlePage(page, '#coursesPage.active');
    await page.getByLabel('Search courses').fill('no-such-course');
    await page.getByText('No courses match this view.').waitFor();
    await page.getByLabel('Search courses').fill('');
    await page.getByLabel('Course view').selectOption('list');
    if (!await page.locator('#courseGrid').evaluate((element) => element.classList.contains('list-view'))) throw new Error('List view did not activate');
    await page.getByLabel('Course view').selectOption('card');
    await page.getByLabel('Search courses').evaluate((element) => element.blur());
    await page.screenshot({ path: path.join(output, 'student-courses.png'), fullPage: true });
    await page.getByRole('button', { name: /Open unit/ }).first().click();
    await settlePage(page, '#courseDetailPage.active');
    await page.screenshot({ path: path.join(output, 'student-unit.png'), fullPage: true });
    await page.getByRole('button', { name: /Sign out/ }).click();

    await page.getByRole('button', { name: 'Admin' }).click();
    await page.getByRole('button', { name: /Enter workspace/ }).click();
    await settlePage(page, '#overviewPage.active');
    await page.locator('[data-page="courses"]').click();
    await page.locator('#addCourseBtn:visible').waitFor();
    await page.getByRole('button', { name: 'Site users' }).click();
    await page.locator('#addUserBtn:visible').waitFor();
    await page.screenshot({ path: path.join(output, 'admin-users.png'), fullPage: true });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByLabel('Open menu').click();
    await page.locator('.sidebar').evaluate((element) => Promise.all(element.getAnimations().map((animation) => animation.finished)));
    await page.screenshot({ path: path.join(output, 'mobile-navigation.png'), fullPage: true });
    process.stdout.write(JSON.stringify({ ok: true, output }));
  } finally {
    await browser.close();
  }
})().catch((error) => { process.stderr.write(error.stack || String(error)); process.exit(1); });
