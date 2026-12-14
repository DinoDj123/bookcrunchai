import path from "node:path";

import { expect, test } from "@playwright/test";

/**
 * The key ideas beside a summary (FR-009) on a window lower than their list. The panel stays next
 * to the text while the page scrolls; all of it must still be reachable then, not only the ideas
 * that happen to fit in the window. On the stack of docker-compose.e2e.yml, like the happy path.
 */

// The smallest of Track A's test books (backend/tests/fixtures/books/SOURCES.md).
const BOOK = path.join(__dirname, "../../backend/tests/fixtures/books/meditations.epub");

// Wide enough for the two-column layout, and lower than the list of key ideas of the fake
// summary, as a laptop window is lower than the eight or nine ideas of a real one.
const WINDOW = { width: 1280, height: 260 };

test("every key idea can be reached while the summary is being read", async ({ page }) => {
  await page.setViewportSize(WINDOW);

  await test.step("register, upload a book and generate its summary", async () => {
    await page.goto("/register");
    await page.getByLabel("Email").fill(`e2e-ideas-${Date.now()}@example.com`);
    await page.getByLabel("Password").fill("correct-horse-battery");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByRole("heading", { name: "My books" })).toBeVisible();
    await page.locator('input[type="file"]').setInputFiles(BOOK);
    await page.waitForURL(/\/books\/[0-9a-f-]+$/);
    // Only what is on the screen: Next.js keeps the library page in the document, hidden (React
    // Activity), and every ready demo book there has its own "Ready".
    const ready = page.getByText("Ready", { exact: true }).filter({ visible: true });
    await expect(ready).toBeVisible({ timeout: 120_000 });
    await page.getByRole("tab", { name: "Summary" }).click();
    await page.getByRole("button", { name: "Generate summary" }).click();
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible({ timeout: 60_000 });
  });

  const panel = page.getByRole("complementary", { name: "Key ideas" });
  const lastIdea = panel.getByRole("listitem").last();

  await test.step("the list of key ideas is longer than the window", async () => {
    const listHeight = await panel.getByRole("list").evaluate((list) => list.scrollHeight);
    expect(listHeight).toBeGreaterThan(WINDOW.height);
  });

  await test.step("while the chapters are read, the whole panel is in the window", async () => {
    // Far enough down that the panel has stopped at the top of the window.
    await page.getByRole("heading", { name: "Chapter by chapter" }).scrollIntoViewIfNeeded();
    await page.mouse.wheel(0, 600);
    await expect(panel).toBeInViewport({ ratio: 1 });
  });

  await test.step("the last key idea is reached by scrolling the panel, not the page", async () => {
    const pageAt = await page.evaluate(() => window.scrollY);
    await panel.hover();
    await page.mouse.wheel(0, 5000);
    await expect(lastIdea).toBeInViewport({ ratio: 1 });
    expect(await page.evaluate(() => window.scrollY)).toBe(pageAt);
  });
});
