import path from "node:path";

import { expect, type Page, test } from "@playwright/test";

/**
 * Two things seen while the demo was walked through on the deployed application (09.12.2026):
 *
 * - The chapter reader opens a citation scrolled to the cited passage, and the link back to the
 *   answer was left above the window.
 * - Next.js keeps the pages a user has visited (React Activity, `cacheComponents`), and logging
 *   out did not drop them. The next person to log in on that browser got a book opened on the
 *   tab, and at the place, where the previous one had left it.
 *
 * On the stack of docker-compose.e2e.yml, like the happy path. The two tests share one account
 * and one book: the API allows five registrations a minute from one address, and every other
 * spec of this folder already makes one.
 */
test.describe.configure({ mode: "serial" });

// The smallest of Track A's test books (backend/tests/fixtures/books/SOURCES.md).
const BOOK = path.join(__dirname, "../../backend/tests/fixtures/books/meditations.epub");

const EMAIL = `e2e-leaving-${Date.now()}@example.com`;
const PASSWORD = "correct-horse-battery";

// Read from the book page by the first test, to find the book in the library in the second.
let title = "";

async function logIn(page: Page) {
  await expect(page.getByRole("heading", { name: "Log in" })).toBeVisible();
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByRole("heading", { name: "My books" })).toBeVisible();
}

test("the way back stays in the window while a chapter is read", async ({ page }) => {
  await test.step("register and upload a book", async () => {
    await page.goto("/register");
    await page.getByLabel("Email").fill(EMAIL);
    await page.getByLabel("Password").fill(PASSWORD);
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByRole("heading", { name: "My books" })).toBeVisible();
    await page.locator('input[type="file"]').setInputFiles(BOOK);
    await page.waitForURL(/\/books\/[0-9a-f-]+$/);
    await expect(page.getByText("Ready", { exact: true }).filter({ visible: true })).toBeVisible({
      timeout: 120_000,
    });
    title = await page.getByRole("heading", { level: 1 }).innerText();
  });

  await test.step("open a chapter from the Contents tab", async () => {
    await page.getByRole("tab", { name: "Contents" }).click();
    // Not the first entries: front matter can be a few lines, too short to scroll.
    await page.getByRole("tabpanel").getByRole("link").nth(5).click();
    await page.waitForURL(/\/chapters\/\d+$/);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  });

  await test.step("far down the chapter, the link back is still in the window", async () => {
    await page.mouse.wheel(0, 3000);
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(1000);
    await expect(page.getByRole("link", { name: /Back to the book/ })).toBeInViewport();
  });
});

test("after logging out, a book opens as new for whoever logs in next", async ({ page }) => {
  await test.step("log in and leave the book on the Cost tab", async () => {
    await page.goto("/login");
    await logIn(page);
    await page.getByRole("link", { name: title }).click();
    await page.getByRole("tab", { name: "Cost" }).click();
    await expect(page.getByRole("tab", { name: "Cost" })).toHaveAttribute("aria-selected", "true");
    await page.getByRole("link", { name: "← Library" }).click();
    await expect(page.getByRole("heading", { name: "My books" })).toBeVisible();
  });

  await test.step("log out and log in", async () => {
    await page.getByRole("button", { name: "Log out" }).click();
    await logIn(page);
  });

  await test.step("the book opens on the Summary tab", async () => {
    await page.getByRole("link", { name: title }).click();
    await page.waitForURL(/\/books\/[0-9a-f-]+$/);
    await expect(page.getByRole("tab", { name: "Summary" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });
});
