"""The daily database dump (app.worker.backup). No real pg_dump and no database: the function
that starts pg_dump is a parameter, and the tests pass one that only writes a file."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.worker import backup
from app.worker.backup import (
    DumpResult,
    RunDump,
    connection_environment,
    make_backup,
    run_pg_dump,
)
from app.worker.settings import WorkerSettings

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 1, 3, 0, 5, tzinfo=UTC)
URL = "postgresql+asyncpg://user:secret@db.internal:5432/railway"

Calls = list[tuple[Path, dict[str, str]]]


def fake_dump(content: bytes = b"dump", returncode: int = 0, calls: Calls | None = None) -> RunDump:
    """Stands in for pg_dump: writes `content` to the target and ends with `returncode`."""

    async def run(target: Path, environment: dict[str, str]) -> DumpResult:
        if calls is not None:
            calls.append((target, environment))
        target.write_bytes(content)
        return DumpResult(returncode, "boom" if returncode else "")

    return run


def old_dump(backups: Path, day: int) -> Path:
    backups.mkdir(exist_ok=True)
    path = backups / f"bookcrunch_202611{day:02d}_030000.dump"
    path.write_bytes(b"old")
    return path


def names(directory: Path) -> list[str]:
    return sorted(path.name for path in directory.iterdir())


@pytest.fixture
def logged_errors(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What the backup logs as errors. Recorded here and not with caplog: the migrations of the
    test database configure logging from alembic.ini, which switches the loggers that already
    exist off."""
    logged: list[str] = []
    monkeypatch.setattr(
        backup.logger, "error", lambda message, *args: logged.append(message % args)
    )
    return logged


@pytest.mark.parametrize("scheme", ["postgresql+asyncpg", "postgresql", "postgres"])
def test_connection_environment_from_the_three_url_forms(scheme: str) -> None:
    assert connection_environment(f"{scheme}://user:secret@db.internal:5432/railway") == {
        "PGHOST": "db.internal",
        "PGPORT": "5432",
        "PGUSER": "user",
        "PGPASSWORD": "secret",
        "PGDATABASE": "railway",
    }


def test_connection_environment_decodes_the_password() -> None:
    assert connection_environment("postgres://user:p%40ss@h/d")["PGPASSWORD"] == "p@ss"


def test_connection_environment_without_a_port_sets_no_pgport() -> None:
    assert "PGPORT" not in connection_environment("postgres://user:secret@h/d")


async def test_a_good_dump_gets_its_name_in_the_backups_directory(tmp_path: Path) -> None:
    # The backups directory does not exist yet, as on a new volume.
    path = await make_backup(tmp_path, URL, run_dump=fake_dump(), now=NOW)

    assert path == tmp_path / "backups" / "bookcrunch_20261201_030005.dump"
    assert path.read_bytes() == b"dump"
    assert names(tmp_path / "backups") == ["bookcrunch_20261201_030005.dump"]


async def test_pg_dump_gets_the_connection_in_its_environment(tmp_path: Path) -> None:
    calls: Calls = []

    await make_backup(tmp_path, URL, run_dump=fake_dump(calls=calls), now=NOW)

    [(target, environment)] = calls
    assert target.name == "bookcrunch_20261201_030005.dump.partial"
    assert environment == connection_environment(URL)
    assert "secret" not in str(target)


async def test_a_failed_dump_leaves_no_file_and_keeps_the_old_ones(
    tmp_path: Path, logged_errors: list[str]
) -> None:
    old = old_dump(tmp_path / "backups", 30)

    path = await make_backup(tmp_path, URL, run_dump=fake_dump(returncode=1), now=NOW)

    assert path is None
    assert names(tmp_path / "backups") == [old.name]
    assert logged_errors == ["Database dump failed (code 1): boom"]


async def test_an_empty_dump_is_a_failed_dump(tmp_path: Path) -> None:
    path = await make_backup(tmp_path, URL, run_dump=fake_dump(content=b""), now=NOW)

    assert path is None
    assert names(tmp_path / "backups") == []


async def test_a_dump_that_cannot_start_is_logged_not_raised(
    tmp_path: Path, logged_errors: list[str]
) -> None:
    async def cannot_start(target: Path, environment: dict[str, str]) -> DumpResult:
        raise OSError("pg_dump not found")

    path = await make_backup(tmp_path, URL, run_dump=cannot_start, now=NOW)

    assert path is None
    assert names(tmp_path / "backups") == []
    assert logged_errors == ["Database dump failed (code -1): OSError: pg_dump not found"]


async def test_only_the_newest_seven_dumps_stay(tmp_path: Path) -> None:
    for day in range(20, 28):  # 8 old dumps, 20.11 to 27.11
        old_dump(tmp_path / "backups", day)

    await make_backup(tmp_path, URL, run_dump=fake_dump(), now=NOW)

    assert names(tmp_path / "backups") == [
        *(f"bookcrunch_202611{day}_030000.dump" for day in range(22, 28)),
        "bookcrunch_20261201_030005.dump",
    ]


async def test_a_failed_dump_removes_no_old_dump(tmp_path: Path) -> None:
    for day in range(20, 28):
        old_dump(tmp_path / "backups", day)

    await make_backup(tmp_path, URL, run_dump=fake_dump(returncode=1), now=NOW)

    assert len(names(tmp_path / "backups")) == 8


async def test_clean_up_removes_old_partial_files_and_nothing_else(tmp_path: Path) -> None:
    backups = tmp_path / "backups"
    backups.mkdir()
    (backups / "bookcrunch_20261130_030000.dump.partial").write_bytes(b"half")
    (backups / "notes.txt").write_text("not ours")

    await make_backup(tmp_path, URL, run_dump=fake_dump(), now=NOW)

    assert names(backups) == ["bookcrunch_20261201_030005.dump", "notes.txt"]


def test_the_worker_runs_the_backup_every_day_at_three_utc() -> None:
    job = next(job for job in WorkerSettings.cron_jobs if job.name == "cron:backup_database")

    assert (job.hour, job.minute, job.run_at_startup) == (3, 0, False)
    # ARQ reads the hour in the worker's time zone, which is the machine's unless it is set.
    assert WorkerSettings.timezone is UTC


def test_a_backup_cancelled_by_a_stopping_worker_gets_a_second_try() -> None:
    # A deployment stops the worker; ARQ cancels the running task and leaves it queued for the
    # next worker, which runs it only if the task has a try left. ARQ gives a cron task one.
    job = next(job for job in WorkerSettings.cron_jobs if job.name == "cron:backup_database")

    assert job.max_tries == 2


async def test_a_storage_directory_that_cannot_be_written_is_logged_not_raised(
    tmp_path: Path, logged_errors: list[str]
) -> None:
    # A file where the storage directory should be: the backups directory cannot be created.
    # On Railway the same happens when the volume is not writable for the service's user.
    not_a_directory = tmp_path / "storage"
    not_a_directory.write_text("")

    path = await make_backup(not_a_directory, URL, run_dump=fake_dump(), now=NOW)

    assert path is None
    assert len(logged_errors) == 1
    assert logged_errors[0].startswith("Database dump failed (code -1): ")
    assert "secret" not in logged_errors[0]


class FakeProcess:
    """Stands in for the pg_dump process: ends with `returncode`, or never ends."""

    def __init__(self, returncode: int = 0, errors: bytes = b"", hangs: bool = False) -> None:
        self.returncode: int | None = None
        self._ends_with = returncode
        self._errors = errors
        self._hangs = hangs
        self.killed = False

    async def communicate(self) -> tuple[bytes, bytes]:
        if self._hangs:
            await asyncio.sleep(3600)
        self.returncode = self._ends_with
        return b"", self._errors

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9

    async def wait(self) -> int:
        return -9


def start_process_with(
    monkeypatch: pytest.MonkeyPatch, process: FakeProcess
) -> list[tuple[tuple[str, ...], dict[str, Any]]]:
    """Replace the start of the subprocess and return what it was started with."""
    started: list[tuple[tuple[str, ...], dict[str, Any]]] = []

    async def create_subprocess_exec(*arguments: str, **options: Any) -> FakeProcess:
        started.append((arguments, options))
        return process

    monkeypatch.setattr(backup.asyncio, "create_subprocess_exec", create_subprocess_exec)
    return started


async def test_pg_dump_is_started_with_the_password_in_the_environment_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "/somewhere/bin")
    started = start_process_with(monkeypatch, FakeProcess())
    target = tmp_path / "x.dump.partial"

    result = await run_pg_dump(target, connection_environment(URL))

    [(arguments, options)] = started
    assert arguments == ("pg_dump", "--format=custom", "--no-owner", "--file", str(target))
    assert options["env"]["PGPASSWORD"] == "secret"
    assert options["env"]["PGHOST"] == "db.internal"
    assert options["env"]["PATH"] == "/somewhere/bin"  # pg_dump is found as usual
    assert result == DumpResult(0, "")


async def test_pg_dump_that_fails_gives_its_exit_code_and_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    start_process_with(monkeypatch, FakeProcess(returncode=1, errors=b"pg_dump: error: no\n"))

    result = await run_pg_dump(tmp_path / "x.dump.partial", connection_environment(URL))

    assert result == DumpResult(1, "pg_dump: error: no")


async def test_pg_dump_that_does_not_finish_is_killed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    process = FakeProcess(hangs=True)
    start_process_with(monkeypatch, process)
    monkeypatch.setattr(backup, "DUMP_TIMEOUT_SECONDS", 0.01)

    result = await run_pg_dump(tmp_path / "x.dump.partial", connection_environment(URL))

    assert process.killed
    assert result == DumpResult(-1, "pg_dump did not finish in 0.01 seconds")


async def test_pg_dump_is_killed_when_the_task_is_cancelled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # What ARQ does to a running task when the worker is told to stop.
    process = FakeProcess(hangs=True)
    start_process_with(monkeypatch, process)
    task = asyncio.ensure_future(
        run_pg_dump(tmp_path / "x.dump.partial", connection_environment(URL))
    )
    await asyncio.sleep(0.01)  # let it start and wait for pg_dump

    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert process.killed
