# Deploying bookcrunch.ai on Railway

The mentors proposed [Railway](https://railway.com) for the demo (specification 5.5, Appendix E).
Railway builds the services from the Dockerfiles in this repository and deploys `main` on every
push. Docker Compose (`docker-compose.yml`) is for local development only.

> **Status (30.11.2026): not deployed yet.** Nothing in this document has been run on Railway.
> The same images, commands and variables were run once on a developer machine (30.11.2026), with
> a second Caddy in place of Railway's edge and fake chapter notes and summaries: the migration as
> a pre-deploy step, registration, upload, a summary, a crash of the worker and a redeploy all
> behaved as described here, also on the versions Railway's templates run (PostgreSQL 18,
> Redis 8.2; Docker Compose uses 17 and 7). The daily database dump and its restore were tried
> the same way on 01.12.2026 (Backups below). Those runs could not cover the build on Railway, its
> private network, the permissions on the volume, or a real call to OpenRouter from Railway. The statements about Railway below were checked against its documentation on the same
> day.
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
| `LLM_BASE_URL` | `https://openrouter.ai/api/v1`. Railway has no GPU, so the models run at OpenRouter, a hosted provider of open-weight models (specification 5.5), not in Ollama. |
| `LLM_API_KEY` | An OpenRouter key made for the demo only, with a credit limit set on the key in OpenRouter. Not a developer's own key. |
| `LLM_MODEL_FAST` | `google/gemma-4-26b-a4b-it` (chapter notes) |
| `LLM_MODEL_STRONG` | `google/gemma-4-31b-it` (book summary). Both are the models of the first measurements (30.11.2026). Every model named here needs a price in `backend/config/prices.json`; without one the book fails with `LLM_REQUEST_FAILED` before any call. |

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
curl -i https://<name>.up.railway.app/api/v1/health      # 200 {"status":"ok"}
```

Then open the address in a browser, register and upload a small EPUB.

## If something goes wrong

Each service has its logs in the dashboard (Deployments → View logs). The `backend` logs show the
API and the worker together.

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
log then has a line starting with `Database dump failed`.

**What is not covered.**

- The uploaded book files. They are only on the volume (specification 4.5). The dump has the
  chapters, chunks and summaries of every processed book; the file is needed again only to process
  a book from the start.
- The loss of the whole Railway project. The dumps are on a volume of the same project, so they
  help after a bad migration or a mistaken deletion, and nothing more. Hence the copy below.

**Seeing that it ran.** In the `backend` logs, shortly after 03:00 UTC:
`← cron:backup_database ● 'bookcrunch_20261201_030000.dump'`. Or from a shell in the service
(`railway ssh`): `ls -la /data/storage/backups`.

**A dump right now,** for example before merging a migration, from a shell in the service:

```bash
python -c "import asyncio; from app.worker.backup import backup_database; print(asyncio.run(backup_database({'storage_dir': '/data/storage'})))"
```

**Restoring.** From a shell in the `backend` service, while nobody is using the application:

```bash
ls /data/storage/backups
pg_restore --clean --if-exists --no-owner -d "$DATABASE_URL" /data/storage/backups/<file>
alembic upgrade head    # only if a migration was added after the dump was made
```

This replaces every table with what the dump has, so everything written after the dump is lost;
sessions stay valid. Tried on 01.12.2026 on a developer machine against PostgreSQL 18, with the
application running: all tables emptied, then restored, with the same number of rows in every
table as before and the book, its chapters and its summary served again. Not tried on Railway:
do one trial restore after the first deployment.

**A copy outside Railway,** before the feature freeze (11.12.2026) and before anything risky. On a
developer's machine with Docker, through the database's public address (the `Postgres` service,
Variables, `DATABASE_URL`; its public networking has to be on):

```bash
docker run --rm postgres:18 pg_dump --format=custom --no-owner "<public DATABASE_URL>" > bookcrunch_copy.dump
```

Not tried against Railway. The file has email addresses, password hashes and the text of the
books: keep it out of the repository and delete it after the presentation.

**On the Pro plan** Railway's volume backups can replace all of this, and they cover the book
files as well: the **Backups** tab of a service with a volume, a **daily** schedule on `Postgres`
and on `backend` (Railway keeps daily backups for 6 days). A restore is staged as a new volume and
applied with Deploy; backups can be restored only within the same project and environment.

## Before the presentation (14.12.2026)

- The demo books are processed in advance (specification 5.5), so the presentation does not
  depend on the provider's rate limits.
- Feature freeze on 11.12.2026: after it, only fixes are merged to `main`, because every merge
  deploys.
