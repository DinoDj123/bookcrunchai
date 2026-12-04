"""The embedding stage of process_book (FR-010, pipeline contract section 13): every chunk gets a
vector, in batches that are stored one by one; a retried job embeds only the chunks that have
none; failures are mapped like those of the chapter notes. Uses the FakeEmbedder of app.pipeline
(BOOKCRUNCH_EMBEDDINGS=fake, set for every test), never a real model. Needs TEST_DATABASE_URL
(see tests/conftest.py)."""

from collections.abc import Sequence
from typing import Any

import arq
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EMBEDDING_DIMENSIONS, Book, Chapter, Chunk, Job, UsageStep
from app.llm.base import Embedder, LLMError, LLMErrorCode
from app.pipeline.fake import FakeEmbedder, fake_embed_texts, fake_vector
from app.worker import tasks
from app.worker.jobs import GENERIC_ERROR_MESSAGE, MAX_TRIES
from app.worker.tasks import (
    COST_LIMIT_MESSAGE,
    LLM_UNAVAILABLE_MESSAGE,
    PROGRESS_CHUNKED,
    PROGRESS_EMBEDDED,
    _embedding_progress,
    process_book,
)

pytestmark = pytest.mark.anyio

# Small batches, so the fake parser's short book needs several of them.
BATCH_SIZE = 3


async def chunks_in_reading_order(session: AsyncSession, book: Book) -> list[Chunk]:
    rows = await session.scalars(
        select(Chunk)
        .join(Chapter, Chapter.id == Chunk.chapter_id)
        .where(Chunk.book_id == book.id)
        .order_by(Chapter.position, Chunk.position)
        .execution_options(populate_existing=True)  # the worker's session changed the rows
    )
    return list(rows)


class Embedding:
    """Stands in for embed_texts(): remembers every batch and answers like the fake, or raises
    `failure` from batch number `fail_at` on."""

    def __init__(self, *, fail_at: int | None = None, failure: Exception | None = None) -> None:
        self.batches: list[list[str]] = []
        self.steps: set[UsageStep] = set()
        self.models: set[str] = set()
        self.embedders: list[Embedder] = []
        self._fail_at = fail_at
        self._failure = failure

    async def __call__(
        self, texts: Sequence[str], *, embedder: Embedder, model: str, step: UsageStep
    ) -> tuple[tuple[float, ...], ...]:
        self.batches.append(list(texts))
        self.steps.add(step)
        self.models.add(model)
        self.embedders.append(embedder)
        if self._failure is not None and len(self.batches) >= (self._fail_at or 1):
            raise self._failure
        return await fake_embed_texts(texts, embedder=embedder, model=model, step=step)


def use_embedding(monkeypatch: pytest.MonkeyPatch, embed_texts: Any) -> None:
    monkeypatch.setattr(tasks, "get_embed_texts", lambda: embed_texts)
    monkeypatch.setattr(tasks, "EMBED_BATCH_SIZE", BATCH_SIZE)


async def queue_again(session: AsyncSession, job: Job) -> None:
    """A finished job set back to queued, as when a book is processed again. Refreshed first: the
    test's copy of the row still says "queued" from before the worker ran, and setting the same
    value again would write nothing, so the worker would skip the job as done."""
    await session.refresh(job)
    assert job.status == "done"
    job.status = "queued"
    await session.flush()


# --------------------------------------------------------------------------- success


async def test_every_chunk_gets_its_embedding(
    ctx: dict[str, Any], session: AsyncSession, book: Book, queued_job: Job
) -> None:
    await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    chunks = await chunks_in_reading_order(session, book)
    assert chunks
    for chunk in chunks:
        assert chunk.embedding is not None
        assert len(chunk.embedding) == EMBEDDING_DIMENSIONS
        # The vector of this chunk's own text, as the database keeps it (4-byte numbers).
        assert list(chunk.embedding) == pytest.approx(fake_vector(chunk.text), abs=1e-6)
    assert queued_job.status == "done"
    assert book.status == "ready"


async def test_chunks_are_embedded_in_batches_in_reading_order(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    embedding = Embedding()
    use_embedding(monkeypatch, embedding)

    await process_book(ctx, str(queued_job.id))

    texts = [chunk.text for chunk in await chunks_in_reading_order(session, book)]
    assert len(embedding.batches) > 1
    assert all(len(batch) <= BATCH_SIZE for batch in embedding.batches)
    assert [text for batch in embedding.batches for text in batch] == texts
    assert embedding.steps == {UsageStep.EMBED}
    assert embedding.models == {tasks.get_settings().embedding_model}


async def test_the_stage_is_shown_before_the_first_batch_and_comes_before_the_notes(
    ctx: dict[str, Any], book: Book, queued_job: Job, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[str | None, int, int]] = []

    async def embed_texts(texts: Sequence[str], **arguments: Any) -> Any:
        if not seen:
            async with ctx["session_factory"]() as other:  # what the API would read now
                job = await other.get_one(Job, queued_job.id)
                with_notes = await other.scalars(
                    select(Chapter.id).where(Chapter.book_id == book.id, Chapter.notes.is_not(None))
                )
                seen.append((job.stage, job.progress, len(list(with_notes))))
        return await fake_embed_texts(texts, **arguments)

    use_embedding(monkeypatch, embed_texts)
    await process_book(ctx, str(queued_job.id))

    assert seen == [("embedding", PROGRESS_CHUNKED, 0)]


def test_progress_of_the_stage_goes_from_chunked_to_embedded() -> None:
    assert _embedding_progress(0, 8) == PROGRESS_CHUNKED
    assert _embedding_progress(4, 8) == (PROGRESS_CHUNKED + PROGRESS_EMBEDDED) // 2
    assert _embedding_progress(8, 8) == PROGRESS_EMBEDDED
    assert _embedding_progress(0, 0) == PROGRESS_EMBEDDED


async def test_the_embedder_of_app_llm_is_made_for_the_book_and_the_job(
    ctx: dict[str, Any], book: Book, queued_job: Job, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BOOKCRUNCH_EMBEDDINGS=real: no override, so the worker makes its own embedder, which
    records the usage for this book and this job and checks the book's cost limit."""
    own = FakeEmbedder()
    made_for: list[tuple[Any, Any]] = []

    def make_embedder(_session_factory: Any, book_id: Any, job_id: Any) -> Embedder:
        made_for.append((book_id, job_id))
        return own

    monkeypatch.setattr(tasks, "get_embedder_override", lambda: None)
    monkeypatch.setattr(tasks, "make_embedder", make_embedder)
    embedding = Embedding()
    use_embedding(monkeypatch, embedding)

    await process_book(ctx, str(queued_job.id))

    assert made_for == [(book.id, queued_job.id)]
    assert all(embedder is own for embedder in embedding.embedders)


# --------------------------------------------------------------------------- continuing a job


async def test_retried_job_embeds_only_the_chunks_without_a_vector(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unavailable = LLMError(LLMErrorCode.LLM_UNAVAILABLE, "overloaded", retryable=True)
    use_embedding(monkeypatch, Embedding(fail_at=2, failure=unavailable))

    with pytest.raises(arq.Retry):
        await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    # The first batch was stored before the second one failed.
    chunks = await chunks_in_reading_order(session, book)
    assert [chunk.embedding is not None for chunk in chunks[: BATCH_SIZE + 1]] == (
        [True] * BATCH_SIZE + [False]
    )
    assert queued_job.status == "running"
    assert queued_job.stage == "embedding"
    assert book.status == "processing"

    # The second try: no parsing, and only the chunks that have no vector yet.
    def no_parsing() -> Any:
        raise AssertionError("an already chunked book must not be parsed again")

    monkeypatch.setattr(tasks, "get_parse_book", no_parsing)
    second = Embedding()
    use_embedding(monkeypatch, second)
    await process_book(ctx | {"job_try": 2}, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    assert [text for batch in second.batches for text in batch] == (
        [chunk.text for chunk in chunks[BATCH_SIZE:]]
    )
    assert queued_job.status == "done"
    assert book.status == "ready"
    chunks = await chunks_in_reading_order(session, book)
    assert all(chunk.embedding is not None for chunk in chunks)


async def test_a_book_processed_before_the_stage_existed_gets_only_its_embeddings(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A ready book whose chunks have no vectors, processed again: nothing is parsed and no notes
    are written again, so it costs only the embeddings."""
    await process_book(ctx, str(queued_job.id))
    await session.execute(update(Chunk).where(Chunk.book_id == book.id).values(embedding=None))
    await queue_again(session, queued_job)

    def not_again(*_arguments: Any) -> Any:
        raise AssertionError("only the embeddings are missing")

    monkeypatch.setattr(tasks, "get_parse_book", not_again)
    monkeypatch.setattr(tasks, "get_write_chapter_notes", not_again)
    await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    assert queued_job.status == "done"
    assert book.status == "ready"
    chunks = await chunks_in_reading_order(session, book)
    assert all(chunk.embedding is not None for chunk in chunks)


async def test_a_book_with_all_its_embeddings_is_not_sent_to_the_model(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await process_book(ctx, str(queued_job.id))
    await queue_again(session, queued_job)
    first_start = queued_job.started_at
    again = Embedding()
    use_embedding(monkeypatch, again)

    await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)

    assert queued_job.status == "done"
    assert queued_job.started_at != first_start  # the job really ran a second time
    assert again.batches == []


# --------------------------------------------------------------------------- failures


async def test_cost_limit_fails_the_book_and_keeps_its_chunks(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    limit = LLMError(LLMErrorCode.COST_LIMIT_EXCEEDED, "limit", retryable=False)
    use_embedding(monkeypatch, Embedding(failure=limit))

    await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    assert queued_job.status == "failed"
    assert queued_job.error_code == "COST_LIMIT_EXCEEDED"
    assert queued_job.error_message == COST_LIMIT_MESSAGE
    assert book.status == "failed"
    assert book.error_code == "COST_LIMIT_EXCEEDED"
    assert await chunks_in_reading_order(session, book)  # a retry continues from here


async def test_invalid_vectors_of_the_model_are_tried_again_later(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # What the real embed_texts() raises for vectors that break the contract: the same code as a
    # refused request, but retryable, and the worker decides by that (pipeline contract 13.6).
    invalid = LLMError(LLMErrorCode.LLM_REQUEST_FAILED, "invalid embeddings", retryable=True)
    use_embedding(monkeypatch, Embedding(failure=invalid))

    with pytest.raises(arq.Retry):
        await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    assert queued_job.status == "running"
    assert book.status == "processing"


async def test_request_that_cannot_succeed_fails_at_once(
    ctx: dict[str, Any],
    session: AsyncSession,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    refused = LLMError(LLMErrorCode.LLM_REQUEST_FAILED, "unknown model", retryable=False)
    use_embedding(monkeypatch, Embedding(failure=refused))

    await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)

    assert queued_job.status == "failed"
    assert queued_job.error_code == "LLM_REQUEST_FAILED"
    assert queued_job.error_message == GENERIC_ERROR_MESSAGE
    assert queued_job.attempts == 1


async def test_unavailable_model_on_the_last_try_fails_with_its_own_message(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unavailable = LLMError(LLMErrorCode.LLM_UNAVAILABLE, "overloaded", retryable=True)
    use_embedding(monkeypatch, Embedding(failure=unavailable))

    await process_book(ctx | {"job_try": MAX_TRIES}, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    assert queued_job.status == "failed"
    assert queued_job.error_code == "LLM_UNAVAILABLE"
    assert queued_job.error_message == LLM_UNAVAILABLE_MESSAGE
    assert book.status == "failed"


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        # Vectors of another size: a model that is not bge-m3.
        (((0.5, 0.5),), "EMBEDDING_CONTRACT_VIOLATION"),
        (RuntimeError("bug"), "EMBEDDING_INTERNAL_ERROR"),
    ],
)
async def test_broken_embeddings_fail_at_once_and_store_nothing(
    answer: Any,
    code: str,
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def embed_texts(texts: Sequence[str], **_arguments: Any) -> Any:
        if isinstance(answer, Exception):
            raise answer
        return answer * len(texts)

    use_embedding(monkeypatch, embed_texts)
    await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    assert queued_job.status == "failed"
    assert queued_job.error_code == code
    assert queued_job.error_message == GENERIC_ERROR_MESSAGE
    assert queued_job.attempts == 1
    assert book.status == "failed"
    chunks = await chunks_in_reading_order(session, book)
    assert chunks and all(chunk.embedding is None for chunk in chunks)


# --------------------------------------------------------------------------- size of a request


def rows(*token_counts: int) -> list[tuple[int, str, int]]:
    """Chunks as the stage reads them: (id, text, token_count)."""
    return [(index, f"chunk {index}", tokens) for index, tokens in enumerate(token_counts)]


def sizes(batches: list[list[tuple[int, str, int]]]) -> list[list[int]]:
    return [[tokens for _id, _text, tokens in batch] for batch in batches]


def test_a_batch_has_at_most_the_allowed_number_of_texts() -> None:
    batches = tasks.embedding_batches(rows(10, 10, 10, 10, 10), max_texts=2, max_tokens=1000)

    assert sizes(batches) == [[10, 10], [10, 10], [10]]


def test_a_batch_stays_within_the_token_budget_of_one_request() -> None:
    """Seen with OpenRouter on 02.12.2026: its provider refuses a request whose texts together
    are longer than the model's context, although each text alone fits."""
    batches = tasks.embedding_batches(
        rows(3000, 2000, 2000, 500, 5500), max_texts=32, max_tokens=6000
    )

    assert sizes(batches) == [[3000, 2000], [2000, 500], [5500]]


def test_a_chunk_over_the_budget_is_sent_alone_not_dropped() -> None:
    batches = tasks.embedding_batches(rows(100, 9000, 100), max_texts=32, max_tokens=6000)

    assert sizes(batches) == [[100], [9000], [100]]
    assert [row[0] for batch in batches for row in batch] == [0, 1, 2]  # order kept


async def test_the_token_budget_comes_from_the_settings(
    ctx: dict[str, Any], book: Book, queued_job: Job, monkeypatch: pytest.MonkeyPatch
) -> None:
    embedding = Embedding()
    use_embedding(monkeypatch, embedding)
    monkeypatch.setenv("EMBEDDING_BATCH_TOKENS", "1")  # every chunk is over it
    tasks.get_settings.cache_clear()
    try:
        await process_book(ctx, str(queued_job.id))
    finally:
        tasks.get_settings.cache_clear()

    assert embedding.batches
    assert all(len(batch) == 1 for batch in embedding.batches)
