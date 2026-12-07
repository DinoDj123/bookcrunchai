# Daily database dump on Railway — design

Approved by Daris Velović on 01.12.2026 (option 1: the worker writes the dump to the backend's
volume). Track B.

## Intent

Specification 4.5 asks for a "daily database dump of the demo database". The guide planned to use
Railway's volume backups, but Railway lists those only from the Pro plan up and the project will
most likely run on Hobby (docs/deploy.md, Appendix E question #9). The dump therefore has to be
made by the application itself. What it is for: getting the demo database back after a bad
migration or a mistaken deletion before the presentation on 14.12.2026.

## Goals

- One dump of the whole database every day, without anyone doing anything.
- The newest 7 dumps are kept; older ones are removed.
- A written, tried way to restore a dump.
- Works the same in Docker Compose and on Railway, so it can be tried before Railway exists.

## Non-goals

- Copies outside Railway made automatically. One manual copy before the feature freeze is a step
  in the guide.
- A backup of the uploaded book files: they stay on the volume only, as 4.5 says.
- Encrypting the dumps, a restore command of our own, anything in the user interface.

## Anti-goals

- A dump that failed half-way looking like a good one, or pushing a good one out of the newest 7.
- The database password in a log line or in the arguments of a process.
- A failed or slow dump stopping the worker or a book that is being processed.

## Approaches

1. **Chosen: the worker writes the dump to the backend's volume.** No new secrets, accounts or
   services, the dump travels only over the private network, and it can be tried locally now. It
   does not survive the loss of the whole Railway project, which 4.5 does not ask for; the earlier
   script for a virtual machine (`scripts/backup_db.sh`, removed with the move to Railway) also
   kept its 7 dumps on the same host.
2. A scheduled GitHub Actions workflow that dumps over the database's public address and keeps the
   encrypted dump as an artifact. Outside Railway and only one file, but the repository is public,
   so a dump with book text, email addresses and password hashes would be protected by its
   encryption alone (4.2: uploaded books are never shared); the database password would also live
   in GitHub's secrets, which only the repository's owner can set, and the database would have to
   stay reachable from the internet (5.5: the proxy is the only public service).
3. One more Railway service on a schedule that uploads the dump to an S3 bucket. The cleanest
   separation, but one more account and one more "who pays" question.

## Design

- **Where the code is:** `backend/app/worker/backup.py`, with one ARQ cron task
  `backup_database`, registered in `WorkerSettings.cron_jobs` next to `fail_stale_jobs`. It runs
  every day at 03:00 UTC. ARQ runs a cron task in one worker only, so two workers would not make
  two dumps.
- **The dump:** `pg_dump` in the custom format (`-Fc`, compressed, restored with `pg_restore`)
  with `--no-owner`, started as a subprocess without a shell, so the worker keeps serving its
  other jobs. Host, port, user, password and database name come from `DATABASE_URL` and are given
  to `pg_dump` in its environment (`PGHOST`, `PGPASSWORD`, …), never as arguments.
- **Where the dumps are:** `<STORAGE_DIR>/backups/bookcrunch_<YYYYMMDD_HHMMSS>.dump` (UTC), on
  the volume the book files are on. Nothing in the application lists the storage directory, and
  the API serves no files from it.
- **Never a bad dump:** `pg_dump` writes to `<name>.partial`; the file gets its real name only
  when `pg_dump` ended with 0 and the file is not empty. Otherwise the partial file is removed,
  the error is logged (the exit code and `pg_dump`'s own message, which has no password in it)
  and the older dumps are left alone. The task never raises.
- **The newest 7:** after a good dump, the files matching `bookcrunch_*.dump` are sorted by name
  and all but the newest 7 are removed. Partial files left by a killed worker are removed at the
  start of the next run.
- **The image:** `backend/Dockerfile` installs `postgresql-client-18` from PostgreSQL's own
  package repository (Debian 13 has only 17, and `pg_dump` must not be older than the server;
  Railway's template runs 18, and 18 also dumps the 17 used locally). The image grows by about
  87 MB (803 to 890 MB).
- **No new settings:** the hour and the number of kept dumps are constants in `backup.py`. The
  task also runs in Docker Compose, where it writes to the `book_files` volume; harmless.
- **Tests** (pytest, no real `pg_dump`, no database: the function that starts `pg_dump` is a
  parameter): the name and place of the dump; the password is in the environment and not in the
  arguments, also for a `postgres://` and a `postgresql+asyncpg://` URL; a failing or empty dump
  leaves no file and keeps the old ones; only the newest 7 stay; left-over partial files are
  removed.
- **Tried by hand, with the real `pg_dump`,** in the local rehearsal of the Railway setup
  (PostgreSQL 18): a dump of a database with a processed book, restored into an empty database
  with `pg_restore`, and the row counts of every table compared. CI cannot do this: its runner has
  no `pg_dump` 18. Done on 01.12.2026: equal row counts in all 12 tables; a restore with
  `--clean --if-exists` into the emptied live database with the application running; a dump with a
  wrong password logged and left no file; ARQ fired the task from its schedule; a dump of
  PostgreSQL 17 as the image's non-root user.
- **The guide** (`docs/deploy.md`, Backups): how the dump is made, how to restore one from a shell
  in the `backend` service (`pg_restore --clean --if-exists --no-owner`), the manual copy to a
  developer's machine before the feature freeze (`pg_dump` through the database's public address),
  and Railway's volume backups as what replaces all this on the Pro plan.

- **After review (01.12.2026):**
  - `make_backup` also catches file errors (a volume that is full, read-only or not writable):
    they are logged with the same `Database dump failed` line instead of leaving the task with an
    exception. How `pg_dump` is started (no password among the arguments, killed when it does not
    finish) has tests of its own, with the start of the process replaced.
  - The restore in the guide no longer uses `pg_restore --clean --if-exists`: that drops only
    what the dump knows, so a table added by a migration after the dump made it fail half-way
    (tried). The guide empties the schema, restores in one transaction and runs
    `alembic upgrade head`.
  - The copy outside Railway lets `pg_dump` write the file into a mounted folder: redirecting its
    output with `>` in Windows PowerShell re-encodes the dump and `pg_restore` rejects it (tried).
  - Done afterwards, at Daris's request: a dump interrupted by a stopping worker is made again by
    the next one (the cron task has two tries, and `pg_dump` is killed when the task is
    cancelled), and the worker's time zone is set to UTC, so the hour does not depend on the
    machine. Tried with ARQ and Redis in a container set to another time zone: the task fired at
    the UTC hour, SIGTERM to the worker ended `pg_dump`, and a second worker made the dump as
    `try=2` about a minute later (ARQ holds a cancelled cron task for 60 seconds).
  - Left as they are, for a later decision: `pg_dump` is started without `--no-password`; `PG*` variables of the worker's environment reach
    `pg_dump`; a hand-made file named `bookcrunch_<anything>.dump` in the backups directory
    counts as one of the 7; the test with `notes.txt` covers the clean-up of partial files only.

## Left to the builder

The exact names inside `backup.py`, the log messages, and the wording of the guide.
