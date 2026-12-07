"""The daily database dump (specification 4.5, docs/deploy.md).

Railway's Hobby plan has no volume backups, so the worker makes the dump itself: once a day
pg_dump writes the whole database to the storage volume, next to the uploaded book files, and the
newest KEEP_DUMPS dumps are kept. A dump is restored by hand with pg_restore (docs/deploy.md).

The uploaded book files are not in the dump. They live only on the volume.
"""

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.engine import make_url

from app.core.config import get_settings

logger = logging.getLogger(__name__)

BACKUP_DIR_NAME = "backups"  # inside the storage directory
KEEP_DUMPS = 7
BACKUP_HOUR_UTC = 3  # when the application is least likely to be in use
# The demo database is small; a dump that takes this long is stuck.
DUMP_TIMEOUT_SECONDS = 300

DUMP_PATTERN = "bookcrunch_*.dump"
PARTIAL_SUFFIX = ".partial"


@dataclass(frozen=True)
class DumpResult:
    returncode: int
    message: str  # what pg_dump wrote to its error output


# Starts pg_dump writing to the given file, with the connection in the given environment.
# A parameter of make_backup, so the tests need neither pg_dump nor a database.
RunDump = Callable[[Path, dict[str, str]], Awaitable[DumpResult]]


def connection_environment(database_url: str) -> dict[str, str]:
    """The connection as the environment variables pg_dump reads.

    The password must not be an argument: arguments are visible to every process in the container
    and end up in error messages. Only the parts the URL has are set; pg_dump has its own
    defaults for the rest.
    """
    url = make_url(database_url)
    parts = {
        "PGHOST": url.host,
        "PGPORT": str(url.port) if url.port else None,
        "PGUSER": url.username,
        "PGPASSWORD": url.password,
        "PGDATABASE": url.database,
    }
    return {name: value for name, value in parts.items() if value}


async def run_pg_dump(target: Path, environment: dict[str, str]) -> DumpResult:
    """One pg_dump of the whole database in the custom format (compressed, for pg_restore).

    A subprocess without a shell, so the worker keeps running its other jobs meanwhile.
    --no-owner: the dump can be restored by whichever user the target database has.
    """
    process = await asyncio.create_subprocess_exec(
        "pg_dump",
        "--format=custom",
        "--no-owner",
        "--file",
        str(target),
        env={**os.environ, **environment},
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, errors = await asyncio.wait_for(process.communicate(), DUMP_TIMEOUT_SECONDS)
    except TimeoutError:
        process.kill()
        await process.wait()
        return DumpResult(-1, f"pg_dump did not finish in {DUMP_TIMEOUT_SECONDS} seconds")
    except asyncio.CancelledError:
        # The worker is stopping (a deployment). pg_dump must not go on writing without it; the
        # partial file is removed by the next run, which ARQ starts in the new worker.
        process.kill()
        raise
    return DumpResult(process.returncode or 0, errors.decode(errors="replace").strip())


async def make_backup(
    storage_dir: Path,
    database_url: str,
    *,
    run_dump: RunDump = run_pg_dump,
    now: datetime | None = None,
) -> Path | None:
    """Dump the database into <storage_dir>/backups and return the new file, or None if the dump
    failed. Never raises: a failed dump is logged and the older dumps stay as they are.
    """
    try:
        return await _make_backup(storage_dir, database_url, run_dump, now or datetime.now(UTC))
    except OSError as error:  # the volume is full, read-only or not writable for this user
        _log_failure(-1, f"{type(error).__name__}: {error}")
        return None


def _log_failure(code: int, message: str) -> None:
    # One line for every kind of failure, so there is one thing to look for in the log
    # (docs/deploy.md). pg_dump's own message and a file error name the host, the database or a
    # path, never the password.
    logger.error("Database dump failed (code %s): %s", code, message or "empty dump")


async def _make_backup(
    storage_dir: Path, database_url: str, run_dump: RunDump, taken_at: datetime
) -> Path | None:
    backups = storage_dir / BACKUP_DIR_NAME
    backups.mkdir(parents=True, exist_ok=True)
    # Left by a worker that was stopped in the middle of a dump.
    for leftover in backups.glob(DUMP_PATTERN + PARTIAL_SUFFIX):
        leftover.unlink(missing_ok=True)

    final = backups / f"bookcrunch_{taken_at:%Y%m%d_%H%M%S}.dump"
    # Written under another name first: a dump that failed half-way must never look like a good
    # one, and must not push a good one out of the newest KEEP_DUMPS.
    partial = final.with_name(final.name + PARTIAL_SUFFIX)
    try:
        result = await run_dump(partial, connection_environment(database_url))
    except Exception as error:  # e.g. pg_dump is not installed
        result = DumpResult(-1, f"{type(error).__name__}: {error}")

    if result.returncode != 0 or not partial.is_file() or partial.stat().st_size == 0:
        partial.unlink(missing_ok=True)
        _log_failure(result.returncode, result.message)
        return None
    partial.rename(final)

    # The names sort by time, so everything before the newest KEEP_DUMPS is old.
    for old in sorted(backups.glob(DUMP_PATTERN))[:-KEEP_DUMPS]:
        old.unlink(missing_ok=True)
    logger.info("Database dump saved: %s (%d bytes)", final.name, final.stat().st_size)
    return final


async def backup_database(ctx: dict[str, Any]) -> str | None:
    """The cron task (WorkerSettings.cron_jobs). Returns the name of the new dump."""
    path = await make_backup(Path(ctx["storage_dir"]), get_settings().database_url)
    return path.name if path else None
