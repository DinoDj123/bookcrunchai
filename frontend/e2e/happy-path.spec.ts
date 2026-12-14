import path from "node:path";

import { expect, test } from "@playwright/test";

/**
 * The happy path of the application in a real browser (specification 10.1):
 * log in → upload → summary → question → open citation.
 *
 * The stack is the one of docker-compose.e2e.yml: the real images behind the proxy, the real
 * parser and chunker, and fakes for everything that would call a model. Elements are found by
 * role and visible text, as a user or a screen reader finds them.
 */

// Track A's test book (backend/tests/fixtures/books/SOURCES.md): the clean case, 61 chapters.
const BOOK = path.join(__dirname, "../../backend/tests/fixtures/books/pride-and-prejudice.epub");

const QUESTION = "What does Mr. Darcy say about pride?";

// The backend checks quotes with whitespace collapsed (contract 11, rule 5); so does this test.
const collapse = (text: string) => text.replace(/\s+/g, " ").trim();

test("happy path: log in, upload, summary, question, citation", async ({ page }) => {
  // A new account in every run, so a stack left over from an earlier run still works.
  const email = `e2e-${Date.now()}@example.com`;
  const password = "correct-horse-battery";

  await test.step("register", async () => {
    await page.goto("/register");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByRole("heading", { name: "My books" })).toBeVisible();
  });

  await test.step("log out and log in (TC-001)", async () => {
    await page.getByRole("button", { name: "Log out" }).click();
    await expect(page.getByRole("heading", { name: "Log in" })).toBeVisible();
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page.getByRole("heading", { name: "My books" })).toBeVisible();
    await expect(page.getByText("You have not uploaded a book yet.")).toBeVisible();
  });

  await test.step("upload a book", async () => {
    // The note on rights and privacy (FR-015) is the description of the file input.
    await expect(page.locator('input[type="file"]')).toHaveAccessibleDescription(
      /Upload only books you have the right to use\. Your books are never visible to other users\./,
    );
    await page.locator('input[type="file"]').setInputFiles(BOOK);
    await page.waitForURL(/\/books\/[0-9a-f-]+$/);
  });

  await test.step("the book is processed", async () => {
    // Parsing, chunking, embedding and chapter notes of a whole novel; only the model is faked.
    // Only what is on the screen: Next.js keeps the library page in the document, hidden (React
    // Activity), and every ready demo book there has its own "Ready".
    const ready = page.getByText("Ready", { exact: true }).filter({ visible: true });
    await expect(ready).toBeVisible({ timeout: 120_000 });
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Pride and Prejudice/i);
    await expect(page.getByText(/^\d+ chapters$/)).toBeVisible();
  });

  await test.step("generate the 5-minute summary", async () => {
    await page.getByRole("tab", { name: "Summary" }).click();
    await page.getByRole("button", { name: "Generate summary" }).click();
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible({ timeout: 60_000 });
    // Every key idea links to its chapter (FR-009).
    const keyIdeas = page.getByRole("complementary", { name: "Key ideas" });
    await expect(keyIdeas.getByRole("link").first()).toBeVisible();
    // The line of numbers above the overview counts the key ideas of the panel.
    const count = await keyIdeas.getByRole("listitem").count();
    const overview = page.getByRole("region", { name: "Overview" });
    await expect(
      overview.getByText(
        new RegExp(`^${count} key ideas · [\\d,]+ words · about \\d+ min to read$`),
      ),
    ).toBeVisible();
  });

  const answer = page.getByRole("article", { name: `Question: ${QUESTION}` });
  let quote = "";

  await test.step("ask a question", async () => {
    await page.getByRole("tab", { name: "Ask" }).click();
    await page.getByLabel("Ask a question about this book").fill(QUESTION);
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(answer).toBeVisible({ timeout: 30_000 });
    const firstCitation = answer.getByRole("list", { name: "Citations" }).getByRole("listitem");
    await expect(firstCitation.first()).toBeVisible();
    // What the answer quotes is read from the page, so the test does not depend on the wording
    // of the fake answer.
    quote = collapse(await firstCitation.first().locator("q").innerText());
    expect(quote).not.toBe("");
  });

  await test.step("open the citation in the chapter reader", async () => {
    await answer.getByRole("link", { name: /^Citation 1:/ }).click();
    await page.waitForURL(/\/chapters\/\d+\?/);
    await expect(page.getByText("Cited passage")).toBeVisible();
    // The quote is marked in the passage; across paragraphs it is more than one <mark>.
    const marks = page.locator("mark");
    await expect(marks.first()).toBeInViewport();
    const marked = collapse((await marks.allInnerTexts()).join(" "));
    expect(marked).toBe(quote);
  });

  await test.step("return to the answer", async () => {
    await page.getByRole("link", { name: /Back to the answer/ }).click();
    await expect(answer).toBeVisible();
  });
});
