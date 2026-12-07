"""embed_ready_books(): ready books whose chunks have no vectors get them, and no book changes its
status, also when its embedding fails (FR-010). With BOOKCRUNCH_EMBEDDINGS=fake (tests/conftest.py);
needs TEST_DATABASE_URL (see tests/conftest.py)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.worker.backfill as backfill
from app.db.models import EMBEDDING_DIMENSIONS, Book, Chapter, Chunk, Job, LlmUsage
from app.llm.base import LLMError, LLMErrorCode
from app.pipeline.fake import fake_vector
from app.worker.backfill import embed_ready_books
from app.worker.tasks import process_book

pytestmark = pytest.mark.anyio

VECTOR = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)
START = datetime(2026, 12, 1, tzinfo=UTC)


async def save_book(
    session: AsyncSession,
    owner: Book,
    *,
    status: str = "ready",
    embedded: list[bool],
    tokens: int = 1,
    age: int = 0,
) -> Book:
    """A book of the same user with one chunk per item of `embedded`, with or without a vector.
    `age` orders the books: a larger one was uploaded later."""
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
        created_at=START + timedelta(minutes=age),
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
            text=f"chunk {position} of {book_id.hex[:6]}",
            token_count=tokens,
            embedding=VECTOR if has_vector else None,
        )
        for position, has_vector in enumerate(embedded, start=1)
    )
    await session.flush()
    return book


async def chunks_of(session: AsyncSession, book: Book) -> list[Chunk]:
    rows = await session.scalars(
        select(Chunk)
        .where(Chunk.book_id == book.id)
        .order_by(Chunk.position)
        .execution_options(populate_existing=True)
    )
    return list(rows)


async def status_of(session: AsyncSession, book: Book) -> str:
    await session.refresh(book)
    return book.status


async def count(session: AsyncSession, model: type[Any]) -> int:
    return await session.scalar(select(func.count()).select_from(model)) or 0


async def test_a_ready_book_gets_the_missing_vectors_and_stays_ready(
    session: AsyncSession, session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    ready = await save_book(session, book, embedded=[True, False, False])
    jobs_before = await count(session, Job)

    result = await embed_ready_books(session_factory)

    assert result.embedded == [(ready.id, ready.title, 2)]
    assert result.failed == []
    chunks = await chunks_of(session, ready)
    assert list(chunks[0].embedding) == VECTOR  # already there, not embedded again
    for chunk in chunks[1:]:
        assert list(chunk.embedding) == pytest.approx(fake_vector(chunk.text))
    assert await status_of(session, ready) == "ready"
    assert await count(session, Job) == jobs_before  # no job, the worker is not involved


async def test_other_books_are_left_alone(
    session: AsyncSession, session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    """Embedded books, books that are not ready, and the uploaded book of the fixture, which has
    no chunks at all."""
    await save_book(session, book, embedded=[True, True])
    failed = await save_book(session, book, status="failed", embedded=[False])
    running = await save_book(session, book, status="processing", embedded=[False])

    result = await embed_ready_books(session_factory)

    assert (result.embedded, result.failed) == ([], [])
    for other in (failed, running):
        assert [chunk.embedding for chunk in await chunks_of(session, other)] == [None]


async def test_a_book_whose_embedding_fails_stays_ready_and_the_next_one_is_embedded(
    session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    book: Book,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """For example a book that has reached its cost limit: before, it became "failed" for good,
    and its ready summaries could no longer be requested."""
    expensive = await save_book(session, book, embedded=[False], age=0)
    cheap = await save_book(session, book, embedded=[False], age=1)
    real_embed_texts = backfill.get_embed_texts()

    async def embed_texts(texts: Any, **kwargs: Any) -> Any:
        if texts[0].endswith(expensive.id.hex[:6]):
            raise LLMError(LLMErrorCode.COST_LIMIT_EXCEEDED, "over the limit", retryable=False)
        return await real_embed_texts(texts, **kwargs)

    monkeypatch.setattr(backfill, "get_embed_texts", lambda: embed_texts)

    result = await embed_ready_books(session_factory)

    assert result.failed == [(expensive.id, expensive.title, "COST_LIMIT_EXCEEDED: over the limit")]
    assert result.embedded == [(cheap.id, cheap.title, 1)]
    assert await status_of(session, expensive) == "ready"
    assert [chunk.embedding for chunk in await chunks_of(session, expensive)] == [None]


async def test_batches_stored_before_a_failure_are_kept(
    session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    book: Book,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Chunks of 4,000 estimated tokens: one per request (EMBEDDING_BATCH_TOKENS is 6,000). The
    second request fails; the next run embeds only the rest."""
    ready = await save_book(session, book, embedded=[False, False, False], tokens=4000)
    real_embed_texts = backfill.get_embed_texts()
    calls: list[list[str]] = []

    async def failing_second(texts: Any, **kwargs: Any) -> Any:
        calls.append(list(texts))
        if len(calls) == 2:
            raise LLMError(LLMErrorCode.LLM_UNAVAILABLE, "timeout", retryable=True)
        return await real_embed_texts(texts, **kwargs)

    monkeypatch.setattr(backfill, "get_embed_texts", lambda: failing_second)

    first = await embed_ready_books(session_factory)

    assert [failure[0] for failure in first.failed] == [ready.id]
    vectors = [chunk.embedding is not None for chunk in await chunks_of(session, ready)]
    assert vectors == [True, False, False]

    monkeypatch.setattr(backfill, "get_embed_texts", lambda: real_embed_texts)
    second = await embed_ready_books(session_factory)

    assert second.embedded == [(ready.id, ready.title, 2)]
    assert all(chunk.embedding is not None for chunk in await chunks_of(session, ready))


async def test_vectors_that_break_the_contract_are_not_stored(
    session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    book: Book,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ready = await save_book(session, book, embedded=[False, False])

    async def one_vector_too_few(texts: Any, **_kwargs: Any) -> Any:
        return (tuple(VECTOR),)

    monkeypatch.setattr(backfill, "get_embed_texts", lambda: one_vector_too_few)

    result = await embed_ready_books(session_factory)

    assert [failure[0] for failure in result.failed] == [ready.id]
    assert result.failed[0][2].startswith("PipelineContractViolation")
    assert [chunk.embedding for chunk in await chunks_of(session, ready)] == [None, None]
    assert await status_of(session, ready) == "ready"


async def test_a_processed_book_without_vectors_gets_them_again(
    ctx: dict[str, Any],
    session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    book: Book,
    queued_job: Job,
) -> None:
    """End to end with the worker: a book processed, its vectors removed (as if it were processed
    before the stage existed, or after a change of EMBEDDING_MODEL), then the backfill."""
    await process_book(ctx, str(queued_job.id))
    await session.execute(update(Chunk).where(Chunk.book_id == book.id).values(embedding=None))
    chunk_count = len(await chunks_of(session, book))
    await session.refresh(book)  # the worker may have set the title from the book's metadata

    result = await embed_ready_books(session_factory)

    assert result.embedded == [(book.id, book.title, chunk_count)]
    assert all(chunk.embedding is not None for chunk in await chunks_of(session, book))
    assert await status_of(session, book) == "ready"
    assert await count(session, LlmUsage) == 0  # the fake embedder costs nothing
    again = await embed_ready_books(session_factory)
    assert (again.embedded, again.failed) == ([], [])
