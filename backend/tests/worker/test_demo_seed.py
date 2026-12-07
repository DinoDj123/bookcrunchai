"""The demo library seed (app.worker.demo_seed): books, summaries, retries and running it twice.
Needs PostgreSQL (TEST_DATABASE_URL); the queue is a fake that records what was enqueued."""

import hashlib
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import NewAccount
from app.core.security import verify_password
from app.db.models import Book, Job, JobStatus, Summary, SummaryStatus, User
from app.worker.demo_seed import (
    DEMO_BOOKS,
    DEMO_EMAIL,
    SUMMARY_KINDS,
    BookReport,
    DemoBook,
    demo_book_from_file,
    seed_pass,
)

pytestmark = pytest.mark.anyio


class FakeQueue:
    """Records the job IDs handed to the queue, like ArqRedis.enqueue_job with _job_id."""

    def __init__(self) -> None:
        self.job_ids: list[str] = []
        self.fail = False

    async def enqueue_job(self, function: str, *args: Any, **kwargs: Any) -> object:
        if self.fail:
            raise ConnectionError("redis is down")
        self.job_ids.append(kwargs["_job_id"])
        return object()


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def storage(tmp_path: Path) -> Path:
    return tmp_path / "storage"


async def run(
    session: AsyncSession,
    queue: FakeQueue,
    storage: Path,
    books: tuple[DemoBook, ...] = DEMO_BOOKS,
    retry: bool = True,
) -> list[BookReport]:
    return await seed_pass(session, queue, storage, books, retry_failed=retry)  # type: ignore[arg-type]


async def demo_books(session: AsyncSession) -> list[Book]:
    return list(await session.scalars(select(Book).where(Book.is_demo).order_by(Book.title)))


async def count(session: AsyncSession, model: type) -> int:
    return await session.scalar(select(func.count()).select_from(model)) or 0


async def mark_ready(session: AsyncSession) -> None:
    for book in await demo_books(session):
        book.status = "ready"
        for job in await session.scalars(select(Job).where(Job.book_id == book.id)):
            job.status = "done"
    await session.commit()


async def test_first_pass_adds_the_three_books_with_queued_jobs(session, queue, storage):
    reports = await run(session, queue, storage)

    books = await demo_books(session)
    assert [book.title for book in books] == ["Meditations", "Pride and Prejudice", "The Prince"]
    owner = await session.scalar(select(User).where(User.email == DEMO_EMAIL))
    assert owner is not None
    for book in books:
        assert book.owner_id == owner.id
        assert book.status == "uploaded"
        stored = storage / book.file_path
        assert hashlib.sha256(stored.read_bytes()).hexdigest() == book.file_sha256
        assert book.file_size_bytes == stored.stat().st_size

    jobs = list(await session.scalars(select(Job)))
    assert {job.type for job in jobs} == {"process_book"}
    assert {job.status for job in jobs} == {"queued"}
    assert sorted(queue.job_ids) == sorted(str(job.id) for job in jobs)
    assert [report.action for report in reports] == ["added"] * 3
    assert all(report.pending for report in reports)


async def test_nobody_can_log_in_as_the_seed_user(session, queue, storage):
    await run(session, queue, storage)
    owner = await session.scalar(select(User).where(User.email == DEMO_EMAIL))

    assert not verify_password("", owner.password_hash)
    with pytest.raises(ValidationError):  # registration refuses the reserved .invalid domain
        NewAccount(email=DEMO_EMAIL, password="a long enough password")


async def test_a_second_pass_adds_nothing(session, queue, storage):
    await run(session, queue, storage)
    first_ids = list(queue.job_ids)

    reports = await run(session, queue, storage)

    assert await count(session, Book) == 3
    assert await count(session, Job) == 3
    assert await count(session, User) == 1
    assert len(list(storage.iterdir())) == 3
    # The waiting jobs are handed to the queue again, which does nothing for a job it holds.
    assert queue.job_ids[3:] == first_ids
    assert [report.action for report in reports] == [""] * 3


async def test_a_job_that_could_not_be_queued_is_queued_by_the_next_pass(session, queue, storage):
    queue.fail = True
    with pytest.raises(ConnectionError):
        await run(session, queue, storage)
    queue.fail = False

    await run(session, queue, storage)

    job_ids = {str(job.id) for job in await session.scalars(select(Job))}
    assert job_ids and job_ids <= set(queue.job_ids)


async def test_a_ready_book_gets_all_four_summaries_once(session, queue, storage):
    await run(session, queue, storage)
    await mark_ready(session)
    queue.job_ids.clear()

    reports = await run(session, queue, storage)

    summaries = list(await session.scalars(select(Summary)))
    assert len(summaries) == 3 * len(SUMMARY_KINDS)
    assert {(s.length, s.language) for s in summaries} == set(SUMMARY_KINDS)
    summary_jobs = list(await session.scalars(select(Job).where(Job.type == "generate_summary")))
    assert len(summary_jobs) == len(summaries)
    assert {job.params["summary_id"] for job in summary_jobs} == {str(s.id) for s in summaries}
    assert sorted(queue.job_ids) == sorted(str(job.id) for job in summary_jobs)
    for report in reports:
        assert set(report.summaries.values()) == {"queued"}
        assert report.pending

    await run(session, queue, storage)
    assert await count(session, Summary) == len(summaries)
    assert await count(session, Job) == 3 + len(summaries)


async def test_everything_ready_is_not_pending(session, queue, storage):
    await run(session, queue, storage)
    await mark_ready(session)
    await run(session, queue, storage)
    for summary in await session.scalars(select(Summary)):
        summary.status = "ready"
    for job in await session.scalars(select(Job)):
        job.status = "done"
    await session.commit()
    queue.job_ids.clear()

    reports = await run(session, queue, storage)

    assert not any(report.pending or report.failed for report in reports)
    assert queue.job_ids == []


async def test_a_failed_book_is_retried_only_when_asked(session, queue, storage):
    await run(session, queue, storage)
    book = (await demo_books(session))[0]
    job = await session.scalar(select(Job).where(Job.book_id == book.id))
    book.status, book.error_code = "failed", "LLM_UNAVAILABLE"
    job.status, job.error_code, job.error_message = "failed", "LLM_UNAVAILABLE", "down"
    await session.commit()
    queue.job_ids.clear()

    reports = await run(session, queue, storage, retry=False)
    report = next(report for report in reports if report.title == book.title)
    assert book.status == "failed"
    assert report.failed and not report.pending
    assert str(job.id) not in queue.job_ids

    reports = await run(session, queue, storage, retry=True)
    report = next(report for report in reports if report.title == book.title)
    await session.refresh(book)
    await session.refresh(job)
    assert (book.status, book.error_code) == ("processing", None)
    assert (job.status, job.error_code, job.error_message) == ("queued", None, None)
    assert str(job.id) in queue.job_ids
    assert report.action == "retried"
    assert await count(session, Job) == 3  # the same job, reset


async def test_a_failed_summary_gets_a_new_job_only_when_asked(session, queue, storage):
    await run(session, queue, storage)
    await mark_ready(session)
    await run(session, queue, storage)
    summary = await session.scalar(select(Summary).limit(1))
    failed_job = await session.scalar(
        select(Job).where(Job.params["summary_id"].astext == str(summary.id))
    )
    summary.status = SummaryStatus.FAILED
    failed_job.status = JobStatus.FAILED
    await session.commit()
    jobs_before = await count(session, Job)

    await run(session, queue, storage, retry=False)
    assert await count(session, Job) == jobs_before
    assert summary.status == "failed"

    await run(session, queue, storage, retry=True)
    await session.refresh(summary)
    assert summary.status == "queued"
    assert await count(session, Job) == jobs_before + 1
    assert failed_job.status == "failed"  # kept as the record of the failure


async def test_other_files_can_be_given(session, queue, storage, tmp_path):
    path = tmp_path / "the_art-of-war.epub"
    path.write_bytes(DEMO_BOOKS[1].path.read_bytes())

    await run(session, queue, storage, books=(demo_book_from_file(path),))

    assert [book.title for book in await demo_books(session)] == ["the art of war"]


async def test_an_unsupported_file_stops_the_pass_before_anything_is_written(
    session, queue, storage, tmp_path
):
    path = tmp_path / "notes.txt"
    path.write_text("not a book")

    with pytest.raises(ValueError, match="only EPUB and PDF"):
        await run(session, queue, storage, books=(DEMO_BOOKS[0], demo_book_from_file(path)))

    assert await count(session, Book) == 0
    assert queue.job_ids == []


def test_report_pending_and_failed() -> None:
    assert BookReport("b", "processing").pending
    assert not BookReport("b", "failed").pending
    assert BookReport("b", "ready").pending  # no summaries yet
    ready = BookReport("b", "ready", summaries={f"{n}/{g}": "ready" for n, g in SUMMARY_KINDS})
    assert not ready.pending and not ready.failed
    ready.summaries["5min/en"] = "failed"
    assert ready.failed and not ready.pending
