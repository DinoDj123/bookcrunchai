import { randomBytes } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

import { expect, type Locator, type Page, test } from "@playwright/test";

/**
 * The flow of the demo on a deployed application with real models (specification 10.3): a new
 * user uploads a public-domain book, gets the 5-minute summary in English and in Montenegrin,
 * asks three questions and opens the cited passages, then asks a question the book does not
 * answer.
 *
 * Run by hand (playwright.live.config.ts), never in CI: it calls the models and costs money.
 *
 *   LIVE_BASE_URL            the application (required)
 *   LIVE_BOOK                a file of backend/tests/fixtures/books (default meditations.epub)
 *   LIVE_PROCESS_MINUTES     how long the processing of the book may take (default 30)
 *   LIVE_SUMMARY_MINUTES     how long one summary may take (default 15)
 *
 * What the application itself must do (pages, states, the passage a citation opens) is a hard
 * expectation and stops the run. What depends on the model (an answer with citations, a refusal,
 * Latin script) is a soft one: the run goes on, reports everything and fails at the end, because
 * a run is too expensive to stop at the first weak answer.
 *
 * The account and the book are left in place, so the result can be looked at afterwards; the
 * log-in is printed right after registering. Delete the book on its page when done.
 */

const FIXTURES = path.join(__dirname, "../../backend/tests/fixtures");
const BOOK_FILE = process.env.LIVE_BOOK ?? "meditations.epub";
const BOOK = path.join(FIXTURES, "books", BOOK_FILE);

const minutes = (name: string, fallback: number) => Number(process.env[name] ?? fallback) * 60_000;
const PROCESS_TIMEOUT = minutes("LIVE_PROCESS_MINUTES", 30);
const SUMMARY_TIMEOUT = minutes("LIVE_SUMMARY_MINUTES", 15);
// Specification 4.1 asks for an answer in under 15 seconds; the limit here only ends the wait.
const ANSWER_TIMEOUT = 120_000;

type Language = "en" | "cnr";
type Sample = { id: string; book: string; language: Language; question: string; answered: boolean };

const LANGUAGE_LABEL: Record<Language, string> = { en: "English", cnr: "Montenegrin" };

/** Track A's evaluation questions for this book (backend/tests/fixtures/qa/questions.json): two
 *  in English and one in Montenegrin that the book answers, and one it does not answer. */
function questionsFor(book: string): Sample[] {
  const file = path.join(FIXTURES, "qa", "questions.json");
  const all = (
    JSON.parse(fs.readFileSync(file, "utf-8")) as {
      id: string;
      book: string;
      language: Language;
      question: string;
      expected_chapter_position: number | null;
    }[]
  )
    .filter((sample) => sample.book === book)
    .map((sample) => ({ ...sample, answered: sample.expected_chapter_position !== null }));
  const pick = (language: Language, answered: boolean, count: number) =>
    all
      .filter((sample) => sample.language === language && sample.answered === answered)
      .slice(0, count);
  return [...pick("en", true, 2), ...pick("cnr", true, 1), ...pick("en", false, 1)];
}

// The backend checks quotes with whitespace collapsed (contract 11, rule 5); so does this check.
const collapse = (text: string) => text.replace(/\s+/g, " ").trim();
const CYRILLIC = /[Ѐ-ӿ]/;

const report: string[] = [];
const note = (line: string) => {
  report.push(line);
  console.log(line);
};

/** Runs one step and writes down how long it took. */
async function timed<T>(label: string, action: () => Promise<T>): Promise<T> {
  const started = Date.now();
  try {
    return await action();
  } finally {
    note(`${label}: ${((Date.now() - started) / 1000).toFixed(1)} s`);
  }
}

/** Chooses the 5-minute summary in one language, generates it if it is not stored yet, and
 *  checks what the summary page shows. */
async function summary(page: Page, language: Language) {
  const label = LANGUAGE_LABEL[language];
  await page.getByRole("tab", { name: "Summary" }).click();
  await page.getByRole("group", { name: "Length" }).getByText("5 minutes", { exact: true }).click();
  await page.getByRole("group", { name: "Language" }).getByText(label, { exact: true }).click();

  const generate = page.getByRole("button", { name: "Generate summary" });
  const overview = page.getByRole("heading", { name: "Overview" });
  const failed = page.getByText(/The summary (was not generated|could not be loaded)/);

  await expect(generate.or(overview).first()).toBeVisible();
  await timed(`5-minute summary, ${label}`, async () => {
    if (await generate.isVisible()) await generate.click();
    // Either the summary or the reason it failed; a failure must not wait out the whole limit.
    await expect(overview.or(failed).first()).toBeVisible({ timeout: SUMMARY_TIMEOUT });
  });
  if (await failed.isVisible()) {
    // What a user would do: Try again, once. The first failure still fails the run at the end.
    const reason = collapse(await page.getByRole("alert").first().innerText());
    note(`  FAILED at the first try: ${reason}`);
    expect.soft(reason, `the ${label} summary is generated at the first try`).toBe("");
    await timed(`5-minute summary, ${label}, second try`, async () => {
      await page.getByRole("button", { name: "Try again" }).click();
      await expect(overview.or(failed).first()).toBeVisible({ timeout: SUMMARY_TIMEOUT });
    });
  }
  if (!(await overview.isVisible())) {
    // No summary after two tries: reported, and the questions are still asked.
    note(`  FAILED again: ${collapse(await page.getByRole("alert").first().innerText())}`);
    expect.soft(false, `the ${label} summary is generated within two tries`).toBe(true);
    return;
  }

  const section = page.getByRole("region", { name: "Overview" });
  const text = collapse(await section.locator("[lang]").innerText());
  note(`  ${collapse(await section.getByText(/words · about/).innerText())}`);
  note(`  starts: ${text.slice(0, 300)}`);
  expect.soft(text.length, "the overview has text").toBeGreaterThan(200);
  if (language === "cnr") {
    await expect(section.locator("[lang]")).toHaveAttribute("lang", "cnr-Latn");
    expect.soft(CYRILLIC.test(text), "the Montenegrin overview is in Latin script").toBe(false);
  }
  // Every key idea links to its chapter (FR-009).
  const keyIdeas = page.getByRole("complementary", { name: "Key ideas" });
  await expect.soft(keyIdeas.getByRole("link").first(), "key ideas with links").toBeVisible();
  note(`  key ideas: ${await keyIdeas.getByRole("listitem").count()}`);
  await expect(page.getByRole("heading", { name: "Chapter by chapter" })).toBeVisible();
}

/** Asks one question and waits for its answer; returns the answer's element. */
async function ask(page: Page, sample: Sample): Promise<Locator> {
  await page.getByRole("tab", { name: "Ask" }).click();
  await page.getByRole("textbox", { name: /^Ask (a|another) question/ }).fill(sample.question);
  await page
    .getByRole("group", { name: "Answer in" })
    .getByText(LANGUAGE_LABEL[sample.language], { exact: true })
    .click();

  const answer = page.getByRole("article", { name: `Question: ${sample.question}` });
  const failed = page.getByText(
    /could not be (written|answered|sent)|not ready for questions|Too many questions/,
  );
  await timed(`answer to ${sample.id} (${sample.language})`, async () => {
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(answer.or(failed).first()).toBeVisible({ timeout: ANSWER_TIMEOUT });
  });
  if (await failed.first().isVisible()) {
    note(`  FAILED: ${collapse(await failed.first().innerText())}`);
  }
  await expect(answer).toBeVisible();
  return answer;
}

/** The first citation of an answer opens the chapter reader with exactly the quote marked. */
async function openFirstCitation(page: Page, answer: Locator) {
  const first = answer.getByRole("list", { name: "Citations" }).getByRole("listitem").first();
  const quote = collapse(await first.locator("q").innerText());
  await first.getByRole("link").click();
  await page.waitForURL(/\/chapters\/\d+\?/);
  // Only what is shown: Next.js keeps the reader pages opened earlier in the document, hidden.
  const passage = page
    .locator('[id^="passage-"]')
    .filter({ hasText: "Cited passage", visible: true });
  await expect(passage).toBeVisible();
  const marks = passage.locator("mark");
  await expect(marks.first()).toBeInViewport();
  expect(collapse((await marks.allInnerTexts()).join(" ")), "the marked text is the quote").toBe(
    quote,
  );
  await page.getByRole("link", { name: /Back to the answer/ }).click();
  await expect(answer).toBeVisible();
}

test("the demo flow on the deployed application, with real models", async ({ page, baseURL }) => {
  const samples = questionsFor(BOOK_FILE);
  expect(fs.existsSync(BOOK), `the book ${BOOK} exists`).toBe(true);
  expect(samples, `questions.json has questions for ${BOOK_FILE}`).toHaveLength(4);

  const email = `live-${Date.now()}@example.com`;
  const password = randomBytes(12).toString("base64url");
  note(`application: ${baseURL}`);
  note(`book: ${BOOK_FILE}`);

  await test.step("the API is up", async () => {
    const health = await page.request.get("/api/v1/health");
    expect(health.status()).toBe(200);
  });

  await test.step("register", async () => {
    await page.goto("/register");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByRole("heading", { name: "My books" })).toBeVisible();
    // Printed now, not at the end: a run that stops early leaves an account to look at too.
    note(`account: ${email} with password ${password} (log in at ${baseURL}/login)`);
  });

  let bookId = "";
  await test.step("upload the book and wait until it is processed", async () => {
    await page.locator('input[type="file"]').setInputFiles(BOOK);
    await page.waitForURL(/\/books\/[0-9a-f-]+$/);
    bookId = new URL(page.url()).pathname.split("/").pop()!;
    note(`book page: ${page.url()}`);

    // Only what is on the screen: Next.js keeps the library page in the document, hidden (React
    // Activity), and every ready demo book there has its own "Ready".
    const ready = page.getByText("Ready", { exact: true }).filter({ visible: true });
    const failed = page.getByText("Processing failed");
    await timed("processing (parse, chunk, embed, chapter notes)", async () => {
      await expect(ready.or(failed).first()).toBeVisible({ timeout: PROCESS_TIMEOUT });
    });
    if (await failed.isVisible()) {
      note(`  FAILED: ${collapse(await page.getByRole("alert").first().innerText())}`);
    }
    await expect(ready).toBeVisible();
    note(`  ${collapse(await page.getByText(/^\d+ chapters$/).innerText())}`);
  });

  await test.step("5-minute summary in English", () => summary(page, "en"));
  await test.step("5-minute summary in Montenegrin", () => summary(page, "cnr"));

  for (const sample of samples.filter((one) => one.answered)) {
    await test.step(`question ${sample.id}: answer with a citation that opens`, async () => {
      const answer = await ask(page, sample);
      const citations = answer.getByRole("list", { name: "Citations" }).getByRole("listitem");
      const count = await citations.count();
      note(`  citations: ${count}`);
      note(`  answer: ${collapse(await answer.locator("p").nth(1).innerText()).slice(0, 300)}`);
      expect.soft(count, `${sample.id}: the book answers this, with citations`).toBeGreaterThan(0);
      if (count > 0) await openFirstCitation(page, answer);
    });
  }

  for (const sample of samples.filter((one) => !one.answered)) {
    await test.step(`question ${sample.id}: the book does not answer it`, async () => {
      const answer = await ask(page, sample);
      await expect
        .soft(answer.getByText("Not answered by the book"), `${sample.id}: refused, not invented`)
        .toBeVisible();
      await expect.soft(answer.getByRole("list", { name: "Citations" })).toHaveCount(0);
    });
  }

  await test.step("the questions are stored: they are there after a reload", async () => {
    await page.reload();
    await page.getByRole("tab", { name: "Ask" }).click();
    const history = page.getByRole("region", { name: "Earlier questions" });
    await expect(history.getByRole("article")).toHaveCount(samples.length);
  });

  await test.step("cost of the book", async () => {
    const response = await page.request.get(`/api/v1/books/${bookId}/usage`);
    expect(response.status()).toBe(200);
    const usage = (await response.json()) as {
      steps: { step: string; input_tokens: number; output_tokens: number; cost_usd: string }[];
      total: { input_tokens: number; output_tokens: number; cost_usd: string };
    };
    for (const step of usage.steps) {
      note(
        `  ${step.step}: ${step.input_tokens} in, ${step.output_tokens} out, ${step.cost_usd} USD`,
      );
    }
    note(`cost in total: ${usage.total.cost_usd} USD`);
  });

  await test.info().attach("report.txt", { body: report.join("\n"), contentType: "text/plain" });
});
