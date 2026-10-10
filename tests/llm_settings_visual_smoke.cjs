const path = require("path");
const fs = require("fs");
const assert = require("assert");
const { chromium } = require("C:/Users/yousu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright");

(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(process.env.IALP_SMOKE_URL);
    await page.getByRole("button", { name: "Teacher", exact: true }).click();
    await page.getByRole("button", { name: /Enter workspace/ }).click();
    await page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
    await page.getByRole("button", { name: "AI model settings" }).click();
    const dialog = page.locator("#llmSettingsDialog");
    await page.locator("#llmModel option").waitFor({ state: "attached" });
    assert.equal(await page.locator("#llmProvider").inputValue(), "ollama");
    assert.equal(await page.locator("#llmModel").inputValue(), "custom:latest");
    await page.locator("#llmProvider").selectOption("qwen");
    await page.locator("#saveLLMSettings").click();
    await dialog.waitFor({ state: "hidden" });
    await page.getByRole("button", { name: "AI model settings" }).click();
    await page.waitForFunction(() => document.querySelector("#llmProvider").value === "qwen");
    await page.locator("#llmProvider").selectOption("ollama");
    await page.locator("#llmModel option").waitFor({ state: "attached" });
    await page.locator("#llmModel").selectOption("custom:latest");
    await page.locator("#saveLLMSettings").click();
    await dialog.waitFor({ state: "hidden" });
    await page.reload();
    await page.getByRole("button", { name: "AI model settings" }).click();
    await page.locator("#llmModel option").waitFor({ state: "attached" });
    assert.equal(await page.locator("#llmModel").inputValue(), "custom:latest");
    const dir = path.join(process.cwd(), "build", "screenshots");
    fs.mkdirSync(dir, { recursive: true });
    await page.screenshot({ path: path.join(dir, "ollama-model-settings.png") });
    await dialog.getByRole("button", { name: "Close", exact: true }).click();
    await dialog.waitFor({ state: "hidden" });
    assert.deepEqual(errors, []);
    process.stdout.write("Model settings UI checks passed\n");
  } finally { await browser.close(); }
})().catch((error) => { process.stderr.write(error.stack); process.exit(1); });
