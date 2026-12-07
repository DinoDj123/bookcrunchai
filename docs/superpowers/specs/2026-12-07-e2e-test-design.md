# End-to-end test of the happy path — design

Approved by Daris Velović on 07.12.2026. Track B.

## Intent

Specification 10.1 asks for one end-to-end test through the user interface: log in → upload →
summary → question → open citation. It is the only test that shows the frontend, the proxy, the
API, the worker and the database working together, which is exactly what the live demo on
14.12.2026 needs. It is Track B's last open item of Week 3.

## Goals

- One Playwright test that walks the happy path in a real browser: register, log out, log in,
  upload a book, wait until it is processed, generate the 5-minute summary, ask a question, open
  its citation in the chapter reader and see the quote marked.
- It runs against the same Docker images that are deployed, through the Caddy proxy.
- It makes no LLM or embedding call and needs no key.
- One command locally, and a job in CI on every pull request.
- Running it locally does not touch the developer's own stack, database or `.env`.

## Non-goals

- Failure paths (scanned PDF, unsupported file, LLM unavailable, unanswerable question). The
  backend tests cover them; in the browser they would only make CI slower.
- Other browsers than Chromium, mobile sizes, visual comparison.
- Testing the deployed application on Railway.

## Anti-goals

- A test that passes while the real flow is broken because too much of it is faked.
- A test that fails now and then because of timing: every wait is for something visible on the
  page, never for a fixed time.
- The developer's `.env` (with a real API key) reaching the test stack.

## Approaches

1. **Chosen: a second Docker Compose stack with the model faked, Playwright on the host.**
   `docker-compose.e2e.yml` is an override of `docker-compose.yml`: its own project name, one
   public port, no database or Redis port on the host, `.env.example` instead of `.env`, and
   `BOOKCRUNCH_NOTES`, `BOOKCRUNCH_SUMMARY`, `BOOKCRUNCH_EMBEDDINGS` and `BOOKCRUNCH_QA` set to
   `fake`. The parser and the chunker stay real. It tests what is deployed and adds about three
   to five minutes to CI (the images are built anyway by the `docker` job).
2. `next dev` and `uvicorn` started directly in CI with service containers. Faster, but it tests
   neither the images nor the proxy, and needs a second way to start everything.
3. The fake parser as well (`BOOKCRUNCH_PARSER=fake`). The quickest and the most stable, but then
   no test takes a real file from the upload to a citation; the fake book also has only a few
   paragraphs, so retrieval would have nothing to choose from.

## Design

- **The book:** `backend/tests/fixtures/books/pride-and-prejudice.epub` (Track A's fixture, only
  read): the clean case of the three test books and the main book of the demo.
- **Where the code is:** `frontend/e2e/happy-path.spec.ts` and `frontend/playwright.config.ts`;
  `@playwright/test` is a development dependency of the frontend. `npm run e2e` runs the test
  against `E2E_BASE_URL` (default `http://localhost:8099`).
- **The stack:** `docker-compose.e2e.yml` in the repository root, used as
  `docker compose -p bookcrunch-e2e-test --env-file .env.example -f docker-compose.yml -f docker-compose.e2e.yml ...`.
  The proxy listens on `E2E_PORT` (8099). `npm run e2e:up` builds and starts it and applies the
  migrations; `npm run e2e:down` removes it with its volumes, so every run starts from an empty
  database.
- **The user:** a new email address in every run, so a stack that was not removed still works.
- **What the test checks on the way:** the library after login, status "Ready" and a chapter
  count after processing, the overview and at least one key idea in the summary, an answer with
  citation 1, and in the reader the heading "Cited passage" with the quote inside a `<mark>`.
  The quote is read from the answer on the page, not written into the test, so the test does not
  depend on what the fake answers.
- **Selectors:** roles and visible text only (`getByRole`, `getByLabel`), as a user or a screen
  reader finds things. No test ids are added to the application.
- **CI:** a new job `e2e` in `.github/workflows/ci.yml`: start the stack, install Chromium, run
  the test, and on failure upload Playwright's trace and the logs of the containers.
- **Documentation:** a short section in the README (how to run it). The E2E row of specification
  10.1 is left as it is: section 10 is Track A's.
- **The branch:** `feat/e2e-test` is made from `feat/ask-tab` (#48) and has `feat/embedding-stage`
  (#45) merged into it. The first run of the test showed why: #48 does not contain #45, so on that
  branch no chunk gets an embedding and every question is refused with `BOOK_NOT_READY`. The pull
  request can be merged after #45 and #48.
- **Names found taken on the developer's machine:** port 8090, and the project name
  `bookcrunch-e2e` (volumes of a stack started by hand on 27.11.2026). Hence port 8099 and the
  name `bookcrunch-e2e-test`.
- **The database's health check** is made over TCP in the e2e stack: while the PostgreSQL image
  creates a new database it answers on the socket only, and the migrations would start too early.

## Left to the builder

- The exact timeouts (processing a real book with fakes should take well under a minute).
- Whether the `docker` job of CI is kept as it is or merged into the new job.
