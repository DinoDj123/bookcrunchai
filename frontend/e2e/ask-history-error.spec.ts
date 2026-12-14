import path from "node:path";

import { expect, test } from "@playwright/test";

/**
 * The Ask tab when the earlier questions cannot be loaded: a question asked then must still show
 * its answer. On the stack of docker-compose.e2e.yml, like the happy path; only the browser's
 * GET /questions is made to fail here.
 */

// The smallest of Track A's test books (backend/tests/fixtures/books/SOURCES.md).
const BOOK = path.join(__dirname, "../../backend/tests/fixtures/books/meditations.epub");

const QUESTION = "What does the author say about anger?";

test("a new answer is shown although the earlier questions could not be loaded", async ({
  page,
}) => {
  // The Ask tab asks for the history as soon as the book page opens, so the failure is set up
  // before the upload. It lasts until the test lets the request through.
  let historyFails = true;
  await page.route("**/api/v1/books/*/questions", async (route) => {
    if (route.request().method() === "GET" && historyFails) {
      await route.fulfill({
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({
          error: { code: "INTERNAL_ERROR", message: "Something went wrong." },
        }),
      });
    } else {
      await route.continue();
    }
  });

  await test.step("register and upload a book", async () => {
    await page.goto("/register");
    await page.getByLabel("Email").fill(`e2e-history-${Date.now()}@example.com`);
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

  const notLoaded = page.getByText("The earlier questions could not be loaded");
  const answer = page.getByRole("article", { name: `Question: ${QUESTION}` });

  await test.step("the earlier questions fail to load", async () => {
    await page.getByRole("tab", { name: "Ask" }).click();
    await expect(notLoaded).toBeVisible();
  });

  await test.step("a question asked now shows its answer", async () => {
    await page.getByLabel("Ask a question about this book").fill(QUESTION);
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(answer).toBeVisible({ timeout: 30_000 });
    // The earlier questions are still missing, and the page keeps saying so.
    await expect(notLoaded).toBeVisible();
  });

  await test.step("Try again loads the history, with the new answer in it once", async () => {
    historyFails = false;
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(notLoaded).toBeHidden();
    await expect(answer).toHaveCount(1);
  });
});
