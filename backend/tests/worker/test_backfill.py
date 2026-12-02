"""queue_books_without_embeddings(): books that became ready before the embedding stage existed
are handed to process_book again (FR-010). The queue is a stand-in; needs TEST_DATABASE_URL (see
tests/conftest.py)."""

import uuid
from typing import Any

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EMBEDDING_DIMENSIONS, Book, Chapter, Chunk, Job
from app.worker.backfill import queue_books_without_embeddings
from app.worker.tasks import process_book

pytestmark = pytest.mark.anyio

VECTOR = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)


class FakePool:
    """Records what would be sent to Redis. ARQ returns None when the job ID is already queued;
    `failure` stands for a queue that cannot be reached."""

    def __init__(self, *, accepted: bool = True, failure: Exception | None = None) -> None:
        self.accepted = accepted
        self.failure = failure
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    async def enqueue_job(self, function: str, *args: Any, **_kwargs: Any) -> object | None:
        self.calls.append((function, args))
        if self.failure is not None:
            raise self.failure
        return object() if self.accepted else None


async def save_book(
    session: AsyncSession, owner: Book, *, status: str = "ready", embedded: list[bool]
) -> tuple[Book, Job]:
    """A book of the same user with one chunk per item of `embedded`, with or without a vector,
    and its finished process_book job."""
    book_id = uuid.uuid4()
    book = Book(
        id=book_id,
        owner_id=owner.owner_id,
        title=f"book {book_id.hex[:6]}",
        file_format="epub",
        file_sha256=uuid.uuid4().hex * 2,
        file_path=f"{book_id}.epub",
        file_size_bytes=1,
        status=status,
    )
    session.add(book)
    await session.flush()
    chapter = Chapter(
        id=uuid.uuid4(), book_id=book_id, position=1, title="One", kind="chapter", word_count=1
    )
    session.add(chapter)
    await session.flush()
    session.add_all(
        Chunk(
            book_id=book_id,
            chapter_id=chapter.id,
            position=position,
            text=f"chunk {position}",
            token_count=1,
            embedding=VECTOR if has_vector else None,
        )
        for position, has_vector in enumerate(embedded, start=1)
    )
    job = Job(
        id=uuid.uuid4(),
        book_id=book_id,
        type="process_book",
        status="done",
        stage="chapter_notes",
        progress=100,
    )
    session.add(job)
    await session.flush()
    return book, job


async def test_a_ready_book_with_a_chunk_without_a_vector_is_queued_again(
    session: AsyncSession, book: Book
) -> None:
    old, job = await save_book(session, book, embedded=[True, False])
    pool = FakePool()

    queued = await queue_books_without_embeddings(session, pool)  # type: ignore[arg-type]
    await session.refresh(job)
    await session.refresh(old)

    assert [queued_book.id for queued_book in queued] == [old.id]
    assert pool.calls == [("process_book", (str(job.id),))]
    assert (job.status, job.stage, job.progress) == ("queued", None, 0)
    # Still ready until the worker starts: its summaries stay readable in the meantime.
    assert old.status == "ready"


async def test_other_books_are_left_alone(session: AsyncSession, book: Book) -> None:
    """Embedded books, books that are not ready, and the uploaded book of the fixture, which has
    no chunks at all."""
    _, embedded_job = await save_book(session, book, embedded=[True, True])
    _, failed_job = await save_book(session, book, status="failed", embedded=[False])
    _, running_job = await save_book(session, book, status="processing", embedded=[False])
    pool = FakePool()

    queued = await queue_books_without_embeddings(session, pool)  # type: ignore[arg-type]

    assert queued == []
    assert pool.calls == []
    for job in (embedded_job, failed_job, running_job):
        await session.refresh(job)
        assert job.status == "done"


@pytest.mark.parametrize(
    "pool", [FakePool(accepted=False), FakePool(failure=ConnectionError("no Redis"))]
)
async def test_a_job_the_queue_does_not_take_stays_done(
    session: AsyncSession, book: Book, pool: FakePool
) -> None:
    """Otherwise the job would say "queued" for ever with nobody to run it."""
    _, job = await save_book(session, book, embedded=[False])

    queued = await queue_books_without_embeddings(session, pool)  # type: ignore[arg-type]
    await session.refresh(job)

    assert queued == []
    assert (job.status, job.stage, job.progress) == ("done", "chapter_notes", 100)


async def test_the_queued_job_gives_the_book_its_embeddings(
    ctx: dict[str, Any], session: AsyncSession, book: Book, queued_job: Job
) -> None:
    """End to end with the worker: a book processed, its vectors removed (as if it were processed
    before the stage existed), queued by the function, processed again."""
    await process_book(ctx, str(queued_job.id))
    await session.execute(update(Chunk).where(Chunk.book_id == book.id).values(embedding=None))
    pool = FakePool()

    # A session of its own, like the script: the test's session still holds the job as it was
    # before the worker ran.
    async with ctx["session_factory"]() as script_session:
        await queue_books_without_embeddings(script_session, pool)  # type: ignore[arg-type]
    [(_task, (job_id,))] = pool.calls
    await process_book(ctx, job_id)
    await session.refresh(book)

    assert job_id == str(queued_job.id)
    assert book.status == "ready"
    async with ctx["session_factory"]() as script_session:
        assert await queue_books_without_embeddings(script_session, pool) == []  # type: ignore[arg-type]
