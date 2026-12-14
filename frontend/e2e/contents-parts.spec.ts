import path from "node:path";

import { expect, test } from "@playwright/test";

/**
 * The Contents tab of a book in which no chapters were found (FR-005): the parser cuts such a
 * book into parts, and the tab says so. On the stack of docker-compose.e2e.yml, like the happy
 * path. The test books all have chapters, so the book is a real one and only `chapters_detected`
 * in the browser's GET /books/{id} is changed here.
 */

// The smallest of Track A's test books (backend/tests/fixtures/books/SOURCES.md).
const BOOK = path.join(__dirname, "../../backend/tests/fixtures/books/meditations.epub");

test("the contents say when the chapters of a book were not detected", async ({ page }) => {
  await test.step("register and upload a book", async () => {
    await page.goto("/register");
    await page.getByLabel("Email").fill(`e2e-parts-${Date.now()}@example.com`);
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

  const note = page.getByText("Chapters were not detected in this book.");
  const entries = page.getByRole("tabpanel").getByRole("listitem");

  await test.step("a book with chapters has no note", async () => {
    await page.getByRole("tab", { name: "Contents" }).click();
    await expect(entries.first()).toBeVisible();
    await expect(note).toBeHidden();
  });

  await test.step("a book cut into parts has the note above its contents", async () => {
    // One path segment after /books/: the book itself, not its chapters, summaries or questions.
    await page.route("**/api/v1/books/*", async (route) => {
      if (route.request().method() !== "GET") return route.continue();
      const response = await route.fetch();
      const book = await response.json();
      await route.fulfill({ response, json: { ...book, chapters_detected: false } });
    });
    await page.reload();
    await page.getByRole("tab", { name: "Contents" }).click();
    await expect(entries.first()).toBeVisible();
    await expect(note).toBeVisible();
    await expect(note).toHaveText(
      "Chapters were not detected in this book. It is divided into parts of about 5,000 words instead.",
    );
  });
});
