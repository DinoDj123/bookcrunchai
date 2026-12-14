# Deploying bookcrunch.ai on Railway

The mentors proposed [Railway](https://railway.com) for the demo (specification 5.5, Appendix E).
Railway builds the services from the Dockerfiles in this repository and deploys `main` on every
push. Docker Compose (`docker-compose.yml`) is for local development only.

> **Status (10.12.2026): deployed, and every requirement FR-001 to FR-016 tried on it.** The
> application runs at <https://app.bookcrunch.online> (since 14.12.2026; Railway's own address
> <https://proxy-production-43ff3358.up.railway.app> still works), in the Railway project
> `bookcrunch`, since 01.12.2026. On 10.12.2026 `backend` runs `main` at `2452aaf` (the merge of
> #82) and `frontend` at `c704cb3` (the merge of #80; the merges after it changed nothing in
> `frontend/`), by Railway's list of deployments.
>
> **Checked on Railway (10.12.2026):**
>
> - **A light check after each merge that deployed `backend`**, #76 (`918a1f3`) and #82
>   (`2452aaf`): the deployment succeeded, `/api/v1/health` and the pages `/` and `/login` answer
>   200, a test account logs in (`/auth/login`, `/auth/me`), the three demo books are `ready`, and
>   the log of the new deployment shows the API and the worker started, with no error. After #76
>   a question about *Meditations* was answered in 4.2 s with 2 citations, and the backend log had
>   no access-log line (the access log is off since #76, specification 4.2). After #82 a PDF
>   without a title in its metadata kept the title of its upload (`bez-poglavlja`, not a UUID;
>   issue #74) and was ready in 20 s; the test book was deleted afterwards.
> - **FR-001 to FR-016 through the API** (`backend` at `918a1f3`, two new accounts, one book of
>   each kind; the steps and the results are outside the repository, in the walkthrough notes of
>   10.12.2026). Everything behaved as the specification says, except the language of an answer:
>   a question in Montenegrin with the answer language English was answered in Montenegrin, 3
>   times out of 3 (issue #83, FR-011). Measured on the way: *The Prince* (PDF, 47,574 words)
>   processed in 113 s, with no page number, running footer or hyphen split left in the chapter
>   text; a scanned PDF failed in 4 s with `NO_TEXT_LAYER`; the same file uploaded again returned
>   the same book and no new job; the 5-minute summary in 33 s (English) and 34 s (Montenegrin,
>   at the first try this time, issue #60), and in 0.6 s when asked again, with no new usage;
>   answers in 1.7 to 9.5 s, and a refusal in 1.1 s; another user's book and its questions 404; a
>   PDF without chapters split into Part 1 to 3 with `chapters_detected = false`. Cost: 0.0237 USD
>   for *The Prince* with both 5-minute summaries and 8 questions, 0.0022 USD for the book without
>   chapters. Not covered by the API: what only the browser shows (redirects, labels, the reader
>   and its highlighted quote, the counter of the question box).
> - **The time of an answer** (09.12.2026): 30 questions about the three demo books, 3.3 s as a
>   median and 8.1 s at the 95th percentile, measured from a developer machine over the whole
>   request (specification 4.1). The first question after a day without use took 17.3 s, so ask
>   one question before a demo.
>
> **Checked on Railway (07–08.12.2026):**
>
> - **The demo flow with real models** (`npm run e2e:live`, README "Check of the deployed
>   application"; two runs with *Meditations*, `main` at `27cfe94`): registration, the upload,
>   processing in 66 and 89 s, the 5-minute summary in English, three questions with their
>   citations opened in the reader, and a refusal of a question the book does not answer. The
>   5-minute summary in Montenegrin failed at the first try in both runs and was made at the
>   second (issue #60). The book cost 0.025 USD.
> - **Writing to the volume.** It is mounted at `/data/storage` (434 MB, 13% used). Book files
>   uploaded on 01.12.2026 were still there on 08.12.2026, after the deployments in between, next
>   to the daily dumps (Backups below).
> - **A merge to `main` deploys by itself.** The merge of #58 (`27cfe94`, 07.12.2026) deployed
>   `backend` and `frontend`. Railway skips a service whose files did not change: the merge of #61
>   deployed only `frontend`, and the merge of #62 (only `docker-compose.yml`) none.
> - **The variables in the dashboard** of `backend`, `proxy` and `frontend` are the ones in
>   Variables below (compared on 08.12.2026; of the secrets and the addresses only that they are
>   set, and that `DATABASE_URL` has a host on the private network).
>
> **Not checked on Railway yet:** a restore on Railway itself (on 08.12.2026 the daily dumps were
> checked and a dump from Railway was restored on a developer machine: Backups below); a job
> interrupted by a deployment (Deploying below); the settings of the services other than the
> variables (the pre-deploy command, the health check); and the demo flow (`npm run e2e:live`)
> on the version of the freeze: it last ran on 08.12.2026, before #76, #80 and #82.
>
> Three other Railway projects are also connected to the repository. Each has one service,
> `bookcrunchai`, built from the repository root, which fails on every push: those are the red
> Railway statuses on `main`. They are not the application, and whoever created them can delete
> them.
>
> Before the deployment the same images, commands and variables were run once on a developer
> machine (30.11.2026), with a second Caddy in place of Railway's edge and fake chapter notes and
> summaries: the migration as a pre-deploy step, registration, upload, a summary, a crash of the
> worker and a redeploy all behaved as described here, also on the versions Railway's templates
> run (PostgreSQL 18, Redis 8.2; Docker Compose uses 17 and 7). The daily database dump and its
> restore were tried the same way on 01.12.2026 (Backups below). The statements about Railway
> below were checked against its documentation on 30.11.2026.
>
> Who pays for the Railway project is open (specification Appendix E, question #9). What the
> answer has to allow for (Railway's plans on 30.11.2026):
>
> - **Not the unverified "Limited Trial":** its services have restricted outbound network access,
>   and the worker calls OpenRouter. The full Trial is 5 USD once, for at most 30 days, with 5
>   services and 3 volumes per project: exactly what this setup uses.
> - **Hobby:** 5 USD a month with 5 USD of usage included. Our own estimate for three small
>   services, PostgreSQL and Redis is 7 to 15 USD a month, by Railway's rates for memory and CPU.
> - **Railway's volume backups** are listed only from the Pro plan up, so the application makes
>   its own daily database dump (see Backups below).
>
> The service names below (`proxy`, `frontend`, `backend`, `Postgres`, `Redis`) are the ones this
> guide assumes; if a service gets another name, change the variables that refer to it.

## The services

| Service | Built from | Public | Notes |
|---|---|---|---|
| `proxy` | `proxy/Dockerfile` (Caddy) | **yes**, the only one | `/api/*` to `backend`, everything else to `frontend`. One origin for the browser, so the session cookie works as locally. |
| `frontend` | `frontend/Dockerfile` (Next.js) | no | |
| `backend` | `backend/Dockerfile` | no | **The API and the worker in one service** (`backend/run_api_and_worker.sh`), with the volume for the uploaded book files. |
| `Postgres` | Railway's pgvector template | no | PostgreSQL with the `vector` extension. |
| `Redis` | Railway's Redis | no | The job queue. |

**Why the API and the worker are one service:** a Railway volume can be attached to one service
only. The API stores the uploaded file and the worker reads it, so both must run where the volume
is. The script starts both processes and stops the container when either of them stops, so
Railway restarts the whole service. Rejected alternatives: the files in PostgreSQL or in object
storage (S3), which would change the data model and the upload; and a separate worker with its own
copy of the file, which is impossible without shared storage. Consequence: the API and the worker
are restarted and scaled together, which is fine for the demo.

**Why Caddy stays in front:** without it the frontend and the API would be on two Railway
domains, and the session cookie and the API calls would need cross-origin settings (CORS,
`SameSite=None`). With Caddy everything stays as it is locally.

**Why the dashboard and not a config file:** Railway's `railway.json` / `railway.toml` (Config as
Code) is deprecated, new services cannot use it, and it stops being read on 2027-01-01. Its
replacement (`.railway/railway.ts`, applied with the Railway CLI) is newer than this project
needs. The settings below are few, so they are set by hand once and written down here.

## Setting up the project (once)

1. Create a project on Railway and connect the GitHub repository `DinoDj123/bookcrunchai`.
   Railway lists only repositories on whose account its GitHub app is installed, so the owner of
   the repository installs the app and gives it access to this repository; being a collaborator
   is not enough. Both developers link their GitHub account to a Railway account and are members
   of the project: a push by someone without a linked account is not deployed until a member
   approves it in the dashboard.
2. **Postgres:** add the **pgvector** template ("Deploy pgvector" in the template list), not the
   plain PostgreSQL database: the first migration runs `CREATE EXTENSION vector`. The template
   names its service `pgvector`; rename it to `Postgres`.
3. **Redis:** add a Redis database. Name it `Redis`.
4. **backend:** a new service from the GitHub repository.
   - Settings → Source: **root directory `/backend`**, branch `main`.
   - Settings → Deploy: **custom start command** `bash run_api_and_worker.sh`, **pre-deploy
     command** `alembic upgrade head`, **healthcheck path** `/api/v1/health`.
   - A **volume** mounted at **`/data/storage`**.
   - Variables: see the table below.
5. **frontend:** a new service from the repository, **root directory `/frontend`**. Variable
   `PORT=3000`.
6. **proxy:** a new service from the repository, **root directory `/proxy`**. Variables below.
   Settings → Networking: **Generate domain** with target port **8080**. That address
   (`https://<name>.up.railway.app`) is the application.
   **Custom domain:** on the same screen, **Custom Domain** `app.bookcrunch.online`, port **8080**.
   Railway shows a CNAME (`app` → `<name>.up.railway.app`) and a TXT record
   (`_railway-verify.app`); both go into Cloudflare, which holds the DNS of `bookcrunch.online`, as
   **DNS only** (grey cloud). Our Railway plan allows one custom domain per service, so the root
   domain `bookcrunch.online` is not on Railway: it is the landing page on Netlify (repository
   `darisvelovic11/bookcrunch-landing`; `@` → `apex-loadbalancer.netlify.com`,
   `www` → `bookcrunch.netlify.app`). The session cookie has no `Domain` attribute, so an address
   change means logging in again; nothing in the code or the CORS settings depends on the domain,
   because Caddy serves the pages and `/api` from one origin.
7. Optional: in each of the three services from the repository set **watch paths**
   (`/backend/**`, `/frontend/**`, `/proxy/**`), so a push rebuilds only the services whose files
   changed.

### Variables

`${{Service.VARIABLE}}` is Railway's reference to another service's variable; Railway fills in the
value. Secrets are set only in Railway, never in the repository.

**backend**

| Variable | Value |
|---|---|
| `ENVIRONMENT` | `production`: the session cookie becomes Secure and a real `JWT_SECRET` is required. |
| `JWT_SECRET` | A new random string: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL_PRIVATE}}`: the address on the private network. In the pgvector template `DATABASE_URL` is the public address (through Railway's TCP proxy), unlike in Railway's own PostgreSQL template; check in the service's Variables tab that the one used here has a host ending in `.railway.internal`. Railway gives `postgres://...` or `postgresql://...`; the backend switches either to the asyncpg driver itself. |
| `REDIS_URL` | `${{Redis.REDIS_URL}}` |
| `STORAGE_DIR` | `/data/storage` (the volume) |
| `PORT` | `8000`. The proxy expects the API on this port. |
| `RAILWAY_RUN_UID` | `0`. Railway mounts volumes as root and the image runs as a non-root user, which could not write to the volume otherwise. |
| `RAILWAY_DEPLOYMENT_DRAINING_SECONDS` | `10`. Time between SIGTERM and SIGKILL when a deployment is replaced; Railway's default is 0, which kills the API and the worker at once. Both stopped cleanly within a second in the local run. |
| `BOOKCRUNCH_PARSER` | `real` |
| `BOOKCRUNCH_CHUNKER`, `BOOKCRUNCH_NOTES`, `BOOKCRUNCH_SUMMARY` | `real`, which is also the default. `BOOKCRUNCH_EMBEDDINGS` and `BOOKCRUNCH_QA` are not set on Railway and are `real` by default, so the questions are answered by the model. Neither may be `fake` there. |
| `LLM_BASE_URL` | `https://openrouter.ai/api/v1`. Railway has no GPU, so the models run at OpenRouter, a hosted provider of open-weight models (specification 5.5), not in Ollama. |
| `LLM_API_KEY` | An OpenRouter key made for the demo only, with a credit limit set on the key in OpenRouter. Not a developer's own key. |
| `LLM_MODEL_FAST` | `google/gemma-4-26b-a4b-it` (chapter notes) |
| `EMBEDDING_MODEL` | `baai/bge-m3` (embeddings of the chunks and of the questions, FR-010), through the same OpenRouter key. Railway's Trial has room for 5 services and all 5 are used, so bge-m3 does not run in Ollama as one more service. |
| `EMBEDDING_PROVIDER` | `DeepInfra`. OpenRouter serves bge-m3 from more than one provider; fixing one gives the chunks and the questions vectors from the same server. If it is down, embedding and questions fail until it is back or the value is changed; after a change, check a question on a demo book. OpenRouter then answers 404 "No endpoints found", which the embedder tries again and reports as `LLM_UNAVAILABLE`. A misspelt name gets the same answer and fails the same way, so check it with `python scripts/llm_smoke.py embedding`. |
| `LLM_MODEL_STRONG` | `google/gemma-4-31b-it` (book summary). Both are the models of the first measurements (30.11.2026). Every model named here needs a price in `backend/config/prices.json`; without one the book fails with `LLM_REQUEST_FAILED` before any call. |
| `LLM_MAX_CONCURRENCY` | `2`: parallel requests to the model in the worker. The default in the code is 5. |
| `BOOK_COST_LIMIT_USD`, `NOTES_BUDGET_TOKENS`, `LLM_CONTEXT_TOKENS` | `0.35`, `6000` and `8192`: set on Railway to the same values as the defaults in the code (`.env.example`). |

**proxy**

| Variable | Value |
|---|---|
| `SITE_ADDRESS` | `:8080`. Railway's edge handles HTTPS and sends plain HTTP to this port. |
| `PORT` | `8080` |
| `API_UPSTREAM` | `backend.railway.internal:8000` |
| `FRONTEND_UPSTREAM` | `frontend.railway.internal:3000` |
| `TRUSTED_PROXIES` | `0.0.0.0/0 ::/0` |
| `CLIENT_IP_HEADER` | `X-Real-IP` |

The last two give the API the client's real address for the rate limits. Every request reaches
the proxy through Railway's edge, which replaces `X-Real-IP` with the client's address; without
them all users would share the edge's address and one limit.

**frontend:** `PORT=3000`.

## Deploying

A merge to `main` deploys by itself. For the `backend` service Railway builds the image, runs
`alembic upgrade head` (pre-deploy), and only if that succeeds starts the new version and waits
for `/api/v1/health`. A failed build or migration leaves the previous version running.

Every deployment of `backend` interrupts the application for a short time: only one deployment
can have the volume mounted, so Railway stops the old one before the new one is up, even with a
health check. Railway's documentation does not say how long the gap is, nor whether the old
deployment comes back if the new one fails its health check, so watch the first deployments. A
job interrupted by a deployment is meant to be tried again by the new worker (up to 3 tries), and
one left as "running" is marked failed by `fail_stale_jobs` twelve minutes after it started, so
the user can retry it. This was not tried in the local run: do not merge while a book is being
processed for the demo.

Check afterwards:

```bash
curl -i https://app.bookcrunch.online/api/v1/health      # 200 {"status":"ok"}
```

Then open the address in a browser, register and upload a small EPUB.

**Once, after the embedding stage is deployed** (and again after a change of `EMBEDDING_MODEL`):
the books that are already `ready` have no embeddings, so questions about them would find no
passage. Set `EMBEDDING_MODEL` and `EMBEDDING_PROVIDER` first, then from a shell in the `backend`
service (`railway ssh`):

```bash
python scripts/llm_smoke.py embedding      # 1024 dimensions, the fixed provider
python scripts/embed_existing_books.py     # embeds every ready book that has no embeddings
```

The script embeds those books itself and prints each one (about 0.002 USD for the largest test
book); nothing is parsed again and no notes are written again. No book changes its status: a book
whose embedding fails stays `ready` with its summaries, is listed at the end with the reason, and
the script ends with exit code 1. Questions about it are refused until it has every vector; run
the script again to continue.

## If something goes wrong

Each service has its logs in the dashboard (Deployments → View logs). The `backend` logs show the
API and the worker together. The API writes no line per request (`--no-access-log`, so that client
addresses are not kept; specification 4.2), and neither does the proxy: the logs have start-up
messages, warnings, errors with their tracebacks and the worker's lines for every job.

- **`backend` restarts in a loop with a `JWT_SECRET` error:** the variable is missing or too short.
- **Upload fails with "Permission denied" under `/data/storage`:** `RAILWAY_RUN_UID=0` is missing.
- **Pre-deploy fails with `extension "vector" is not available`:** the database is the plain
  PostgreSQL template, not pgvector.
- **Chapter notes fail with a connection error to OpenRouter:** the account is on the Limited
  Trial, which restricts outbound network access. Check the settings with one real call from a
  shell in the service: `railway ssh`, then `python scripts/llm_smoke.py`.
- **The proxy answers 502:** `API_UPSTREAM` / `FRONTEND_UPSTREAM` do not match the service names,
  or `PORT` is missing on `backend` or `frontend`. The private network works only between services
  of the same project and environment, and only at runtime, not during a build.
- **Going back:** Deployments → an earlier deployment → Redeploy. This does not undo database
  migrations; a migration is undone from a shell in the service (`railway ssh`, then
  `alembic downgrade -1`), and only after checking what that migration's downgrade deletes.

## Backups

Specification 4.5 asks for a daily database dump. Railway's own volume backups are listed only
from the Pro plan up (its pricing page, 30.11.2026), so the application makes the dump itself and
does not depend on the plan.

**What happens.** Every day at 03:00 UTC the worker runs `pg_dump`
(`backend/app/worker/backup.py`) and writes the whole database to
`/data/storage/backups/bookcrunch_<date>_<time>.dump` on the volume of the `backend` service. The
newest 7 dumps are kept. A dump that fails leaves no file and removes none of the older ones; the
log then has a line starting with `Database dump failed`. A dump cut short by a deployment is
made again by the new worker about a minute after it starts (`cron:backup_database() try=2` in
the log). The hour is UTC whatever time zone the service is in.

**What is not covered.**

- The uploaded book files. They are only on the volume (specification 4.5). The dump has the
  chapters, chunks and summaries of every processed book; the file is needed again only to process
  a book from the start.
- The loss of the whole Railway project. The dumps are on a volume of the same project, so they
  help after a bad migration or a mistaken deletion, and nothing more. Hence the copy below.

**Seeing that it ran.** In the `backend` logs, shortly after 03:00 UTC:
`← cron:backup_database ● 'bookcrunch_20261201_030000.dump'`. A dump that failed also ends with
a `← cron:backup_database ●` line, but without a file name and after a `Database dump failed`
line. Or from a shell in the service (`railway ssh`): `ls -la /data/storage/backups`.

**A dump right now,** for example before merging a migration, from a shell in the service:

```bash
python -c "import asyncio; from app.worker.backup import backup_database; print(asyncio.run(backup_database({'storage_dir': '/data/storage'})))"
```

It prints the name of the new file. The dump counts as one of the 7 that are kept: with seven on the
volume already, the oldest one is removed.

**Restoring.** From a shell in the `backend` service, while nobody is using the application.
Everything written after the dump is lost, so make "a dump right now" first: it keeps the state
you are about to replace.

```bash
ls /data/storage/backups
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "DROP SCHEMA public CASCADE" -c "CREATE SCHEMA public"
pg_restore --no-owner --single-transaction --exit-on-error -d "$DATABASE_URL" /data/storage/backups/<file>
alembic upgrade head
```

The schema is emptied first because `pg_restore --clean` drops only what the dump knows: a table
added by a migration after the dump makes it fail half-way. `--single-transaction` makes the
restore all or nothing; if it fails the database stays empty, and it can be run again with the
same or another dump. `alembic upgrade head` brings a dump made before a migration up to the
schema the code expects, and does nothing otherwise. Sessions stay valid.

Tried on 01.12.2026 on a developer machine against PostgreSQL 18, with the application running
and without restarting it afterwards: after lost rows and a table added by a later migration, the
restore gave the same number of rows in every table as before, and the book and its chapters were
served again; a dump made at the first migration was restored and migrated to the current schema;
a file that is not a dump changed nothing.

**Checked against Railway on 08.12.2026.** The volume had seven dumps, one for each night from
02.12 to 08.12 (642 KB to 1.9 MB), and the log of each of those nights has the
`← cron:backup_database ● '<file>'` line and no `Database dump failed`. The dump of 08.12 was
copied to a developer machine (the same SHA-256 on both sides) and `pg_restore --list` shows all
12 tables. It is older than the demo library, so the restore was tried with "a dump right now"
(`bookcrunch_20261208_163203.dump`, 6.2 MB, written in about a second), by the steps above, in a
Compose project of its own on a developer machine:

| Database | Result |
|---|---|
| PostgreSQL 17.12 with pgvector 0.8.7 (`pgvector/pgvector:0.8.7-pg17`, the image of `docker-compose.yml`) | Restored without an error by the `pg_restore` 18.7 of the backend image; `alembic upgrade head` had nothing to do. |
| PostgreSQL 18.7 with pgvector 0.8.7 (`pgvector/pgvector:0.8.7-pg18`, the versions on Railway) | The same. |

On both, every table had the same number of rows and the same content as production at the time
of the dump (an MD5 over all rows of each table, compared with a read-only query on production).
The application started on the restored database: a new account, the three demo books, all 12
summaries from the cache without a new job and every chapter in the reader, and on 17 also the
earlier questions with their citations. So a dump of Railway's PostgreSQL 18 restores into the
PostgreSQL 17 of `docker-compose.yml`, and the compose file does not have to change for it. (The
18 image would also need the data volume mounted at `/var/lib/postgresql` instead of
`/var/lib/postgresql/data`: with the present mount it does not start.) Not tried: a restore on
Railway itself, and a new question on the restored copy, which would call the paid models.

**A copy outside Railway,** before the feature freeze (11.12.2026) and before anything risky. On a
developer's machine with Docker and the Railway CLI; add `-p <project ID>` to `railway` in a folder
that is not linked to the project. Both ways were tried on 08.12.2026.

A dump the worker made, from the volume, in Git Bash. As base64 text, because a binary file sent
through `railway ssh` on Windows may arrive damaged; the two checksums must be the same:

```bash
railway ssh -e production -s backend -- "sha256sum /data/storage/backups/<file>"
railway ssh -e production -s backend -- "base64 -w0 /data/storage/backups/<file>" | tr -d '\r\n' | base64 -d > <file>
sha256sum <file>
```

A new dump straight from the database, through its public address (the `Postgres` service; its
public networking has to be on), in PowerShell or any shell on Linux or macOS. `railway run` gives
the container the connection variables of the `Postgres` service, so the address and the password
are not typed anywhere:

```powershell
railway run --no-local -e production -s Postgres -- docker run --rm -e PGHOST -e PGPORT -e PGUSER -e PGPASSWORD -e PGDATABASE -e "PGOPTIONS=-c default_transaction_read_only=on" -v "${PWD}:/out" postgres:18 pg_dump --format=custom --no-owner --file /out/bookcrunch_copy.dump
docker run --rm -v "${PWD}:/out" postgres:18 pg_restore --list /out/bookcrunch_copy.dump
```

The second command checks the file: it lists what the dump has. `pg_dump` writes the file itself
on purpose: redirecting its output with `>` in Windows PowerShell re-encodes the binary dump, and
`pg_restore` then rejects the file (tried on 01.12.2026 against a local database). The file has
email addresses, password hashes and the text of the books: keep it out of the repository and
delete it after the presentation.

**Plan B: the application on a developer's machine, from a dump.** For the presentation, if
Railway is not available. Tried on 08.12.2026 on Windows with Docker Desktop, beside the
developer's own Compose stack, which keeps running.

1. Have a dump on the machine (above), taken after the last change to the demo library.
2. Save this as `docker-compose.restore.yml` in the folder with the dump, outside the repository.
   Only the application is published, on port 8097, so nothing collides with the developer's own
   stack:

   ```yaml
   services:
     proxy:
       ports: !override
         - "8097:80"
       environment:
         # Behind a Cloudflare tunnel: the visitor's address as Cloudflare itself reports it.
         CLIENT_IP_HEADER: CF-Connecting-IP
     postgres:
       ports: !reset []
       healthcheck:
         # Over TCP: while the image creates a new database it answers on the socket only.
         test: ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
     redis:
       ports: !reset []
   ```

3. In PowerShell, in the repository on the current `main`, with its `.env`. For a copy that is
   reached through a tunnel, `.env` has `ENVIRONMENT=production` and a new random `JWT_SECRET`
   (Variables above): the session cookie is then Secure, and nobody can sign a session with the
   secret of `.env.example`. `<folder>` is the folder from step 2:

   ```powershell
   $o = "<folder>\docker-compose.restore.yml"
   docker compose -p bookcrunch-restore -f docker-compose.yml -f $o up -d --wait postgres redis
   docker compose -p bookcrunch-restore -f docker-compose.yml -f $o run --rm --no-deps -v "<folder>:/backups:ro" api sh -c 'pg_restore --no-owner --single-transaction --exit-on-error -d postgresql://$POSTGRES_USER:$POSTGRES_PASSWORD@postgres:5432/$POSTGRES_DB /backups/<file>'
   docker compose -p bookcrunch-restore -f docker-compose.yml -f $o run --rm --no-deps api alembic upgrade head
   docker compose -p bookcrunch-restore -f docker-compose.yml -f $o up -d --wait
   ```

   The application is then at <http://localhost:8097>. The database of a new project is empty, so
   the schema is not emptied first; to restore again, remove the project (below) and start over.

4. A public address for it, with a Cloudflare quick tunnel (`cloudflared`, no account needed). It
   prints an `https://<words>.trycloudflare.com` address, which lasts until the command is stopped
   and is a new one at every start:

   ```powershell
   cloudflared tunnel --url http://localhost:8097
   ```

   Tried on 08.12.2026 with `cloudflared` 2026.12.0, in a browser, with fake models: without a
   session the address ends on the log-in page; registering, logging out and in again; the demo
   library and the four summaries of a demo book; the reader from a key idea and from the
   contents; a reload that keeps the session; an upload, its summary, a question and its citation
   in the reader. The cookie is Secure and httpOnly on the tunnel's host name, `http://` is
   redirected to `https://`, and an API request took about 140 ms (25 ms on localhost). The API
   sees the visitor's own address, so the rate limits count per visitor. `CLIENT_IP_HEADER` in
   step 2 is what makes that address trustworthy: with the default header (`X-Forwarded-For`) a
   visitor can send any address and so avoid the limits on registering and logging in, while
   Cloudflare refuses a request that brings its own `CF-Connecting-IP` (403). The same `.env`
   also works on `http://localhost:8097` in Chromium, although the cookie is Secure.

These four commands took 29 seconds, with the images already in Docker's build cache; copying the
dump took 6 seconds from the volume and 22 seconds with `pg_dump`. The first build of the images
on a machine was not measured: build them the day before (the same `docker compose ... build`).

**Tried again on 09.12.2026, with real models,** on `localhost:8097` without the tunnel, from a
dump taken with `pg_dump` the same evening (7.5 MB, 28 seconds). The four commands took 54 seconds,
after a build of 16 seconds from Docker's cache. An account that was registered on Railway before
the dump logged in on the copy with its password and found its 30 questions with their citations;
all 12 summaries of the demo books came from the cache without a new job. Then, with every
`LLM_*` and `EMBEDDING_*` variable of the `backend` service in `.env` and `BOOKCRUNCH_QA=real`,
three new questions of `backend/tests/fixtures/qa/questions.json` were answered in 3.5 to 6.4
seconds: two with quotes from the chapter the question expects (one answer in Montenegrin) and
one, which the book does not answer, refused. The copy was removed afterwards, and the `.env`
with the key deleted.

- **Works without any model** (`.env` as in `.env.example`): a new account, the library, the
  summaries that are in the dump, the chapter reader, the costs and the earlier questions with
  their citations.
- **A new question, a new summary or a new upload calls the models,** so `.env` needs the values
  of the `backend` service on Railway (Variables above): `LLM_BASE_URL`, `LLM_API_KEY`,
  `LLM_MODEL_FAST`, `LLM_MODEL_STRONG`, `EMBEDDING_MODEL` and `EMBEDDING_PROVIDER`, and
  `BOOKCRUNCH_QA=real` (not `fake`). The embedding model and its provider must be
  the ones that made the vectors in the dump, or a question finds the wrong passages. Questions
  were tried with real models on 09.12.2026 (above); a new summary and a new upload were not.
  That `.env` then holds the provider's key: Git ignores the file, and the key is taken out of it
  again after the presentation.
- **The book files are not in the dump.** Every book in the dump of 08.12 is already chunked, so
  nothing reads them: a failed book that is retried continues from its stored chunks (tried, with
  fake notes). Only a book that failed before it was parsed would need its file.
- **Not tried:** real models through the tunnel, a file near the 50 MB upload limit through the
  tunnel, and more than one visitor at a time.

Removing it, always with `-p bookcrunch-restore`: without the project name the same command
removes the developer's own stack and its volumes.

```powershell
docker compose -p bookcrunch-restore -f docker-compose.yml -f $o down -v
```

**On the Pro plan** Railway's volume backups can replace all of this, and they cover the book
files as well: the **Backups** tab of a service with a volume, a **daily** schedule on `Postgres`
and on `backend` (Railway keeps daily backups for 6 days). A restore is staged as a new volume and
applied with Deploy; backups can be restored only within the same project and environment.

## Before the presentation (14.12.2026)

- The demo books are processed in advance (specification 5.5), so the presentation does not
  depend on the provider's rate limits. From a shell in the `backend` service (`railway ssh`):
  `python scripts/seed_demo.py --wait`. It adds The Prince, Meditations and Pride and Prejudice to
  the demo library, waits until the worker has processed them, then has all four summaries of
  each made (5 and 15 minutes, English and Montenegrin) and waits for those too. This calls the
  model, so `LLM_*` must be set; expect roughly 0.1 USD per book. If the shell disconnects, run it
  again: it adds nothing twice, picks up where things stand, and queues failed books and
  summaries again (once per run). Run it again after a deployment that adds a processing stage
  (for example embeddings), so the demo books get it too.
- Feature freeze on 11.12.2026: after it, only fixes are merged to `main`, because every merge
  deploys. After each merge, wait for the deployment (`railway deployment list ... -s backend`)
  and do the light check of the Status above: health, the two pages, a log-in, the demo books
  `ready`, the new deployment's log without errors. No merge on the day of the presentation.
