const path = require("path");
const fs = require("fs");
const { chromium } = require("C:/Users/yousu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright");

const baseURL = process.env.IALP_SMOKE_URL || "http://127.0.0.1:8877";
const screenshotDir = process.env.IALP_SCREENSHOT_DIR || path.join(process.cwd(), "build", "screenshots");
fs.mkdirSync(screenshotDir, { recursive: true });
const waitForAnimations = (locator) => locator.evaluate((element) => Promise.all(element.getAnimations().map((animation) => animation.finished)));

(async () => {
  const browser = await chromium.launch({
    headless: true,
    executablePath: "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  try {
    await page.goto(baseURL);
    await page.getByRole("button", { name: "Teacher" }).click();
    await page.getByRole("button", { name: /Enter workspace/ }).click();
    await page.getByRole("heading", { name: "Dashboard" }).waitFor();

    await page.getByRole("button", { name: /AI study support/ }).click();
    await page.getByLabel("Your message").fill("Summarize this lecture and make 5 MCQs based on it");
    await page.locator("#assistantFiles").setInputFiles("C:/Users/yousu/Downloads/MSA/CV/Lectures-20260926/CV Lecture 09_cameras2_slides-2.pptx");
    await page.locator("#assistantSend").click();
    await page.locator(".assistant-combined-output", { hasText: "Slide Summarizer" }).waitFor();
    await page.locator(".assistant-combined-output", { hasText: "Quiz Generator" }).waitFor();
    await page.locator("#assistantMessages").getByText(/intrinsic parameters/).first().waitFor();
    const summaryVisible = await page.locator(".assistant-combined-output").first().evaluate((element) => {
      const feed = element.closest(".assistant-messages");
      return element.getBoundingClientRect().top < feed.getBoundingClientRect().bottom;
    });
    if (!summaryVisible) throw new Error("Combined result opened at the quiz instead of the summary");
    await page.screenshot({ path: path.join(screenshotDir, "teacher-academic-chat-combined.png"), fullPage: true });

    await page.getByRole("button", { name: /Timeline/ }).click();
    await page.getByRole("button", { name: /Add coursework/ }).click();
    const activityDialog = page.getByRole("dialog");
    await activityDialog.getByLabel("Type").selectOption("assignment");
    await activityDialog.getByLabel("Maximum points").fill("20");
    await activityDialog.getByLabel("Title").fill("Neural network worksheet");
    await activityDialog.getByLabel("Instructions").fill("Complete questions 1 through 5 before the laboratory session.");
    await activityDialog.getByLabel("Due date and time").fill("2099-10-10T18:00");
    await activityDialog.getByRole("button", { name: /Publish coursework/ }).click();
    await page.getByRole("heading", { name: "Neural network worksheet" }).waitFor();
    await page.screenshot({ path: path.join(screenshotDir, "teacher-coursework.png"), fullPage: true });

    await page.getByRole("button", { name: /Course resources/ }).click();
    await page.getByLabel(/Upload PDF/).setInputFiles("C:/My Projects/Grad/IALP Revised Proposal (final version).pdf");
    await page.getByRole("button", { name: "Upload", exact: true }).click();
    await page.getByText("IALP Revised Proposal (final version).pdf").waitFor();

    await page.getByRole("button", { name: /Sign out/ }).click();
    await page.getByRole("button", { name: "Student" }).click();
    await page.getByRole("button", { name: /Enter workspace/ }).click();
    await page.getByRole("heading", { name: "Dashboard" }).waitFor();
    if (await page.locator("#toast").evaluate((element) => element.classList.contains("show"))) throw new Error("A notification from the previous user remained visible after sign-in");
    await page.screenshot({ path: path.join(screenshotDir, "student-overview.png"), fullPage: true });

    await page.getByRole("button", { name: /Course resources/ }).click();
    await page.getByText("IALP Revised Proposal (final version).pdf").waitFor();
    await waitForAnimations(page.locator("#materialsPage"));
    await page.screenshot({ path: path.join(screenshotDir, "student-lecture-library.png"), fullPage: true });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByLabel("Open menu").click();
    await waitForAnimations(page.locator(".sidebar"));
    await page.screenshot({ path: path.join(screenshotDir, "student-mobile-navigation.png"), fullPage: true });
    process.stdout.write(JSON.stringify({ ok: true, screenshotDir }));
  } finally {
    await browser.close();
  }
})().catch((error) => {
  process.stderr.write(error.stack || String(error));
  process.exit(1);
});
