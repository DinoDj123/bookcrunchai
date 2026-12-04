"""The demo library (FR-015): public-domain books that every user can read, processed in advance
with all four summaries, so the presentation never waits for the model (specification 5.5).

Run by hand with scripts/seed_demo.py; nothing calls this automatically. One pass (seed_pass)
moves every demo book one step further and reports where it stands:

- a book that is not there yet is stored and its process_book job queued, as an upload would;
- a ready book gets the summaries it is missing (5 and 15 minutes, English and Montenegrin),
  each as a generate_summary job, as POST /books/{id}/summaries would;
- a book or summary that failed is queued again, but only when retry_failed is set, so that a
  script that waits does not retry the same failure for ever;
- a job that is saved as queued is handed to the queue again. Normally the queue already holds
  it and this does nothing (same job ID); it rescues a job that was saved but never queued.

So the pass can be run any number of times: it never makes a second copy of a book, a summary or
a job that is still waiting. The worker does the real work and applies the same checks and cost
limit as for any book.

The demo books belong to a seed user that nobody can log in as: its email is on the reserved
.invalid domain, which registration refuses, and its password is random and never shown. That is
also why the API cannot retry or delete demo books for anyone (specification 7.3); this script is
the way to retry them.
"""

import hashlib
import logging
import secrets
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from arq.connections import ArqRedis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db.models import (
    Book,
    BookStatus,
    Job,
    JobStatus,
    JobType,
    Language,
    Summary,
    SummaryLength,
    SummaryStatus,
    User,
)
from app.db.queries import latest_summary_job
from app.parsing import FileFormat
from app.worker.queue import enqueue_job

logger = logging.getLogger(__name__)

DEMO_EMAIL = "demo@bookcrunch.invalid"

# The three test books: public domain, already in the repository and in the Docker image
# (tests/fixtures/books/SOURCES.md). The title is shown until the parser finds one in the book's
# metadata; the PDF has none, so its title stays as written here.
FIXTURES_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "books"


@dataclass(frozen=True)
class DemoBook:
    path: Path
    title: str


DEMO_BOOKS = (
    DemoBook(FIXTURES_DIR / "the-prince.pdf", "The Prince"),
    DemoBook(FIXTURES_DIR / "meditations.epub", "Meditations"),
    DemoBook(FIXTURES_DIR / "pride-and-prejudice.epub", "Pride and Prejudice"),
)

# Every length in every language: whatever is clicked in the demo is already there.
SUMMARY_KINDS = tuple((length, language) for length in SummaryLength for language in Language)

PENDING_BOOK = (BookStatus.UPLOADED, BookStatus.PROCESSING)
PENDING_SUMMARY = (SummaryStatus.QUEUED, SummaryStatus.RUNNING)


@dataclass
class BookReport:
    title: str
    status: str
    action: str = ""  # what this pass did to the book: "added", "retried" or ""
    summaries: dict[str, str] = field(default_factory=dict)  # "5min/en" -> status

    @property
    def pending(self) -> bool:
        """Something is still queued or running, so a later pass may have more to do."""
        if self.status in PENDING_BOOK:
            return True
        if self.status != BookStatus.READY:
            return False
        if len(self.summaries) < len(SUMMARY_KINDS):
            return True
        return any(status in PENDING_SUMMARY for status in self.summaries.values())

    @property
    def failed(self) -> bool:
        return self.status == BookStatus.FAILED or any(
            status == SummaryStatus.FAILED for status in self.summaries.values()
        )


def demo_book_from_file(path: Path) -> DemoBook:
    """Another book than the three default ones, titled after its file name."""
    return DemoBook(path, path.stem.replace("-", " ").replace("_", " ").strip() or "Untitled")


def file_format_of(path: Path) -> FileFormat:
    try:
        return FileFormat(path.suffix.lower().removeprefix("."))
    except ValueError:
        raise ValueError(f"{path}: only EPUB and PDF files can be demo books") from None


async def get_seed_user(session: AsyncSession) -> User:
    user = await session.scalar(select(User).where(User.email == DEMO_EMAIL))
    if user is None:
        user = User(
            id=uuid.uuid4(),
            email=DEMO_EMAIL,
            password_hash=hash_password(secrets.token_urlsafe(32)),
        )
        session.add(user)
        await session.commit()
    return user


async def add_book(
    session: AsyncSession,
    queue: ArqRedis,
    owner: User,
    demo: DemoBook,
    content: bytes,
    file_format: FileFormat,
    storage_dir: Path,
) -> Book:
    """Store the file and queue its processing, as an upload does (app.api.books)."""
    book_id = uuid.uuid4()
    stored_name = f"{book_id}.{file_format.value}"
    storage_dir.mkdir(parents=True, exist_ok=True)
    stored_path = storage_dir / stored_name
    shutil.copyfile(demo.path, stored_path)
    book = Book(
        id=book_id,
        owner_id=owner.id,
        title=demo.title,
        file_format=file_format.value,
        file_sha256=hashlib.sha256(content).hexdigest(),
        file_path=stored_name,
        file_size_bytes=len(content),
        status=BookStatus.UPLOADED,
        is_demo=True,
    )
    job = Job(id=uuid.uuid4(), book_id=book_id, type=JobType.PROCESS_BOOK, status=JobStatus.QUEUED)
    try:
        session.add(book)
        await session.flush()  # the job row needs the book row
        session.add(job)
        await session.commit()  # before enqueuing: the worker must find the job
    except BaseException:
        stored_path.unlink(missing_ok=True)
        raise
    # If this fails, the job stays queued in the database and the next pass queues it.
    await enqueue_job(queue, job)
    return book


async def latest_process_job(session: AsyncSession, book: Book) -> Job | None:
    return await session.scalar(
        select(Job)
        .where(Job.book_id == book.id, Job.type == JobType.PROCESS_BOOK)
        .order_by(Job.created_at.desc())
        .limit(1)
    )


async def retry_book(session: AsyncSession, queue: ArqRedis, book: Book) -> None:
    """Queue a failed book again, as POST /books/{id}/retry does for an owner: the same job,
    reset, so that the stages finished before the failure are kept (specification 4.5)."""
    job = await latest_process_job(session, book)
    if job is None:
        job = Job(id=uuid.uuid4(), book_id=book.id, type=JobType.PROCESS_BOOK)
        session.add(job)
    job.status = JobStatus.QUEUED
    job.stage = None
    job.progress = 0
    job.error_code = None
    job.error_message = None
    job.finished_at = None
    book.status = BookStatus.PROCESSING
    book.error_code = None
    await session.commit()
    await enqueue_job(queue, job)


def new_summary_job(summary: Summary) -> Job:
    """The same job as POST /books/{id}/summaries makes (app.api.summaries.summary_job)."""
    return Job(
        id=uuid.uuid4(),
        book_id=summary.book_id,
        type=JobType.GENERATE_SUMMARY,
        status=JobStatus.QUEUED,
        params={
            "summary_id": str(summary.id),
            "length": summary.length,
            "language": summary.language,
        },
    )


async def advance_summary(
    session: AsyncSession,
    queue: ArqRedis,
    book: Book,
    length: SummaryLength,
    language: Language,
    *,
    retry_failed: bool,
) -> str:
    """Make sure one summary of a ready book exists or is on its way; returns its status."""
    summary = await session.scalar(
        select(Summary).where(
            Summary.book_id == book.id, Summary.length == length, Summary.language == language
        )
    )
    if summary is not None and summary.status == SummaryStatus.READY:
        return summary.status

    job = None
    if summary is None:
        summary = Summary(
            id=uuid.uuid4(),
            book_id=book.id,
            length=length,
            language=language,
            status=SummaryStatus.QUEUED,
        )
        session.add(summary)
        await session.flush()
    else:
        job = await latest_summary_job(session, summary)

    if job is not None and job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
        if job.status == JobStatus.QUEUED:
            await enqueue_job(queue, job)  # normally already queued: does nothing
        return summary.status
    if summary.status == SummaryStatus.FAILED and not retry_failed:
        return summary.status

    # New, failed, or waiting without a job. A failed job is not reused: it stays as the record
    # of what went wrong, as in the API.
    summary.status = SummaryStatus.QUEUED
    job = new_summary_job(summary)
    session.add(job)
    await session.commit()
    await enqueue_job(queue, job)
    return summary.status


async def seed_pass(
    session: AsyncSession,
    queue: ArqRedis,
    storage_dir: Path,
    books: tuple[DemoBook, ...] = DEMO_BOOKS,
    *,
    retry_failed: bool,
) -> list[BookReport]:
    """Move every demo book one step further (see the module docstring) and report on each."""
    # Read every file first, so that a missing or wrong file stops the pass before anything is
    # written.
    files = [(demo, demo.path.read_bytes(), file_format_of(demo.path)) for demo in books]
    owner = await get_seed_user(session)
    owner_id = owner.id

    reports = []
    for demo, content, file_format in files:
        file_sha256 = hashlib.sha256(content).hexdigest()
        book = await session.scalar(
            select(Book).where(Book.owner_id == owner_id, Book.file_sha256 == file_sha256)
        )
        action = ""
        if book is None:
            book = await add_book(session, queue, owner, demo, content, file_format, storage_dir)
            action = "added"
        elif book.status == BookStatus.FAILED and retry_failed:
            await retry_book(session, queue, book)
            action = "retried"
        elif book.status in PENDING_BOOK:
            job = await latest_process_job(session, book)
            if job is not None and job.status == JobStatus.QUEUED:
                await enqueue_job(queue, job)  # normally already queued: does nothing

        report = BookReport(title=book.title, status=book.status, action=action)
        if book.status == BookStatus.READY:
            for length, language in SUMMARY_KINDS:
                report.summaries[f"{length}/{language}"] = await advance_summary(
                    session, queue, book, length, language, retry_failed=retry_failed
                )
        await session.commit()
        reports.append(report)
    return reports
