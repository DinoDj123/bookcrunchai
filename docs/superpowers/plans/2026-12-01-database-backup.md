# Daily Database Dump Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The worker dumps the database to the backend's volume every day and keeps the newest 7 dumps (specification 4.5), because Railway's Hobby plan has no volume backups.

**Architecture:** One ARQ cron task in `backend/app/worker/backup.py` starts `pg_dump` as a subprocess, writes to a partial file on the storage volume and renames it only after a good dump. The function that starts `pg_dump` is a parameter, so the tests need neither `pg_dump` nor a database. The backend image gets `postgresql-client-18`.

**Tech Stack:** Python 3.12, ARQ cron, asyncio subprocess, SQLAlchemy `make_url`, `pg_dump` 18, pytest.

**Spec:** `docs/superpowers/specs/2026-12-01-database-backup-design.md`

## Global Constraints

- Track B files only: `backend/app/worker/`, `backend/tests/worker/`, `backend/Dockerfile`, `docs/deploy.md`, `README.md`. No shared contract file, no Track A file.
- No new settings and no new Python dependency.
- The database password never appears in a log line or in process arguments.
- `backup_database` never raises: a failed dump is logged and the worker goes on.
- Automated tests start no real `pg_dump` and need no database.
- Ruff (`ruff check .`, `ruff format --check .`) and the whole pytest suite pass, run in Docker (Python 3.12).

## Review Focus

- A `DATABASE_URL` whose password has percent-encoded characters (`p%40ss`): `pg_dump` must get the decoded password (`p@ss`).
- A `DATABASE_URL` without a port: no `PGPORT` is set, so `pg_dump` uses its default.
- `pg_dump` missing from the image or not startable (`OSError`): logged, no file left, no exception.
- The storage directory has no `backups` directory yet (first run on a new volume): it is created.
- A file in `backups` that is not one of our dumps (`notes.txt`): never removed by the clean-up.

Each has its test in Task 1.

---

### Task 1: The backup task and its tests

**Files:**
- Create: `backend/app/worker/backup.py`
- Create: `backend/tests/worker/test_backup.py`
- Modify: `backend/app/worker/settings.py` (the `cron_jobs` line and the imports)

**Interfaces:**
- Produces:
  - `BACKUP_DIR_NAME = "backups"`, `KEEP_DUMPS = 7`, `BACKUP_HOUR_UTC = 3`, `DUMP_TIMEOUT_SECONDS = 300`
  - `@dataclass(frozen=True) class DumpResult: returncode: int; message: str`
  - `RunDump = Callable[[Path, dict[str, str]], Awaitable[DumpResult]]`
  - `connection_environment(database_url: str) -> dict[str, str]`
  - `async run_pg_dump(target: Path, environment: dict[str, str]) -> DumpResult`
  - `async make_backup(storage_dir: Path, database_url: str, *, run_dump: RunDump = run_pg_dump, now: datetime | None = None) -> Path | None`
  - `async backup_database(ctx: dict[str, Any]) -> str | None` (the cron task; returns the dump's file name)

- [ ] **Step 1: Write the failing tests** in `backend/tests/worker/test_backup.py`

A helper `fake_dump(content: bytes = b"dump", returncode: int = 0)` returns a `RunDump` that writes `content` to `target`, records `(target, environment)` in a list and returns `DumpResult(returncode, "boom" if returncode else "")`. `NOW = datetime(2026, 12, 1, 3, 0, 5, tzinfo=UTC)`, `URL = "postgresql+asyncpg://user:secret@db.internal:5432/railway"`.

```python
def test_connection_environment_from_the_three_url_forms():
    for scheme in ("postgresql+asyncpg", "postgresql", "postgres"):
        assert connection_environment(f"{scheme}://user:secret@db.internal:5432/railway") == {
            "PGHOST": "db.internal", "PGPORT": "5432", "PGUSER": "user",
            "PGPASSWORD": "secret", "PGDATABASE": "railway",
        }

def test_connection_environment_decodes_the_password():
    assert connection_environment("postgres://user:p%40ss@h/d")["PGPASSWORD"] == "p@ss"

def test_connection_environment_without_a_port_sets_no_pgport():
    assert "PGPORT" not in connection_environment("postgres://user:secret@h/d")

async def test_a_good_dump_gets_its_name_in_the_backups_directory(tmp_path):
    # the backups directory does not exist yet
    path = await make_backup(tmp_path, URL, run_dump=fake_dump(), now=NOW)
    assert path == tmp_path / "backups" / "bookcrunch_20261201_030005.dump"
    assert path.read_bytes() == b"dump"
    assert list((tmp_path / "backups").glob("*.partial")) == []

async def test_pg_dump_gets_the_connection_in_its_environment(tmp_path):
    # the recorded target ends with ".dump.partial"; the recorded environment equals
    # connection_environment(URL); "secret" is in no part of str(target)

async def test_a_failed_dump_leaves_no_file_and_keeps_the_old_ones(tmp_path, caplog):
    # one old dump exists; run_dump returns returncode 1
    # -> None, the old dump is still there, no .partial, no new .dump,
    #    "boom" is in caplog.text and "secret" is not

async def test_an_empty_dump_is_a_failed_dump(tmp_path):
    # fake_dump(content=b"") with returncode 0 -> None, nothing new in backups

async def test_a_dump_that_cannot_start_is_logged_not_raised(tmp_path, caplog):
    # run_dump raises OSError("pg_dump not found") -> None, no file, message in caplog.text

async def test_only_the_newest_seven_dumps_stay(tmp_path):
    # 8 old dumps bookcrunch_20261120_030000.dump .. bookcrunch_20261127_030000.dump,
    # then one good run at NOW -> exactly 7 files, the two oldest are gone, NOW's is there

async def test_clean_up_removes_old_partial_files_and_nothing_else(tmp_path):
    # backups has "bookcrunch_20261130_030000.dump.partial" and "notes.txt" before a good run
    # -> the partial is gone, notes.txt is still there

def test_the_worker_runs_the_backup_every_day_at_three_utc():
    job = next(j for j in WorkerSettings.cron_jobs if j.name == "cron:backup_database")
    assert (job.hour, job.minute, job.run_at_startup) == (3, 0, False)
```

- [ ] **Step 2: Run them and see them fail**

Run (from `backend/`, in the backend image): `pytest tests/worker/test_backup.py -q`
Expected: collection error, `No module named 'app.worker.backup'`.

- [ ] **Step 3: Implement `backend/app/worker/backup.py`**

  - `connection_environment`: `sqlalchemy.engine.make_url`; keys only for the parts the URL has.
  - `run_pg_dump`: `asyncio.create_subprocess_exec("pg_dump", "--format=custom", "--no-owner", "--file", str(target), env={**os.environ, **environment}, stdout=DEVNULL, stderr=PIPE)`; `asyncio.wait_for(process.communicate(), DUMP_TIMEOUT_SECONDS)`; on timeout kill the process and return `DumpResult(-1, "pg_dump did not finish in 300 seconds")`. `message` is the decoded stderr, stripped.
  - `make_backup`, in this order: create the directory; remove `bookcrunch_*.dump.partial`; run the dump to `<name>.partial` inside `try/except Exception`; a non-zero code, an exception or an empty or missing file → remove the partial, `logger.error` with the code and message, return `None`; otherwise rename, remove all but the newest `KEEP_DUMPS` of `bookcrunch_*.dump` (sorted by name), `logger.info` with the name and size, return the path.
  - `backup_database`: `make_backup(Path(ctx["storage_dir"]), get_settings().database_url)`; returns the name or `None`.

- [ ] **Step 4: Register the cron task** in `backend/app/worker/settings.py`:
  `cron(backup_database, hour=BACKUP_HOUR_UTC, minute=0)` after `fail_stale_jobs`, and mention the task in the module docstring.

- [ ] **Step 5: Run the tests, then Ruff**

Run: `pytest tests/worker/test_backup.py -q && ruff check . && ruff format --check .`
Expected: 11 passed; Ruff clean.

- [ ] **Step 6: Commit**

```bash
git add backend/app/worker/backup.py backend/app/worker/settings.py backend/tests/worker/test_backup.py
git commit -m "Dump the database to the storage volume every day and keep the newest 7"
```

### Task 2: `pg_dump` 18 in the backend image, tried with a real dump and restore

**Files:**
- Modify: `backend/Dockerfile` (a new `RUN` before `COPY pyproject.toml`)

- [ ] **Step 1: Install the client**

```dockerfile
# pg_dump for the daily database dump (app/worker/backup.py). From PostgreSQL's own repository:
# pg_dump must not be older than the server, Railway's database is PostgreSQL 18, and Debian 13
# has only 17.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates postgresql-common \
    && /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y \
    && apt-get install -y --no-install-recommends postgresql-client-18 \
    && rm -rf /var/lib/apt/lists/*
```

- [ ] **Step 2: Build and check the version**

Run: `docker build -t bookcrunch-backup-check backend && docker run --rm bookcrunch-backup-check pg_dump --version`
Expected: `pg_dump (PostgreSQL) 18.x`.

- [ ] **Step 3: Whole test suite in that image** against a throwaway PostgreSQL (not the dev stack).
Expected: all tests pass.

- [ ] **Step 4: Real dump and restore in the Railway rehearsal** (PostgreSQL 18, Redis 8.2, the backend as root with the volume, as in docs/deploy.md): process one test book, run `backup_database` once by hand in the backend container, restore the dump into a new empty database with `pg_restore --no-owner`, and compare the row count of every table with the original. Repeat the dump against PostgreSQL 17 (Docker Compose's version). Remove the rehearsal stack afterwards.
Expected: a `bookcrunch_*.dump` owned by root in `/data/storage/backups`, equal row counts in every table, the same on 17.

- [ ] **Step 5: Commit**

```bash
git add backend/Dockerfile
git commit -m "Install pg_dump 18 in the backend image for the daily dump"
```

### Task 3: The guide

**Files:**
- Modify: `docs/deploy.md` (the Backups section; the plans list in the status block)
- Modify: `README.md` (the Deployment paragraph, one sentence)
- Modify: `docs/superpowers/specs/2026-12-01-database-backup-design.md` (the approval line, and what the hand run showed)

- [ ] **Step 1: Rewrite the Backups section** with, in this order: what is dumped, when, where and how many are kept; what is not (the book files, anything outside Railway); how to see that it ran (the log line, `ls` in a shell); restoring from a shell in the `backend` service (`pg_restore --clean --if-exists --no-owner -d "$DATABASE_URL" <file>`, only with the application idle, and one trial restore after the first deployment); the manual copy to a developer's machine before 11.12.2026 (`docker run --rm postgres:18 pg_dump -Fc "<public address>" > file`); Railway's volume backups as the replacement on the Pro plan. Only commands that were run in Task 2 are written as tried; the Railway-only ones are marked as not tried.

- [ ] **Step 2: Commit, push, open the pull request** (base `main`; it contains #38's commit until that is merged).

```bash
git add docs README.md
git commit -m "Describe the daily database dump and its restore in the Railway guide"
```
