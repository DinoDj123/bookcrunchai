# bookcrunch.ai

Upload an EPUB or a text-based PDF, get a faithful summary (5 or 15 minutes, English or
Montenegrin) and ask questions with answers that cite the exact passage.

Four-week team project, AI-DEV 2026, by two developers: Dino Đerekerac (Track A: parsing and the
LLM pipeline) and Daris Velović (Track B: the platform, the interface and the deployment).
Deployed at <https://proxy-production-43ff3358.up.railway.app>.

| Document | What is in it |
|---|---|
| [`docs/specification.md`](docs/specification.md) | Requirements (FR-xxx), architecture, data model, API, testing strategy |
| [`docs/contracts/parse_book.md`](docs/contracts/parse_book.md) | The parser contract between the two tracks |
| [`docs/contracts/pipeline.md`](docs/contracts/pipeline.md) | The pipeline contract: chunking, chapter notes, embeddings, retrieval, answers |
| [`docs/deploy.md`](docs/deploy.md) | The deployment on Railway: services, variables, troubleshooting, backups |
| [`docs/reports/week3-qa.md`](docs/reports/week3-qa.md) | Evaluation of the answers on 30 questions about three books |
| [`docs/reports/faithfulness.md`](docs/reports/faithfulness.md) | Faithfulness of the summaries: 150 claims checked against the books (FR-016), and the [cost per book](docs/reports/faithfulness/cost_per_book.md) |

## What it does

- **Upload** an EPUB or a text-based PDF of up to 50 MB. The book is processed in the background
  (parsed, cut into passages, embedded, notes written for every chapter) while its page shows the
  stage and the progress.
- **Read** the book: its table of contents and every chapter in a reader.
- **Summary** of 5 or 15 minutes, in English or Montenegrin, written from the chapter notes, with
  key ideas that link to their chapters. A summary is written once and then comes from the cache.
- **Ask** a question about the book. The answer is written only from the 8 passages nearest to
  the question and cites them; a citation opens the reader at the passage, with the quote marked.
  A question the book does not answer is refused instead of answered from the model's memory.
- **Cost** of every book: tokens and estimated cost by pipeline step, with a limit per book.
- **Demo library:** three public-domain books, processed in advance, in every user's library.

## Architecture

```
browser ──► Caddy (proxy) ──┬── /api/* ──► FastAPI (api) ──┬──► PostgreSQL + pgvector
                            │                              └──► Redis (job queue)
                            └── /*     ──► Next.js (frontend)        │
                                                                     ▼
                                         ARQ worker (same code as api) ──► PostgreSQL
```

A modular monolith with a separate background worker (specification section 5). The API and the
worker share one Python code base and one Docker image. The browser sees one origin, so the session
cookie needs no cross-site configuration.

| Folder | Contents |
|---|---|
| `backend/app/api/` | HTTP routes, all under `/api/v1` |
| `backend/app/core/` | Settings and the common error format |
| `backend/app/db/` | SQLAlchemy base and sessions |
| `backend/app/worker/` | ARQ worker and pipeline tasks |
| `backend/app/parsing/` | `parse_book()`: EPUB and PDF readers, chapter detection, and the shared contract |
| `backend/app/pipeline/` | Chunking, chapter notes, the book summary, embeddings, retrieval and answers, with their prompts and the shared contract |
| `backend/app/llm/` | The client of the LLM and of the embedding model: retries, the concurrency and cost limits, usage records and prices |
| `backend/config/prices.json` | Price of every model, for the estimated cost |
| `backend/scripts/` | The demo library, embedding of older books, and scripts that try a model or a pipeline step by hand |
| `backend/migrations/` | Alembic migrations |
| `frontend/` | Next.js (App Router), TypeScript, Tailwind CSS |
| `proxy/` | The Caddy configuration |
| `docs/` | Specification, contracts, deployment guide, reports |

## Run locally with Docker

Requirements: Docker Desktop.

```bash
cp .env.example .env
docker compose up --build -d
docker compose run --rm api alembic upgrade head
```

| URL | What |
|---|---|
| http://localhost | Frontend |
| http://localhost/api/v1/health | Health check |
| http://localhost/api/v1/docs | OpenAPI documentation |

Stop with `docker compose down` (add `-v` to delete the database and uploaded files).

Processing a book calls the LLM and the embedding model, by default Ollama on your machine (see
LLM below). To run everything without any model, set `BOOKCRUNCH_NOTES`, `BOOKCRUNCH_EMBEDDINGS`,
`BOOKCRUNCH_SUMMARY` and `BOOKCRUNCH_QA` to `fake` in `.env`: notes, summaries and answers are
then stand-ins made without a model (`.env.example` says what each fake returns).

To fill the demo library (FR-015) with the three public-domain test books and all their summaries:
`docker compose exec api python scripts/seed_demo.py --wait`. The worker processes them with the
configured models, so this takes a while and calls the LLM; running it again is safe.

## Develop without rebuilding images

Run only PostgreSQL and Redis in Docker and the rest on your machine with hot reload:

```bash
docker compose up -d postgres redis

# backend (Python 3.12), from backend/
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload                        # http://localhost:8000/api/v1/docs
arq app.worker.settings.WorkerSettings               # in a second terminal

# frontend, from frontend/
npm install
npm run dev                                          # http://localhost:3000, /api is proxied to :8000
```

The backend reads `.env` from the folder it runs in; copy the root `.env` to `backend/.env`, or
export the variables.

## LLM

The mentors provide no Claude API key and asked for open-source models (specification Appendix E).
`backend/app/llm/` talks to any server with an OpenAI-compatible Chat Completions API, so the
provider is configuration only (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL_FAST`,
`LLM_MODEL_STRONG`, see `.env.example`):

- **Locally:** [Ollama](https://ollama.com) on your machine, `ollama pull gemma3:4b` and
  `ollama pull gemma3:12b`, with `OLLAMA_CONTEXT_LENGTH=8192` or more. The requests are sized
  for a context of 8,192 tokens (`NOTES_BUDGET_TOKENS=6000` of input per chapter notes request);
  with a smaller context Ollama cuts a longer input off **without any error**, and the notes would
  be written from only a part of the chapter. The containers reach it at
  `host.docker.internal:11434`.
- **Demo host:** Railway has no GPUs, so the demo uses a hosted provider of open-weight models:
  [OpenRouter](https://openrouter.ai), `LLM_BASE_URL=https://openrouter.ai/api/v1` with a key
  (specification 5.5, [docs/deploy.md](docs/deploy.md)). There the chapter notes are written by
  `google/gemma-4-26b-a4b-it`, the summaries and the answers by `google/gemma-4-31b-it`, and the
  embeddings come from `baai/bge-m3`.
- Check the settings with one real call: `docker compose exec worker python scripts/llm_smoke.py`
  (add `strong` for the strong model).

Every model needs a line in `backend/config/prices.json`; models that cost nothing have price
`"0"`, and token counts are recorded either way (FR-013).

## Checks (same as CI)

```bash
# backend/
ruff check . && ruff format --check .
pytest                                   # includes tests/parsing/test_contract.py

# frontend/
npm run lint && npm run format:check && npm run typecheck && npm run build
```

Automated tests never call a real LLM or embedding service; they use fakes. The API and worker tests
set `BOOKCRUNCH_PARSER=fake`, so they do not depend on the real parser; the parser has its own
tests in `tests/parsing`, which run on the three test books in `tests/fixtures/books`.

Database tests (`tests/db`) run only when `TEST_DATABASE_URL` is set; they drop and recreate the
schema, so point it at a separate database, never the development one:

```bash
docker compose exec postgres createdb -U bookcrunch bookcrunch_test
export TEST_DATABASE_URL=postgresql+asyncpg://bookcrunch:bookcrunch@localhost:5432/bookcrunch_test
pytest
```

### End-to-end tests

Playwright tests in Chromium (`frontend/e2e/`). `happy-path.spec.ts` walks the happy path:
register, log out, log in, upload *Pride and Prejudice*, wait until it is processed, generate the
5-minute summary, ask a question, open its citation in the chapter reader and see the quote
marked. `ask-history-error.spec.ts` checks that an answer is shown when the earlier questions
cannot be loaded, `key-ideas-panel.spec.ts` that every key idea can be reached in a low window,
`leaving-a-page.spec.ts` that the link back to the answer stays in the window while a cited
chapter is read and that, after logging out, a book opens as new for whoever logs in next,
`output-language.spec.ts` that the output language is one choice for the Summary and Ask tabs and
is remembered in the browser, and `contents-parts.spec.ts` that the Contents tab says when the
chapters of a book were not detected.

```bash
# frontend/
npx playwright install chromium   # once
npm run e2e:up                    # build, migrate and start the e2e stack on http://localhost:8099
npm run e2e                       # the tests
npm run e2e:down                  # remove the stack and its volumes
```

The e2e stack is `docker-compose.yml` with the override `docker-compose.e2e.yml`: the same images
behind the same proxy, under its own project name (`bookcrunch-e2e-test`), so it runs beside the
development stack and never touches its database. It reads `.env.example`, not `.env`. The parser
and the chunker are the real ones; chapter notes, the summary, embeddings and answers are the
fakes of the contracts, so no model is called and no key is needed. Every spec registers its own
user, so the stack allows 50 registrations a minute from one address (`REGISTER_RATE_LIMIT`)
instead of the 5 of the application. `E2E_PORT` moves the stack to
another port (then set `E2E_BASE_URL=http://localhost:<port>` for the test). After a failure,
`npx playwright show-trace test-results/<folder>/trace.zip` replays the run; CI keeps that folder
and the logs of the containers as the artifact `e2e-results`.

### Check of the deployed application

`frontend/e2e-live/demo-flow.spec.ts` walks the flow of the demo (specification 10.3) on a deployed
application **with real models**: register, upload a test book, wait until it is processed, the
5-minute summary in English and in Montenegrin, three questions with a citation opened in the
reader, one question the book does not answer, and the cost of the book. It prints how long every
step took and what the book cost.

```bash
# frontend/
LIVE_BASE_URL=https://<address of the application> npm run e2e:live
```

Run by hand only: it calls the models and costs money (about 0.1 USD for a small book), so it has
its own configuration (`playwright.live.config.ts`), refuses to run without `LIVE_BASE_URL`, and is
not part of `npm run e2e` or CI. `LIVE_BOOK` chooses another file of
`backend/tests/fixtures/books` (default `meditations.epub`); the questions come from
`backend/tests/fixtures/qa/questions.json`. What the application must do stops the run; what
depends on the model (an answer with citations, a refusal of a question the book does not answer,
Latin script in the Montenegrin summary) is reported at the end without stopping it. The account
and the book stay in place, to be looked at afterwards; the log-in is printed after registering.
A summary that fails is tried once more, as a user would, and the first failure is reported.

## API

All under `/api/v1`; the full reference is the OpenAPI page at `/api/v1/docs`.

| Endpoint | What |
|---|---|
| `POST /auth/register`, `POST /auth/login` | Create an account or log in; both set the `session` cookie (JWT, 24 hours, httpOnly) |
| `POST /auth/logout`, `GET /auth/me` | End the session; current user |
| `POST /books` | Upload an EPUB or PDF (multipart field `file`, at most 50 MB): 202 with the book and its job, or 200 with the existing book if this user already uploaded the same file |
| `POST /books/{id}/retry` | Process a failed book again: 202 with the book and its job, 409 `BOOK_NOT_FAILED` for a book that is being processed or is ready, 503 `QUEUE_UNAVAILABLE` if it cannot be queued now (the book stays `failed`) |
| `DELETE /books/{id}` | Delete an own book with everything made from it (chapters, chunks, summaries, questions, jobs, usage rows) and its file: 204. 404 `BOOK_NOT_FOUND` for another user's book, 409 `DEMO_BOOK` for a demo book, 409 `BOOK_BUSY` while one of its jobs is running (processing or a summary); a job that only waits in the queue is deleted with the book and skipped by the worker |
| `GET /books` | The library: own books and demo books, newest first (`is_demo` tells them apart) |
| `GET /books/{id}` | One book with `chapter_count`, `active_job` (the processing job to poll, or null; summary jobs are not included), `error_message` of a failed book and usage totals |
| `GET /books/{id}/chapters` | Table of contents: `position`, `title`, `kind`, `word_count`, `has_notes` |
| `GET /books/{id}/chapters/{position}` | One chapter for the reader: `position`, `title`, `kind`, `word_count`, `previous` and `next` (`{position, title}` or null) and its `chunks` in reading order (`id`, `position`, `text`, `page_start`); 404 `CHAPTER_NOT_FOUND` for a position the book does not have |
| `GET /books/{id}/usage` | Tokens and estimated cost by pipeline step and in total; `cost_usd` is a decimal string |
| `POST /books/{id}/summaries` | Body `{"length": "5min"\|"15min", "language": "en"\|"cnr"}`. 200 with the summary if it is ready (from the cache, no LLM cost); otherwise 202 with `summary` and the `job` to poll. A failed summary is queued again; 409 `BOOK_NOT_READY` before the book is processed; 503 `QUEUE_UNAVAILABLE` if Redis is down (the summary stays `queued` and the same request later starts it) |
| `GET /books/{id}/summaries?length=&language=` | The summary in any state: `overview`, `chapters`, `key_ideas`, `word_count`, and while it is not ready its latest `job` (stage, progress, error); 404 `SUMMARY_NOT_FOUND` if never requested |
| `POST /books/{id}/questions` | Body `{"question": "...", "language": "en"\|"cnr"}` (1–500 characters after trimming; `language` is the language of the answer). 200 with `id`, `question`, `answer` (with markers `[1]`, `[2]` …), `answerable` and `citations` (`position`, `chunk_id`, `chapter_position`, `chapter_title`, `quote`, `page_start`). A book that does not answer the question gives `answerable: false` and no citations. 409 `BOOK_NOT_READY` before the book is processed or while a passage has no embedding; 502 `LLM_UNAVAILABLE` when the model cannot be reached (ask again), 502 `LLM_REQUEST_FAILED` when it refuses the request; 404 `BOOK_NOT_FOUND` also when the book is deleted while the answer is being written. Nothing is stored when the question fails |
| `GET /books/{id}/questions` | The user's own questions about the book (also on a demo book): `questions`, the latest 100, oldest first; each is the body of the POST answer plus `language` and `created_at` |
| `GET /jobs/{id}` | Status, stage and progress of a job; poll it while the job runs |

Rate limits (429 `RATE_LIMITED`, with `details.retry_after_seconds` and a `Retry-After` header):
10 login attempts and 5 registrations per minute per client address (`LOGIN_RATE_LIMIT`,
`REGISTER_RATE_LIMIT`), 20 processed books per hour per user (`UPLOAD_RATE_LIMIT`) and 20 started
summary jobs per hour per user (`SUMMARY_RATE_LIMIT`; a ready summary is never refused) and 30
questions per hour per user (`QUESTION_RATE_LIMIT`; every accepted question counts). The client
address is the one Caddy saw; an `X-Forwarded-For` header sent by the client is not trusted.
Another user's book answers 404 `BOOK_NOT_FOUND` on every book endpoint; demo books can be read
by everyone and changed by no one. A processed book is an upload that was stored or a retry; a
rejected file and a repeated upload of the same file are not counted.

Try it with curl (the cookie is kept in `jar`):

```bash
curl -c jar -H 'Content-Type: application/json' \
  -d '{"email":"me@example.com","password":"correct horse"}' http://localhost/api/v1/auth/register
curl -b jar -F 'file=@book.epub' http://localhost/api/v1/books      # note the job id
curl -b jar http://localhost/api/v1/jobs/<job id>
```

Uploaded files are stored in `STORAGE_DIR` as `<book id>.epub` or `<book id>.pdf`; the name the user gave is used only for the first title. If Redis cannot be reached the upload is refused with 503 and the book is removed again. Uploading a file whose job is still `queued` hands that job to the queue again, which rescues a job that was saved but never enqueued. The session and the declared size are checked before the request body is read; files over 51 MB are already refused by Caddy, with its own (non-JSON) 413.

## Background jobs

The API saves a row in `jobs` and puts only its ID on the Redis queue (`app/worker/queue.py`); the
worker (`app/worker/tasks.py`) reads the job and the book from PostgreSQL, runs the pipeline and
writes status, results and errors back. PostgreSQL is the only place where job status lives.

`process_book` runs the stages **parsing → chunking → embedding → chapter notes**, then marks the
book `ready`. `jobs.progress` is one percentage for the whole job: parsing ends at 10 %, chunking
at 20 %, embedding at 30 %, the chapter notes fill the rest chapter by chapter.

- Chapters and their chunks are stored together as soon as chunking is done, the embeddings batch
  by batch (at most 32 chunks and `EMBEDDING_BATCH_TOKENS` estimated tokens per request), and every chapter's notes as soon as they arrive. A retried job continues
  from there: a book that already has chunks is not parsed again, only chunks without an embedding
  are embedded, and only chapters without notes get notes, so no model call is paid twice.
- Every chunk gets an embedding (FR-010) from the embedding model (`EMBEDDING_MODEL`, bge-m3),
  called through the embedder of `app/llm`. `BOOKCRUNCH_EMBEDDINGS=fake` uses a fake embedder that
  needs no model; its vectors cannot be compared with real ones, so books embedded with one must
  be embedded again before the other is used.
- Books that became `ready` before this stage existed have no embeddings. Once, after deploying
  it: `docker compose exec worker python scripts/embed_existing_books.py` embeds their chunks
  itself, batch by batch (`app/worker/backfill.py`). It does not run `process_book` again and
  never changes a book's status: a ready book stays ready while it is embedded, and also if its
  embedding fails (the model is down, or the book is at its cost limit), so its summaries are not
  affected. Questions about a book with a chunk without a vector are refused until it has them;
  running the script again continues where it stopped. Rejected: queuing `process_book` again,
  which sets the book to `processing` and, if the embedding fails, leaves a working book
  `failed`.
- Chapter notes are written for front matter and chapters, not for back matter (pipeline
  contract, section 5).
- Chunking and chapter notes are Track A's code, which the worker gets only through
  `app.pipeline` (`docs/contracts/pipeline.md`). `BOOKCRUNCH_CHUNKER` and `BOOKCRUNCH_NOTES` pick
  the implementation: `real` (the default) or `fake`. The fake notes make no LLM call, so the
  worker runs without a model; the automated tests use the fakes or a fake model.
- One chapter notes request gets at most `NOTES_BUDGET_TOKENS` of input (6,000 estimated tokens by
  default); a longer chapter is split into sections whose notes are merged.

- A file the parser rejects (damaged, protected, scanned, not a book) fails the job at once with
  the parser's error code; the book is marked `failed` too. A chunker or notes code that breaks
  its contract or crashes fails the job at once as well (`CHUNKER_…`, `NOTES_…` codes).
- An LLM call that cannot succeed fails the job at once: `COST_LIMIT_EXCEEDED` (FR-017) or a
  refused request (`LLM_REQUEST_FAILED`). The worker decides by the error's `retryable` flag, not
  by its code: an LLM service that stays unavailable, or a model that answers a chapter with
  invalid notes twice (also `LLM_REQUEST_FAILED`, but retryable), is retried like any other error
  and ends with that code after the last attempt.
- Other errors (database, network) are retried by ARQ, 3 attempts in total, then the job and the
  book are marked `failed` with `INTERNAL_ERROR`. An attempt that died with the worker (killed,
  out of memory) counts too.
- Every 5 minutes the worker fails jobs that are still `running` 12 minutes after they started
  (`fail_stale_jobs`), so a book never stays in `processing`. After a worker is killed, its job
  is started again only when ARQ's lock on it expires, about 10 minutes later.
- With `BOOKCRUNCH_PARSER=fake`, set `FAKE_PARSER_DELAY=3` or `FAKE_PARSER_ERROR=NO_TEXT_LAYER` on
  the worker to see a slow or a failing job (`docs/contracts/parse_book.md`, section 6).

`generate_summary` makes one book summary (FR-008) for one length and language, from the chapter
notes, with the strong model (`LLM_MODEL_STRONG`); `job.params` names the summary. It runs only
when `POST /books/{id}/summaries` asks for a summary that is not ready.

- The reduce step is Track A's `write_book_summary` (`app/pipeline/summary.py`). It checks every
  answer of the model itself and asks once more for an invalid one, so the worker neither
  validates the result again nor calls again. A summary needs an overview, one summary for every
  chapter that has notes, and 5–10 or 10–15 key ideas; a key idea of an unknown chapter is
  dropped. Two invalid answers fail the job with `SUMMARY_INVALID`. A length outside 1,100 or
  3,300 words ±15 % does not fail a summary: it is stored and the deviation is logged as a
  warning (so is a 15-minute summary of a book too short to fill it).
- A summary of a short book is one request; otherwise the chapters are summarised in groups and
  one more request writes the overview and the key ideas. Every request gets at most
  `NOTES_BUDGET_TOKENS` of input and fits a model context of `LLM_CONTEXT_TOKENS` (8,192).
- The summary, its chapter summaries and key ideas are stored in the commit that marks the job
  done, so a summary is never half stored. A ready summary is never made again.
- A failed job marks the summary `failed` and leaves the book `ready`; asking again starts a new
  job. LLM errors are handled as for chapter notes; `fail_stale_jobs` covers summary jobs too.
- Only the newest job of a summary writes or fails it. An old job that ARQ delivers again after
  `fail_stale_jobs` failed it does nothing, so a summary is never paid for or stored twice.
- All the requests of one summary together have 480 s (`SUMMARY_TIMEOUT_SECONDS`), below ARQ's
  600 s job timeout; a slower model fails the job with `SUMMARY_TIMEOUT`.
- `BOOKCRUNCH_SUMMARY` picks the reduce step (`app/worker/summary_step.py`): `real` (the default)
  or `fake`, which returns a summary of exactly the target length from the notes' own words
  without an LLM call, for working on the API or the UI without a model. `FAKE_SUMMARY_DELAY=5`
  makes the fake wait, to see the job in the UI. The choice is in the worker because the summary
  is not part of the pipeline contract yet.

## Parsing

`parse_book()` (`backend/app/parsing/`) turns a stored EPUB or text-based PDF into a `ParsedBook`:
title, author, language and an ordered list of entries (front matter, chapters, back matter), each
with its paragraphs. The format is detected by file signature, not by extension. EPUB files are
read with `zipfile` and BeautifulSoup, PDF files with PyMuPDF. Chapters come from the table of
contents of the file (EPUB navigation, PDF outline), otherwise from heading patterns such as
"Chapter 7" or "Glava 3"; when nothing is found the book is split into parts of about 5,000 words.
The rules are in [`docs/contracts/parse_book.md`](docs/contracts/parse_book.md), the design in
[`docs/superpowers/specs/2026-11-23-parser-design.md`](docs/superpowers/specs/2026-11-23-parser-design.md).

`BOOKCRUNCH_PARSER=real` (the default) uses this parser; `fake` returns a small fixed book and is
meant for tests and for working on the API or the UI.

Result of uploading the three test books through the API and the worker (23.11.2026):

| Book | Format | Chapters | Front matter | Back matter | Words |
|---|---|---|---|---|---|
| Pride and Prejudice | EPUB | 61 | 2 | 0 | 125,920 |
| The Prince | PDF | 26 | 3 | 2 | 47,574 |
| Meditations | EPUB | 12 | 2 | 3 | 71,819 |

The limits of the parser are listed under [Known limitations](#known-limitations), with the other
limits of Track A.

## Deployment

Railway, as the mentors proposed: Caddy as the only public service in front of the frontend and
one backend service that runs the API and the worker together (a Railway volume can be attached to
one service only), plus PostgreSQL with pgvector and Redis. Every merge to `main` deploys. The
setup, the variables, troubleshooting and backups are in [docs/deploy.md](docs/deploy.md). The
worker dumps the database to the storage volume every day and keeps the newest 7 dumps
(`backend/app/worker/backup.py`, specification 4.5), because Railway's volume backups are not in
the plan the demo runs on. A trial restore of such a dump and plan B for the presentation (the
application on a developer's machine, from a dump, if Railway is not available) are under
"Backups" in the guide. The API writes no line per request (no access log), so the logs keep no
client addresses (specification 4.2). Deployed since 01.12.2026 at
<https://proxy-production-43ff3358.up.railway.app>; what has and has not been checked there is at
the top of the guide.

## Measured on the deployed application

On Railway, with the models named under LLM. The times of processing and of the summaries and the
costs are from the `jobs` and `llm_usage` tables for the three demo books, processed on
08.12.2026. The answers were timed on 09.12.2026: the 30 questions of
`backend/tests/fixtures/qa/questions.json`, asked one at a time, the whole request as seen from a
developer's machine.

| What | Measured | Target (specification 4.1) |
|---|---|---|
| Processing a book | 82 s (47,600 words), 173 s (71,800 words), 348 s (125,900 words) | under 10 minutes for about 100,000 words |
| A new 5-minute summary | 21 to 52 s | under 2 minutes |
| A new 15-minute summary | 91 to 234 s; three of six over the target (122, 130 and 234 s) | under 2 minutes |
| An answer to a question | median 3.3 s, 95th percentile 8.1 s, longest 17.3 s | under 15 s at the 95th percentile |
| Cost of processing a book | 0.007 to 0.022 USD | none; the limit is 0.35 USD per book |
| Cost of a book with its four summaries and the questions asked so far | 0.033 to 0.075 USD | none |

The longest answer was the first question after 27 hours in which the application had called no
model; the other 29 took 1.1 to 8.1 s. The application does not record the time of an answer
itself. The 30 questions cost 0.028 USD together.

Faithfulness of the 5-minute summaries of the demo books (FR-016): of 150 claims, 25 for every
book and language, 94.0 % are supported by the book, 6.0 % partly and none is unsupported. The
method, the claims and their labels are in the [report](docs/reports/faithfulness.md).

## Design decisions

- **Health check does not touch the database.** It tells whether the API process is alive; database
  and Redis readiness are checked by their own Compose health checks.
- **Code is not pip-installed in the image.** Only the dependencies are installed (from
  `pyproject.toml`); the code runs from `/app` via `PYTHONPATH`, so a code change rebuilds one
  small layer.
- **`next.config.ts` rewrites `/api` to `localhost:8000`.** Only used by `npm run dev`; in Docker
  Caddy sends `/api` to the backend before Next.js sees it.
- **Shared contract files are excluded from Ruff** until both developers agree to reformat them.
- **The worker makes the daily database dump itself** (`app/worker/backup.py`): `pg_dump` to the
  backend's volume at 03:00 UTC, the newest 7 kept. Railway's volume backups are only in its Pro
  plan. Rejected: a scheduled GitHub Actions workflow (the repository is public, so a dump with
  book text and password hashes would be protected by its encryption alone, and the database
  would have to stay reachable from the internet) and one more Railway service uploading to an
  S3 bucket (one more account to pay for). The dumps do not survive the loss of the Railway
  project; a manual copy before the feature freeze covers that (docs/deploy.md).
- **Demo books come from a script, not from an admin account** (`backend/scripts/seed_demo.py`,
  `app/worker/demo_seed.py`). They belong to a seed user `demo@bookcrunch.invalid` with a random
  password that is never shown; registration refuses the reserved `.invalid` domain, so nobody
  can log in as it, and the API lets nobody retry or delete a demo book. The script stores the
  books and queues the same jobs as an upload and a summary request, so demo books go through the
  same pipeline, checks and cost limit as any other book; it is idempotent and retries failures
  when run again. Rejected: an admin role in the API (a new permission model for one task) and
  loading prepared rows from a database dump (they would not match the current pipeline).
- **Data model in one module** (`backend/app/db/models.py`), one class per table of specification
  section 6.2. Allowed values (statuses, lengths, languages) are Python `StrEnum`s and VARCHAR
  columns with CHECK constraints, not PostgreSQL ENUM types, so adding a value does not need
  `ALTER TYPE`. Chapter kind and file format reuse the enums of the parser contract.
- **Everything derived from a book is deleted with it** by `ON DELETE CASCADE`, including the links
  between derived rows (chapter summaries, key ideas, citations). `llm_usage.job_id` is
  `SET NULL`, so cost records outlive jobs.
- **Links can never cross books.** Chunks, chapter summaries, key ideas and citations store
  `book_id` and point to their chapter, summary, question or chunk with a composite foreign key
  such as `(chapter_id, book_id) → chapters (id, book_id)` (`same_book()` in `models.py`). A bug
  that mixes IDs fails loudly instead of showing a passage of another user's book. Emails have a
  lower-case CHECK. See specification 1.2, Appendix D.
- **Rate limits are counters in Redis** (`backend/app/api/rate_limit.py`): `INCR` with an expiry
  set by the first request of a window (`SET ... EX NX`, which also works before Redis 7), in one
  transaction. No new library, and the limit holds across several API processes. Login is counted
  per client address, not per email, so nobody can lock another user out by guessing at their
  address. If Redis cannot be reached the request is let through: a Redis outage must not stop
  people from logging in. The log then names only the limit, never the address or user.
- **The upload limit counts started work, not requests.** It is checked before the request body
  is read and counted only after a book was queued, so a wrong file type or a file the user
  already uploaded does not use it up. Retry shares the limit; otherwise one file that always
  fails could be processed without end. Rejected alternative: counting every request, which is
  one step instead of two but blocks a user who stored nothing.
- **Questions** (`backend/app/api/questions.py`, pipeline contract 1.1, section 13): the API
  checks the book, the question and the rate limit, embeds the question (step `qa`), retrieves
  the 8 nearest passages and lets the model answer from them. Embedding, retrieval and answer are
  Track A's code, reached only through the getters of `app.pipeline`; `BOOKCRUNCH_EMBEDDINGS=fake`
  and `BOOKCRUNCH_QA=fake` work without any model. No transaction is open while a model works:
  retrieval runs in the session's own transaction (it needs `SET LOCAL hnsw.iterative_scan`),
  which is ended right after it, and the question and its citations are stored afterwards in one
  new transaction, only if `validate_answer()` accepts the answer. A ready book with a passage
  that has no embedding is refused with 409, because retrieval would not see that passage and the
  answer could wrongly be "the book does not answer this".
- **Questions are limited by a rate limit, not by the cost limit per book.** A question must not
  fail because processing the book was expensive (and the cost of questions must not block a
  later summary), so step `qa` is outside `BOOK_COST_LIMIT_USD`; every call is still recorded in
  `llm_usage`. 30 questions per user per hour cost at most about 0.12 USD with
  `google/gemma-4-31b-it`. The limit is counted when a question is accepted, in one step with the
  check, so questions sent at the same moment cannot pass it together; a question that fails
  afterwards still counts, as it may have cost something already.
- **The chapter reader is its own page**, `/books/<id>/chapters/<position>`, not part of the
  Contents tab. Specification 5.3 lists it as a page next to the book page, and the wireframe
  (8.1) shows a single column of text, which a list of chapters with tabs above it is not. Its
  own address can be shared and reloaded, and the browser's Back works. Key ideas (FR-009) and
  the entries of the Contents tab link to it. A citation link adds
  `?chunk=…&cite=…&quote=…&question=…`: the reader highlights that passage with the citation's
  number, marks the quote in it and scrolls to it. Rejected: the reader inside the Contents tab
  (the book's header and tabs would sit above every chapter, and a citation in the Ask tab would
  have to switch tabs and lose its place) and reading the quote from `GET /questions` by
  question ID (one more request for every citation, for text the link already has).
- **The quote is found with whitespace collapsed** (`frontend/src/lib/quote.ts`), exactly as
  `validate_answer()` checked it (pipeline contract 11, rule 5), and mapped back to the original
  text, so a quote that runs across the blank line between two paragraphs is marked in both. If
  it is still not found, the whole passage stays highlighted.
- **Back from the reader returns to the answer.** A citation link writes `#question-<id>` into the
  book page's address (`history.replaceState`) before the reader opens, and the reader's
  "Back to the answer" goes there; the book page opens the Ask tab at that answer. Next.js keeps
  the book page's state while the reader is open, so the Ask tab also remembers which answer was
  opened. The older `#chapter-<n>` anchor now only brings a reloaded book page to the chapter in
  the Contents tab.
- **Errors of a question: a toast only where asking again can help.** Section 8.3 asks for toasts
  with a retry action; the Ask tab uses one, with Try again, for `LLM_UNAVAILABLE`, a lost
  connection and a 500. The other errors (409 `BOOK_NOT_READY`, 429, `LLM_REQUEST_FAILED`, 422)
  stay on screen next to the question box instead, because they do not pass by themselves and a
  toast would disappear while the user reads "try again in 30 minutes". Either way the question
  stays in the box, as nothing was stored.
- **Retry queues the failed job again under the same ID** instead of creating a new job. The
  same file uploaded again only returns the failed book (de-duplication), so
  `POST /books/{id}/retry` is the only way to process it again. If the job cannot be queued
  (Redis is away, or ARQ still holds an earlier delivery of the job that may have no tries left),
  the book goes back to `failed` with its old error and the answer is 503, so the retry can be
  repeated. Before writing `failed` the API reads the job again: if the worker started it after
  all, nothing is overwritten. A book whose job is still `queued` can also be retried; that only
  hands the job to the queue again and rescues a book left `processing` by an API that stopped
  between saving and enqueuing.
- **Migrations are checked in CI.** `tests/db` applies all migrations to an empty database, runs
  `alembic check` (fails if a model changed without a migration) and checks the constraints.
- **Books processed before chunking and chapter notes existed (issue #32).** Until 28.11.2026
  `process_book` only parsed a book and marked it `ready`. Such a book could not get a summary
  (`NO_CHAPTER_NOTES`) and could not be processed again, because a retry takes only a failed
  book. Migration `0003` marks every `ready` book without chunks, or with a chapter that should
  have notes and has none, as `failed` with `BOOK_NEEDS_REPROCESSING`; the book page then shows
  why and offers Retry, which does what is missing. Only databases from week 1 have such books;
  the deployed one does not. Rejected: a retry that also takes a `ready` book, with a 409 for
  its summary and a button on the Summary tab (new API and UI for books that no version of the
  application makes any more); only deleting old databases (the dead end stays in the code).
- **The output language is one choice, kept in the browser** (`frontend/src/lib/output-language.ts`;
  rule 3 of the decision on answer languages, confirmed by the mentors). The Summary tab and the
  Ask tab show the same choice of English or Montenegrin: changing it in one changes it in the
  other. It is stored in `localStorage`, so it is remembered between visits and is the same for
  every book; before the first choice it is English. The language is never taken from the
  question. Rejected: a choice per tab, as before (a Montenegrin summary was followed by an
  English answer unless the user chose again); a choice per book (the language belongs to the
  reader, not to the book); and a column on `users` (a migration and an endpoint for something
  only the interface uses). The price is that the choice does not follow the user to another
  browser. `frontend/e2e/output-language.spec.ts` checks it.

## Known limitations

What the application does not do, or does only in part, at the feature freeze (11.12.2026). The
measurements are in the [Q&A evaluation](docs/reports/week3-qa.md), the
[faithfulness evaluation](docs/reports/faithfulness.md) and the
[cost per book](docs/reports/faithfulness/cost_per_book.md).

### Platform (Track B)

- A 15-minute summary can take longer than the 2 minutes the specification asks for: three of the
  six demo summaries did (Measured above).
- Logging out removes the session cookie in the browser; the token itself is not revoked and
  stays valid until it expires, 24 hours after logging in.
- The uploaded book files are not in the daily database dump. A restored copy has every processed
  book, with its text, summaries and answers, but a book that was not parsed yet needs its file
  again.
- On Railway the API and the worker run in one service, so they are scaled together.
- The rate limit windows are fixed, so a client can send up to twice the limit around the moment
  a window ends. Uploads sent at the same moment can also go over the upload limit by a few,
  because the limit is checked before the upload and counted after it.
- When the LLM provider is over its limit or overloaded, a call is tried 3 times within 6 seconds
  and the job 3 times, 30 s and then 60 s apart (`LLM_RETRY_DELAY_SECONDS` in
  `backend/app/worker/jobs.py`), so the last try starts a full minute after the one before it and
  a per-minute limit has freed up by then. With 5 s and 10 s, as for other errors, a book failed
  within a minute (issue #33). While the job waits, the book page shows its stage and the progress
  stands still. A provider that stays unavailable for about two minutes still fails the book with
  "The AI service is not available at the moment"; notes that are already written are kept, so
  pressing Retry continues with the remaining chapters. Not done: throttling the requests to a
  configured limit of the provider (specification 11.3), which helps only where the limit is
  known and low (a free tier), and keeping the finished parts of a summary between the tries of
  its job: a summary starts from the beginning on every try.
- The question history returns the latest 100 questions of a book, without paging. An answer is
  not streamed: the user waits for the whole answer (specification 4.1: under 15 seconds).

### Parser, pipeline and evaluations (Track A)

**Parser**

- Scanned PDFs (pictures of pages without text) are not supported; there is no OCR. The job fails
  with `NO_TEXT_LAYER`.
- PDFs with several columns per page may be read in the wrong order.
- Poetry line breaks are lost: a poem may come out as one paragraph (or one paragraph per indented
  line in PDFs).
- A hyphen at the end of a line, followed by a lower-case letter, is treated as a word break and
  removed ("well-" + "known" becomes "wellknown").
- Footnotes are dropped, so they are not part of the summary or the answers.
- In PDFs, paragraphs without an indent or blank space between them can be merged into one.
- Tables are turned into plain text.
- PDFs without a chapter outline are split by heading patterns and font size, so chapters may be
  wrong or fall back to "Part N".
- When the table of contents has parts with named chapters under them ("Part I" with "The Storm",
  "The Calm"), each part can become one long entry.
- An unnumbered section after the last numbered chapter, such as "Conclusion", is marked as back
  matter.
- The printed table of contents is detected heuristically: an unusual one may remain in the text,
  and a list of short lines that end with numbers (a chronology) may be dropped with it.
- A "Prologue" or "Epilogue" that is not in the book's table of contents does not start its own
  section.
- A damaged PDF that PyMuPDF can repair is parsed without an error, possibly with pages missing.
- The language is taken from the file's metadata; PDFs often have none, and then it is unknown.
- A file without a title in its metadata gets its title from the file name, not from the text of
  the book.

**Chunking**

- Sentences are found by a simple rule and a list of abbreviations. An abbreviation that is not on
  the list ("Adm. Nelson") can move a chunk boundary. No text is lost, but a passage can start or end
  in the middle of a thought.
- Chunks follow paragraphs, not meaning: a long dialogue is cut every 350 to 500 words, so one scene
  can be split between two passages.

**Chapter notes and summaries**

- The length of a summary is a soft rule: a summary outside ±15 % of its target is kept with a
  warning in the log, because models do not count words exactly.
- Sized for small models: every request fits an 8K context (6,000 tokens of input, at most 1,100
  words of output), so long chapters are summarised in sections and 15-minute summaries in groups,
  which means more requests and some loss between the levels.
- A 5-minute summary in Montenegrin sometimes fails at the first try with `SUMMARY_INVALID` (a
  chapter left out, or an answer cut off) ([#60](https://github.com/DinoDj123/bookcrunchai/issues/60)).
  Asking again makes it. Nothing of a summary is kept between tries, so a failed try is paid for
  again.
- Faithfulness is measured, completeness is not: whether a summary leaves out something important
  was not checked.

**Questions and citations**

- Retrieval misses chapters that are mostly dialogue: for *Pride and Prejudice*, 3 of 7 answerable
  test questions did not find their chapter among the 8 passages, and the answer was a refusal.
- A quote must be verbatim. A nearly verbatim one (a word changed, words left out) is rejected
  together with its statement, so a right answer can become "the book does not appear to answer
  this question" (3 of 21 test questions).
- The check proves that a quote is in its passage, not that it supports the statement: 6 of the 31
  kept statements were not, or only partly, supported by their quote.
- No distance threshold: every question reaches the model, including questions the book cannot
  answer. The model refused all 9 of those in the test.
- Montenegrin: questions find passages in an English book, but they are about 0.1 farther away (by
  cosine distance) than English questions. Answers and summaries are in Latin script but can contain
  Croatian words and calques ("tisuća", "vanjski", "nećete manjkati") and, rarely, an ekavian form.

**Evaluation**

- Small samples: 150 claims (25 per book and language) for faithfulness and 30 questions (21
  answerable) for Q&A. One claim moves a group by 4 points, so the differences between books and
  between the languages are not significant.
- The Q&A evaluation ran locally with `gemma3:12b` and `bge-m3` in Ollama, not with the Gemma 4
  models of the deployed application. On Railway the 30 questions were timed, but their answers were
  not graded again.
- The claims were labelled by the two developers, not by independent readers. Each summary was
  generated once, with one pair of models.
- No other models were compared on the same books.

### Open issues at the freeze

- A question asked in Montenegrin with the answer language English is answered in Montenegrin (3
  times out of 3 on Railway, 10.12.2026); a question in English with the answer language
  Montenegrin works. Until it is fixed, ask in the language chosen for the answer
  ([#83](https://github.com/DinoDj123/bookcrunchai/issues/83)).
- One test question that the book answers is refused on Railway, as in the week 3 evaluation:
  Lady Catherine's demand in *Pride and Prejudice*, chapter LVI
  ([#78](https://github.com/DinoDj123/bookcrunchai/issues/78)).
- The three Montenegrin 15-minute summaries of the demo books are shorter than their target by
  more than 15 % (15.2 %, 16.5 % and 17.2 % short). They are kept, because the length is a soft
  rule (Track A above, specification FR-008); the six 5-minute summaries are all within ±15 %.
- The Montenegrin 5-minute summary can fail at the first try
  ([#60](https://github.com/DinoDj123/bookcrunchai/issues/60), Track A above).
