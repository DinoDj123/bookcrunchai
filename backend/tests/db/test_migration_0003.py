"""Migration 0003 (issue #32): a book marked `ready` before chunking and chapter notes were part of
process_book becomes `failed`, so that Retry processes it again. Needs TEST_DATABASE_URL.

The rows are committed, because the migration runs on its own connection; the test deletes them
at the end. The tests are synchronous, because Alembic starts its own event loop.
"""

import asyncio
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.db.models import Book, Chapter, Chunk, Job, User

CODE = "BOOK_NEEDS_REPROCESSING"
EARLIER = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)


def book_rows(
    owner: User,
    name: str,
    *,
    status: str = "ready",
    chunks: bool = True,
    notes: dict[str, str | None] | None = None,
    job_status: str = "done",
) -> list[list[Any]]:
    """A book, one chapter per entry of `notes` (kind -> notes), a chunk for each chapter and the
    book's process_book job. Returned level by level, parents first."""
    notes = {"chapter": "Notes."} if notes is None else notes
    book = Book(
        id=uuid.uuid4(),
        owner_id=owner.id,
        title=name,
        file_format="epub",
        file_sha256=sha256(name.encode()).hexdigest(),
        file_path=f"{name}.epub",
        file_size_bytes=1,
        status=status,
    )
    chapters = [
        Chapter(
            id=uuid.uuid4(),
            book_id=book.id,
            position=position,
            title=f"Part {position}",
            kind=kind,
            word_count=10,
            notes=text,
        )
        for position, (kind, text) in enumerate(notes.items(), start=1)
    ]
    chunk_rows = [
        Chunk(book_id=book.id, chapter_id=chapter.id, position=1, text="Text.", token_count=2)
        for chapter in chapters
        if chunks
    ]
    job = Job(
        id=uuid.uuid4(),
        book_id=book.id,
        type="process_book",
        status=job_status,
        progress=100 if job_status == "done" else 0,
        created_at=EARLIER,
        finished_at=EARLIER if job_status == "done" else None,
    )
    return [[book], chapters, chunk_rows, [job]]


async def insert(url: str, levels: list[list[Any]]) -> None:
    engine = create_async_engine(url, poolclass=NullPool)
    # expire_on_commit=False: the tests read the IDs of these rows after the session is closed.
    async with AsyncSession(engine, expire_on_commit=False) as session:
        for rows in levels:
            session.add_all(rows)
            await session.flush()
        await session.commit()
    await engine.dispose()


async def read(url: str, owner_id: uuid.UUID) -> tuple[dict[str, Book], dict[uuid.UUID, Job]]:
    """The owner's books by title and all their jobs by ID."""
    engine = create_async_engine(url, poolclass=NullPool)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        books = list(await session.scalars(select(Book).where(Book.owner_id == owner_id)))
        jobs = list(
            await session.scalars(select(Job).where(Job.book_id.in_([book.id for book in books])))
        )
    await engine.dispose()
    return {book.title: book for book in books}, {job.id: job for job in jobs}


async def remove(url: str, owner_id: uuid.UUID) -> None:
    engine = create_async_engine(url, poolclass=NullPool)
    async with AsyncSession(engine) as session:
        # Chapters, chunks and jobs go with their book (ON DELETE CASCADE); a book does not go
        # with its owner.
        await session.execute(delete(Book).where(Book.owner_id == owner_id))
        await session.execute(delete(User).where(User.id == owner_id))
        await session.commit()
    await engine.dispose()


@pytest.fixture
def before_0003(migrated_database: str, alembic_config: Config) -> Iterator[str]:
    """The database as it was before migration 0003; at the newest migration again afterwards."""
    command.downgrade(alembic_config, "0002")
    yield migrated_database
    command.upgrade(alembic_config, "head")


@pytest.fixture
def owner(before_0003: str) -> Iterator[User]:
    user = User(id=uuid.uuid4(), email=f"{uuid.uuid4().hex}@example.com", password_hash="hash")
    asyncio.run(insert(before_0003, [[user]]))
    yield user
    asyncio.run(remove(before_0003, user.id))


def test_ready_book_without_chunks_and_notes_becomes_failed(
    before_0003: str, alembic_config: Config, owner: User
) -> None:
    """The book of the issue: parsed in week 1, `ready`, chapters without chunks and notes."""
    levels = book_rows(owner, "week 1", chunks=False, notes={"chapter": None})
    book, job = levels[0][0], levels[3][0]
    # The summary that was asked for and failed. It is newer than the processing job and must stay
    # as it is: it is not the job that Retry queues again.
    summary_job = Job(
        id=uuid.uuid4(),
        book_id=book.id,
        type="generate_summary",
        status="failed",
        error_code="NO_CHAPTER_NOTES",
        error_message="Something went wrong while writing the summary. Please try again.",
        created_at=EARLIER + timedelta(days=3),
    )
    asyncio.run(insert(before_0003, [*levels, [summary_job]]))

    command.upgrade(alembic_config, "head")

    books, jobs = asyncio.run(read(before_0003, owner.id))
    assert (books["week 1"].status, books["week 1"].error_code) == ("failed", CODE)
    processing = jobs[job.id]
    assert (processing.status, processing.error_code) == ("failed", CODE)
    # GET /books/{id} shows the message of the latest process_book job of a failed book.
    assert processing.error_message and "Retry" in processing.error_message
    assert processing.finished_at == EARLIER
    assert jobs[summary_job.id].error_code == "NO_CHAPTER_NOTES"


def test_ready_book_with_chunks_but_a_chapter_without_notes_becomes_failed(
    before_0003: str, alembic_config: Config, owner: User
) -> None:
    levels = book_rows(owner, "half done", notes={"front_matter": "Notes.", "chapter": None})
    asyncio.run(insert(before_0003, levels))

    command.upgrade(alembic_config, "head")

    books, _ = asyncio.run(read(before_0003, owner.id))
    assert (books["half done"].status, books["half done"].error_code) == ("failed", CODE)


def test_other_books_are_left_alone(before_0003: str, alembic_config: Config, owner: User) -> None:
    complete = book_rows(owner, "complete")
    # Back matter gets no notes (pipeline contract, NOTES_KINDS), so this book is complete too.
    back_matter = book_rows(owner, "back matter", notes={"chapter": "Notes.", "back_matter": None})
    # Being processed right now: no chunks yet, and not this migration's business.
    processing = book_rows(
        owner, "processing", status="processing", chunks=False, notes={}, job_status="running"
    )
    failed = book_rows(owner, "failed", status="failed", chunks=False, notes={})
    failed[0][0].error_code = "CORRUPT_FILE"
    failed[3][0].status, failed[3][0].error_code = "failed", "CORRUPT_FILE"
    for levels in (complete, back_matter, processing, failed):
        asyncio.run(insert(before_0003, levels))

    command.upgrade(alembic_config, "head")

    books, jobs = asyncio.run(read(before_0003, owner.id))
    assert {title: (book.status, book.error_code) for title, book in books.items()} == {
        "complete": ("ready", None),
        "back matter": ("ready", None),
        "processing": ("processing", None),
        "failed": ("failed", "CORRUPT_FILE"),
    }
    assert sorted((job.status, job.error_code) for job in jobs.values()) == [
        ("done", None),
        ("done", None),
        ("failed", "CORRUPT_FILE"),
        ("running", None),
    ]
