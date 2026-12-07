"""process_book after parsing: chunking and chapter notes, how a retried job continues, and how LLM
failures are mapped. The embedding stage between the two has its own file
(test_embedding_stage.py). Uses the fakes of app.pipeline and the fake parser, and FakeLLMClient
where the real chunker and notes are tried; never a real model. Needs TEST_DATABASE_URL (see
tests/conftest.py)."""

import asyncio
from typing import Any

import arq
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Book, Chapter, Chunk, Job, UsageStep
from app.llm.base import LLMClient, LLMError, LLMErrorCode
from app.llm.fake import FakeLLMClient
from app.pipeline import DEFAULT_NOTES_BUDGET_TOKENS, ChapterForNotes, ChunkDraft
from app.pipeline.fake import fake_write_chapter_notes
from app.worker import tasks
from app.worker.jobs import GENERIC_ERROR_MESSAGE, MAX_TRIES
from app.worker.tasks import (
    COST_LIMIT_MESSAGE,
    LLM_UNAVAILABLE_MESSAGE,
    PROGRESS_EMBEDDED,
    _notes_progress,
    process_book,
)

pytestmark = pytest.mark.anyio

# The fake parser's book: 1 Preface (front matter), 2-4 chapters, 5 Notes (back matter).
NOTES_POSITIONS = [1, 2, 3, 4]


async def chapters_of(session: AsyncSession, book: Book) -> list[Chapter]:
    rows = await session.scalars(
        select(Chapter).where(Chapter.book_id == book.id).order_by(Chapter.position)
    )
    chapters = list(rows)
    for chapter in chapters:
        await session.refresh(chapter)
    return chapters


async def chunks_of(session: AsyncSession, chapter: Chapter) -> list[Chunk]:
    rows = await session.scalars(
        select(Chunk).where(Chunk.chapter_id == chapter.id).order_by(Chunk.position)
    )
    return list(rows)


async def chunk_count(session: AsyncSession, book: Book) -> int:
    count = await session.scalar(
        select(func.count()).select_from(Chunk).where(Chunk.book_id == book.id)
    )
    return count or 0


def use_notes(monkeypatch: pytest.MonkeyPatch, write: Any) -> None:
    monkeypatch.setattr(tasks, "get_write_chapter_notes", lambda: write)


def failing_at(position: int, error: Exception) -> Any:
    """Notes that fail for one chapter, a moment after the others have their notes."""

    async def write(chapter: ChapterForNotes, **kwargs: Any) -> str:
        if chapter.position == position:
            await asyncio.sleep(0.05)
            raise error
        return await fake_write_chapter_notes(chapter, **kwargs)

    return write


# --------------------------------------------------------------------------- success


async def test_chunks_are_stored_for_every_chapter(
    ctx: dict[str, Any], session: AsyncSession, book: Book, queued_job: Job
) -> None:
    await process_book(ctx, str(queued_job.id))

    for chapter in await chapters_of(session, book):
        chunks = await chunks_of(session, chapter)
        assert [chunk.position for chunk in chunks] == list(range(1, len(chunks) + 1))
        assert sum(len(chunk.text.split()) for chunk in chunks) == chapter.word_count
        assert all(chunk.book_id == book.id for chunk in chunks)
        assert all(chunk.token_count > 0 for chunk in chunks)
        assert all(chunk.page_start is None for chunk in chunks)  # EPUB


async def test_pdf_chunks_have_pages(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FAKE_PARSER_FORMAT", "pdf")

    await process_book(ctx, str(queued_job.id))

    for chapter in await chapters_of(session, book):
        pages = [chunk.page_start for chunk in await chunks_of(session, chapter)]
        assert all(isinstance(page, int) and page >= 1 for page in pages)
        assert pages == sorted(pages)


async def test_notes_are_written_for_front_matter_and_chapters_only(
    ctx: dict[str, Any], session: AsyncSession, book: Book, queued_job: Job
) -> None:
    await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    chapters = await chapters_of(session, book)
    assert [c.position for c in chapters if c.notes] == NOTES_POSITIONS
    assert chapters[0].notes is not None and chapters[0].notes.startswith("Fake notes for")
    assert chapters[4].kind == "back_matter" and chapters[4].notes is None
    assert book.status == "ready"
    assert queued_job.status == "done"
    assert queued_job.stage == "chapter_notes"
    assert queued_job.progress == 100


async def test_notes_get_the_chunks_and_the_book_language(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[int, tuple[ChapterForNotes, str | None, str, int]] = {}

    async def write(
        chapter: ChapterForNotes,
        *,
        language: str | None,
        llm: LLMClient,
        model: str,
        budget_tokens: int,
    ) -> str:
        seen[chapter.position] = (chapter, language, model, budget_tokens)
        return "Notes."

    use_notes(monkeypatch, write)
    await process_book(ctx, str(queued_job.id))

    assert sorted(seen) == NOTES_POSITIONS
    chapter_2 = (await chapters_of(session, book))[1]
    item, language, model, budget_tokens = seen[2]
    assert item.title == chapter_2.title
    assert item.chunks == tuple(chunk.text for chunk in await chunks_of(session, chapter_2))
    assert language == "en"
    assert model == tasks.get_settings().llm_model_fast
    assert budget_tokens == DEFAULT_NOTES_BUDGET_TOKENS


async def test_notes_budget_comes_from_the_settings(
    ctx: dict[str, Any],
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    budgets: set[int] = set()

    async def write(_chapter: ChapterForNotes, *, budget_tokens: int, **_kwargs: Any) -> str:
        budgets.add(budget_tokens)
        return "Notes."

    monkeypatch.setenv("NOTES_BUDGET_TOKENS", "3000")
    get_settings.cache_clear()
    use_notes(monkeypatch, write)
    try:
        await process_book(ctx, str(queued_job.id))
    finally:
        get_settings.cache_clear()

    assert budgets == {3000}


def test_progress_fills_after_embedding() -> None:
    assert _notes_progress(0, 4) == PROGRESS_EMBEDDED
    assert _notes_progress(2, 4) == 65
    assert _notes_progress(4, 4) == 100
    assert _notes_progress(0, 0) == 100


# --------------------------------------------------------------------------- continuing a job


async def test_retried_job_continues_with_the_missing_notes(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unavailable = LLMError(LLMErrorCode.LLM_UNAVAILABLE, "overloaded", retryable=True)
    use_notes(monkeypatch, failing_at(3, unavailable))

    with pytest.raises(arq.Retry) as retried:
        await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    # The long wait of an unavailable LLM service (issue #33), in ARQ's milliseconds.
    assert retried.value.defer_score == 30_000
    assert queued_job.status == "running"
    assert book.status == "processing"
    assert [c.position for c in await chapters_of(session, book) if c.notes] == [1, 2, 4]
    chunk_ids = set(await session.scalars(select(Chunk.id).where(Chunk.book_id == book.id)))

    # The second try: no parsing, no chunking, only the chapter that has no notes.
    def no_parsing() -> Any:
        raise AssertionError("an already chunked book must not be parsed again")

    monkeypatch.setattr(tasks, "get_parse_book", no_parsing)
    written: list[int] = []

    async def write(chapter: ChapterForNotes, **_kwargs: Any) -> str:
        written.append(chapter.position)
        return "Notes of the second try."

    use_notes(monkeypatch, write)
    await process_book(ctx | {"job_try": 2}, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    assert written == [3]
    assert queued_job.status == "done"
    assert book.status == "ready"
    assert set(await session.scalars(select(Chunk.id).where(Chunk.book_id == book.id))) == (
        chunk_ids
    )
    assert [c.position for c in await chapters_of(session, book) if c.notes] == NOTES_POSITIONS


# --------------------------------------------------------------------------- failures


async def test_cost_limit_fails_the_book_and_keeps_its_chunks(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    limit = LLMError(LLMErrorCode.COST_LIMIT_EXCEEDED, "limit", retryable=False)
    use_notes(monkeypatch, failing_at(2, limit))

    await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    assert queued_job.status == "failed"
    assert queued_job.error_code == "COST_LIMIT_EXCEEDED"
    assert queued_job.error_message == COST_LIMIT_MESSAGE
    assert book.status == "failed"
    assert book.error_code == "COST_LIMIT_EXCEEDED"
    assert await chunk_count(session, book) > 0  # a retry continues from the notes


async def test_invalid_answers_of_the_model_are_tried_again_later(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # What the real notes raise after two invalid answers (pipeline contract 6.5): the same code
    # as a refused request, but retryable, and the worker decides by that (7.4).
    invalid = LLMError(LLMErrorCode.LLM_REQUEST_FAILED, "two invalid answers", retryable=True)
    use_notes(monkeypatch, failing_at(2, invalid))

    with pytest.raises(arq.Retry):
        await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    assert queued_job.status == "running"
    assert book.status == "processing"


async def test_request_that_cannot_succeed_fails_at_once(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    refused = LLMError(LLMErrorCode.LLM_REQUEST_FAILED, "bad request", retryable=False)
    use_notes(monkeypatch, failing_at(2, refused))

    await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)

    assert queued_job.status == "failed"
    assert queued_job.error_code == "LLM_REQUEST_FAILED"
    assert queued_job.error_message == GENERIC_ERROR_MESSAGE
    assert queued_job.attempts == 1


async def test_unavailable_llm_on_the_last_try_fails_with_its_own_message(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unavailable = LLMError(LLMErrorCode.LLM_UNAVAILABLE, "overloaded", retryable=True)
    use_notes(monkeypatch, failing_at(2, unavailable))

    await process_book(ctx | {"job_try": MAX_TRIES}, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    assert queued_job.status == "failed"
    assert queued_job.error_code == "LLM_UNAVAILABLE"
    assert queued_job.error_message == LLM_UNAVAILABLE_MESSAGE
    assert book.status == "failed"


@pytest.mark.parametrize(
    ("notes", "code"),
    [("", "NOTES_CONTRACT_VIOLATION"), (RuntimeError("bug"), "NOTES_INTERNAL_ERROR")],
)
async def test_broken_notes_fail_at_once(
    notes: str | Exception,
    code: str,
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def write(_chapter: ChapterForNotes, **_kwargs: Any) -> str:
        if isinstance(notes, Exception):
            raise notes
        return notes

    use_notes(monkeypatch, write)
    await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    assert queued_job.status == "failed"
    assert queued_job.error_code == code
    assert queued_job.error_message == GENERIC_ERROR_MESSAGE
    assert queued_job.attempts == 1
    assert book.status == "failed"


@pytest.mark.parametrize(
    ("chunker", "code"),
    [
        # Drops the last word of the chapter: text would be lost.
        (
            lambda chapter: (ChunkDraft(1, chapter.paragraphs[0].text, 1, 1, None),),
            "CHUNKER_CONTRACT_VIOLATION",
        ),
        (lambda _chapter: 1 / 0, "CHUNKER_INTERNAL_ERROR"),
    ],
)
async def test_broken_chunker_fails_at_once_and_stores_nothing(
    chunker: Any,
    code: str,
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tasks, "get_chunk_chapter", lambda: chunker)

    await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    assert queued_job.status == "failed"
    assert queued_job.error_code == code
    assert queued_job.error_message == GENERIC_ERROR_MESSAGE
    assert book.status == "failed"
    assert await chapters_of(session, book) == []
    assert await chunk_count(session, book) == 0


# --------------------------------------------------------------------------- real implementations


async def test_real_chunker_and_notes_with_a_fake_model(
    ctx: dict[str, Any],
    session: AsyncSession,
    book: Book,
    queued_job: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The defaults (BOOKCRUNCH_CHUNKER and BOOKCRUNCH_NOTES not set): Track A's chunker and notes,
    here with a model that answers every request with the same notes."""
    monkeypatch.delenv("BOOKCRUNCH_CHUNKER")
    monkeypatch.delenv("BOOKCRUNCH_NOTES")
    llm = FakeLLMClient(default_text="Here are the notes:\n\nThe narrator arrives and stays.")
    made_for: list[tuple[Any, Any]] = []

    def make_llm_client(_session_factory: Any, book_id: Any, job_id: Any) -> LLMClient:
        made_for.append((book_id, job_id))
        return llm

    monkeypatch.setattr(tasks, "make_llm_client", make_llm_client)

    await process_book(ctx, str(queued_job.id))
    await session.refresh(queued_job)
    await session.refresh(book)

    assert queued_job.status == "done"
    assert book.status == "ready"
    chapters = await chapters_of(session, book)
    for chapter in chapters:
        chunks = await chunks_of(session, chapter)
        assert sum(len(chunk.text.split()) for chunk in chunks) == chapter.word_count
    # The real notes clean the model's answer; the fake notes would start with "Fake notes for".
    assert [c.notes for c in chapters if c.notes] == ["The narrator arrives and stays."] * 4
    assert [c.position for c in chapters if c.notes] == NOTES_POSITIONS
    assert made_for == [(book.id, queued_job.id)]  # usage and the cost limit count for this book
    assert len(llm.calls) == len(NOTES_POSITIONS)
    assert {call.step for call in llm.calls} == {UsageStep.MAP}
    assert {call.model for call in llm.calls} == {tasks.get_settings().llm_model_fast}


def test_the_default_budget_of_the_settings_is_the_contract_default() -> None:
    assert get_settings().notes_budget_tokens == DEFAULT_NOTES_BUDGET_TOKENS
