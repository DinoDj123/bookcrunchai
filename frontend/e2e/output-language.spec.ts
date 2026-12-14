import path from "node:path";

import { expect, type Page, test } from "@playwright/test";

/**
 * The output language (FR-008, FR-011) is one choice on the book page: the Summary tab and the Ask
 * tab show the same one, and the browser remembers it. Before the first choice it is English. On
 * the stack of docker-compose.e2e.yml, like the happy path.
 */

// The smallest of Track A's test books (backend/tests/fixtures/books/SOURCES.md).
const BOOK = path.join(__dirname, "../../backend/tests/fixtures/books/meditations.epub");

const QUESTION = "Where does a man retire to?";

// The two pickers: "Language" in the Summary tab and "Answer in" in the Ask tab. The Ask tab stays
// in the page while another tab is open, but hidden, so a picker is found only on its open tab.
async function openPicker(page: Page, tab: "Summary" | "Ask") {
  await page.getByRole("tab", { name: tab, exact: true }).click();
  return page.getByRole("group", { name: tab === "Summary" ? "Language" : "Answer in" });
}

test("the output language is one choice for both tabs and is remembered", async ({ page }) => {
  await test.step("register and upload a book", async () => {
    await page.goto("/register");
    await page.getByLabel("Email").fill(`e2e-language-${Date.now()}@example.com`);
    await page.getByLabel("Password").fill("correct-horse-battery");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByRole("heading", { name: "My books" })).toBeVisible();
    await page.locator('input[type="file"]').setInputFiles(BOOK);
    await page.waitForURL(/\/books\/[0-9a-f-]+$/);
    // Only what is on the screen: Next.js keeps the library page in the document, hidden (React
    // Activity), and every ready demo book there has its own "Ready".
    const ready = page.getByText("Ready", { exact: true }).filter({ visible: true });
    await expect(ready).toBeVisible({ timeout: 120_000 });
  });

  await test.step("before the first choice it is English in both tabs", async () => {
    const summary = await openPicker(page, "Summary");
    await expect(summary.getByRole("radio", { name: "English" })).toBeChecked();
    const ask = await openPicker(page, "Ask");
    await expect(ask.getByRole("radio", { name: "English" })).toBeChecked();
  });

  await test.step("a choice in the Summary tab is the choice in the Ask tab", async () => {
    const summary = await openPicker(page, "Summary");
    await summary.getByText("Montenegrin").click();
    await expect(summary.getByRole("radio", { name: "Montenegrin" })).toBeChecked();
    const ask = await openPicker(page, "Ask");
    await expect(ask.getByRole("radio", { name: "Montenegrin" })).toBeChecked();
  });

  await test.step("a question asks for the answer in that language", async () => {
    const sent = page.waitForRequest(
      (request) => request.method() === "POST" && request.url().endsWith("/questions"),
    );
    await page.getByLabel("Ask a question about this book").fill(QUESTION);
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    expect((await sent).postDataJSON()).toEqual({ question: QUESTION, language: "cnr" });
    await expect(page.getByRole("article", { name: `Question: ${QUESTION}` })).toBeVisible({
      timeout: 30_000,
    });
  });

  await test.step("the choice is still there after the page is loaded again", async () => {
    await page.reload();
    const summary = await openPicker(page, "Summary");
    await expect(summary.getByRole("radio", { name: "Montenegrin" })).toBeChecked();
    const ask = await openPicker(page, "Ask");
    await expect(ask.getByRole("radio", { name: "Montenegrin" })).toBeChecked();
  });

  await test.step("a choice in the Ask tab is the choice in the Summary tab", async () => {
    const ask = await openPicker(page, "Ask");
    await ask.getByText("English").click();
    await expect(ask.getByRole("radio", { name: "English" })).toBeChecked();
    const summary = await openPicker(page, "Summary");
    await expect(summary.getByRole("radio", { name: "English" })).toBeChecked();
  });
});
