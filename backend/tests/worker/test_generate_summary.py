"""generate_summary (FR-008, FR-009, FR-014): the reduce step on the chapter notes, what is stored,
and how failures end the job and the summary. Uses the fake parser, chunker, notes and reduce
step, and a FakeLLMClient where Track A's reduce step is tried; never a real model. Needs
TEST_DATABASE_URL."""

import asyncio
import dataclasses
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import arq
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Book, Chapter, ChapterSummary, Job, KeyIdea, Summary, UsageStep
from app.llm.base import LLMClient, LLMError, LLMErrorCode
from app.llm.fake import FakeLLMClient
from app.parsing import ChapterKind
from app.pipeline.summary import (
    KEY_IDEAS_COUNT,
    TARGET_WORDS,
    BookForSummary,
    BookSummaryDraft,
    ChapterNotes,
    SummaryError,
    allocate_words,
)
from app.worker import tasks
from app.worker.jobs import MAX_TRIES
from app.worker.settings import WorkerSettings
from app.worker.summary_step import fake_write_book_summary
from app.worker.tasks import (
    COST_LIMIT_MESSAGE,
    LLM_UNAVAILABLE_MESSAGE,
    STALE_AFTER_SECONDS,
    SUMMARY_ERROR_MESSAGE,
    SUMMARY_INVALID_MESSAGE,
    SUMMARY_TIMEOUT_MESSAGE,
    fail_stale_jobs,
    generate_summary,
    process_book,
)

pytestmark = pytest.mark.anyio

# The fake parser's book: 1 Preface (front matter), 2-4 chapters, 5 Notes (back matter, no notes).
SUMMARY_POSITIONS = [1, 2, 3, 4]


@pytest.fixture
async def ready_book(
    ctx: dict[str, Any], session: AsyncSession, book: Book, queued_job: Job
) -> Book:
    """The fixture book after process_book: chapters with fake notes, status ready."""
    await process_book(ctx, str(queued_job.id))
    await session.refresh(book)
    assert book.status == "ready"
    return book


async def request_summary(
    session: AsyncSession, book: Book, length: str = "5min", language: str = "cnr"
) -> tuple[Summary, Job]:
    """What POST /books/{id}/summaries saves before it enqueues the job."""
    summary = Summary(
        id=uuid.uuid4(), book_id=book.id, length=length, language=language, status="queued"
    )
    session.add(summary)
    await session.flush()
    job = Job(
        id=uuid.uuid4(),
        book_id=book.id,
        type="generate_summary",
        status="queued",
        params={"summary_id": str(summary.id), "length": length, "language": language},
    )
    session.add(job)
    await session.flush()
    return summary, job


async def refresh(session: AsyncSession, *rows: Any) -> None:
    for row in rows:
        await session.refresh(row)


async def stored_chapter_positions(session: AsyncSession, summary: Summary) -> list[int]:
    rows = await session.scalars(
        select(Chapter.position)
        .join(ChapterSummary, ChapterSummary.chapter_id == Chapter.id)
        .where(ChapterSummary.summary_id == summary.id)
        .order_by(Chapter.position)
    )
    return list(rows)


async def stored_key_ideas(session: AsyncSession, summary: Summary) -> list[tuple[int, str, int]]:
    rows = await session.execute(
        select(KeyIdea.position, KeyIdea.text, Chapter.position)
        .join(Chapter, Chapter.id == KeyIdea.chapter_id)
        .where(KeyIdea.summary_id == summary.id)
        .order_by(KeyIdea.position)
    )
    return [tuple(row) for row in rows]  # type: ignore[misc]


def use_summary(monkeypatch: pytest.MonkeyPatch, write: Any) -> None:
    monkeypatch.setattr(tasks, "get_write_book_summary", lambda: write)


def returning(*results: BookSummaryDraft | Exception) -> tuple[Any, list[int]]:
    """A reduce step that returns (or raises) the given results in turn; also the call count."""
    calls: list[int] = []

    async def write(*_args: Any, **_kwargs: Any) -> BookSummaryDraft:
        calls.append(1)
        result = results[len(calls) - 1]
        if isinstance(result, Exception):
            raise result
        return result

    return write, calls


async def book_for_summary(session: AsyncSession, book: Book) -> BookForSummary:
    """What the worker gives the reduce step: the chapters that have notes, in order."""
    rows = await session.scalars(
        select(Chapter).where(Chapter.book_id == book.id).order_by(Chapter.position)
    )
    return BookForSummary(
        title=book.title,
        author=book.author,
        chapters=tuple(
            ChapterNotes(c.position, c.title, ChapterKind(c.kind), c.word_count, c.notes)
            for c in rows
            if c.notes
        ),
    )


async def valid_draft(session: AsyncSession, book: Book, length: str = "5min") -> BookSummaryDraft:
    return await fake_write_book_summary(
        await book_for_summary(session, book),
        length=length,  # type: ignore[arg-type]
        language="en",
        llm=FakeLLMClient(),
        model="m",
        budget_tokens=6000,
    )


def words(count: int, word: str = "word") -> str:
    return " ".join([word] * count)


# --------------------------------------------------------------------------- success


@pytest.mark.parametrize("length", ["5min", "15min"])
async def test_summary_is_stored(
    length: str, ctx: dict[str, Any], session: AsyncSession, ready_book: Book
) -> None:
    summary, job = await request_summary(session, ready_book, length=length)

    await generate_summary(ctx, str(job.id))
    await refresh(session, summary, job, ready_book)

    assert summary.status == "ready"
    assert summary.overview and "cnr" in summary.overview
    assert summary.word_count == TARGET_WORDS[length]
    assert summary.model == "fake"
    assert await stored_chapter_positions(session, summary) == SUMMARY_POSITIONS
    ideas = await stored_key_ideas(session, summary)
    assert [position for position, _, _ in ideas] == list(range(1, KEY_IDEAS_COUNT[length][0] + 1))
    assert {chapter for _, _, chapter in ideas} <= set(SUMMARY_POSITIONS)
    assert job.status == "done"
    assert job.stage == "reduce"
    assert job.progress == 100
    assert ready_book.status == "ready"


async def test_reduce_step_gets_the_chapter_notes_and_the_choices(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}

    async def write(book: BookForSummary, **kwargs: Any) -> BookSummaryDraft:
        seen.update(kwargs, book=book)
        return await fake_write_book_summary(book, **kwargs)

    use_summary(monkeypatch, write)
    summary, job = await request_summary(session, ready_book, length="15min", language="en")
    await generate_summary(ctx, str(job.id))

    expected = await book_for_summary(session, ready_book)
    assert [chapter.position for chapter in expected.chapters] == SUMMARY_POSITIONS
    assert seen["book"] == expected
    assert seen["length"] == "15min"
    assert seen["language"] == "en"
    settings = tasks.get_settings()
    assert seen["model"] == settings.llm_model_strong
    assert seen["budget_tokens"] == settings.notes_budget_tokens
    assert seen["context_tokens"] == settings.llm_context_tokens


async def test_ready_summary_is_not_written_again(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary, job = await request_summary(session, ready_book)
    await generate_summary(ctx, str(job.id))
    await refresh(session, summary)
    first_overview = summary.overview

    # The same summary requested by a second job (a duplicate delivery, for example).
    write, calls = returning()
    use_summary(monkeypatch, write)
    second = Job(
        id=uuid.uuid4(),
        book_id=ready_book.id,
        type="generate_summary",
        status="queued",
        params=job.params,
    )
    session.add(second)
    await session.flush()
    await generate_summary(ctx, str(second.id))
    await refresh(session, summary, second)

    assert calls == []
    assert summary.overview == first_overview
    assert second.status == "done"


async def test_invalid_summary_fails_the_summary_but_not_the_book(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The reduce step has already asked the model twice (app.pipeline.summary, rule 1 for the
    # caller), so the worker does not call it again.
    write, calls = returning(SummaryError(["summary: no summary for chapters [2]"]))
    use_summary(monkeypatch, write)
    summary, job = await request_summary(session, ready_book)

    await generate_summary(ctx, str(job.id))
    await refresh(session, summary, job, ready_book)

    assert len(calls) == 1
    assert job.status == "failed"
    assert job.attempts == 1
    assert job.error_code == "SUMMARY_INVALID"
    assert job.error_message == SUMMARY_INVALID_MESSAGE
    assert summary.status == "failed"
    assert summary.overview is None
    assert ready_book.status == "ready"


async def test_summary_with_warnings_is_stored_and_the_warnings_are_logged(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A length outside 15 % of the target and a discarded key idea do not fail a summary
    # (rule 3 for the caller, FR-009): the reduce step reports them as warnings.
    draft = dataclasses.replace(
        await valid_draft(session, ready_book),
        word_count=700,
        warnings=("the summary has 700 words; the target is 1100 (935-1265)",),
    )
    write, _ = returning(draft)
    use_summary(monkeypatch, write)
    summary, job = await request_summary(session, ready_book)
    # Recorded here and not with caplog: the migrations of the test database configure logging
    # from alembic.ini, which switches the loggers that already exist off.
    logged: list[str] = []
    monkeypatch.setattr(
        tasks.logger, "warning", lambda message, *args: logged.append(message % args)
    )

    await generate_summary(ctx, str(job.id))
    await refresh(session, summary, job)

    assert summary.status == "ready"
    assert summary.word_count == 700
    assert job.status == "done"
    assert any("the summary has 700 words" in line for line in logged)


async def test_real_reduce_step_with_a_fake_model(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The default (BOOKCRUNCH_SUMMARY not set): Track A's write_book_summary, here with a model
    that answers with a valid summary and one key idea of a chapter that does not exist."""
    monkeypatch.delenv("BOOKCRUNCH_SUMMARY")
    plan = allocate_words(await book_for_summary(session, ready_book), "5min")
    answer = {
        "overview": words(plan.overview),
        "chapters": [
            {"chapter_position": position, "content": words(count, f"chapter{position}")}
            for position, count in plan.chapters.items()
        ],
        "key_ideas": [{"text": "From nowhere.", "chapter_position": 99}]
        + [
            {"text": words(plan.key_ideas // 5, f"idea{n}"), "chapter_position": position}
            for n, position in enumerate([1, 2, 3, 4, 2], start=1)
        ],
    }
    llm = FakeLLMClient([json.dumps(answer)])
    made_for: list[tuple[Any, Any]] = []

    def make_llm_client(_session_factory: Any, book_id: Any, job_id: Any) -> LLMClient:
        made_for.append((book_id, job_id))
        return llm

    monkeypatch.setattr(tasks, "make_llm_client", make_llm_client)
    summary, job = await request_summary(session, ready_book, length="5min", language="en")

    await generate_summary(ctx, str(job.id))
    await refresh(session, summary, job)

    strong = tasks.get_settings().llm_model_strong
    assert job.status == "done"
    assert summary.status == "ready"
    assert summary.model == strong
    assert summary.overview == words(plan.overview)
    assert summary.word_count == plan.overview + sum(plan.chapters.values()) + 5 * (
        plan.key_ideas // 5
    )
    assert await stored_chapter_positions(session, summary) == SUMMARY_POSITIONS
    ideas = await stored_key_ideas(session, summary)
    assert [(position, chapter) for position, _, chapter in ideas] == [
        (1, 1),
        (2, 2),
        (3, 3),
        (4, 4),
        (5, 2),
    ]  # the idea of chapter 99 is dropped and the positions have no gap
    assert made_for == [(ready_book.id, job.id)]  # usage and the cost limit count for this book
    assert [(call.step, call.model) for call in llm.calls] == [(UsageStep.REDUCE, strong)]


async def test_book_without_chapter_notes_fails(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book
) -> None:
    for chapter in await session.scalars(select(Chapter).where(Chapter.book_id == ready_book.id)):
        chapter.notes = None
    await session.flush()
    summary, job = await request_summary(session, ready_book)

    await generate_summary(ctx, str(job.id))
    await refresh(session, summary, job)

    assert job.status == "failed"
    assert job.error_code == "NO_CHAPTER_NOTES"
    assert job.error_message == SUMMARY_ERROR_MESSAGE  # about the summary, not the book
    assert summary.status == "failed"


# --------------------------------------------------------------------------- LLM failures


async def test_cost_limit_fails_at_once(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    write, calls = returning(LLMError(LLMErrorCode.COST_LIMIT_EXCEEDED, "limit", retryable=False))
    use_summary(monkeypatch, write)
    summary, job = await request_summary(session, ready_book)

    await generate_summary(ctx, str(job.id))
    await refresh(session, summary, job, ready_book)

    assert len(calls) == 1
    assert job.error_code == "COST_LIMIT_EXCEEDED"
    assert job.error_message == COST_LIMIT_MESSAGE
    assert summary.status == "failed"
    assert ready_book.status == "ready"


async def test_unavailable_llm_is_retried_by_the_queue(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    unavailable = LLMError(LLMErrorCode.LLM_UNAVAILABLE, "overloaded", retryable=True)
    write, _ = returning(unavailable)
    use_summary(monkeypatch, write)
    summary, job = await request_summary(session, ready_book)

    with pytest.raises(arq.Retry) as retried:
        await generate_summary(ctx, str(job.id))
    await refresh(session, summary, job)
    # The long wait of an unavailable LLM service (issue #33), in ARQ's milliseconds.
    assert retried.value.defer_score == 30_000
    assert summary.status == "running"
    assert job.status == "running"

    # The next try succeeds.
    use_summary(monkeypatch, fake_write_book_summary)
    await generate_summary(ctx | {"job_try": 2}, str(job.id))
    await refresh(session, summary, job)
    assert summary.status == "ready"
    assert job.status == "done"


async def test_unavailable_llm_on_the_last_try_fails(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    write, _ = returning(LLMError(LLMErrorCode.LLM_UNAVAILABLE, "overloaded", retryable=True))
    use_summary(monkeypatch, write)
    summary, job = await request_summary(session, ready_book)

    await generate_summary(ctx | {"job_try": MAX_TRIES}, str(job.id))
    await refresh(session, summary, job)

    assert job.error_code == "LLM_UNAVAILABLE"
    assert job.error_message == LLM_UNAVAILABLE_MESSAGE
    assert summary.status == "failed"


async def test_bug_in_the_reduce_step_fails_at_once(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    write, calls = returning(RuntimeError("bug"))
    use_summary(monkeypatch, write)
    summary, job = await request_summary(session, ready_book)

    await generate_summary(ctx, str(job.id))
    await refresh(session, summary, job)

    assert len(calls) == 1
    assert job.error_code == "SUMMARY_INTERNAL_ERROR"
    assert job.error_message == SUMMARY_ERROR_MESSAGE
    assert summary.status == "failed"


async def test_summary_that_takes_too_long_fails(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def slow(*_args: Any, **_kwargs: Any) -> BookSummaryDraft:
        await asyncio.sleep(5)
        raise AssertionError("not reached")

    monkeypatch.setattr(tasks, "SUMMARY_TIMEOUT_SECONDS", 0.05)
    use_summary(monkeypatch, slow)
    summary, job = await request_summary(session, ready_book)

    await generate_summary(ctx, str(job.id))
    await refresh(session, summary, job)

    assert job.error_code == "SUMMARY_TIMEOUT"
    assert job.error_message == SUMMARY_TIMEOUT_MESSAGE
    assert summary.status == "failed"


def test_summary_time_limit_is_below_the_job_timeout() -> None:
    assert tasks.SUMMARY_TIMEOUT_SECONDS < tasks.JOB_TIMEOUT_SECONDS


# --------------------------------------------------------------------------- old and new jobs


async def newer_job(session: AsyncSession, job: Job) -> Job:
    """A second job for the same summary, as a POST after the first job failed creates it."""
    await session.refresh(job)
    newer = Job(
        id=uuid.uuid4(),
        book_id=job.book_id,
        type="generate_summary",
        status="queued",
        params=job.params,
        created_at=job.created_at + timedelta(minutes=15),
    )
    session.add(newer)
    await session.flush()
    return newer


async def test_old_job_does_not_write_a_summary_a_newer_job_owns(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary, old = await request_summary(session, ready_book)
    await newer_job(session, old)
    write, calls = returning()
    use_summary(monkeypatch, write)

    await generate_summary(ctx, str(old.id))
    await refresh(session, summary, old)

    assert calls == []  # nothing paid
    assert summary.status == "queued"  # left to the newer job
    assert old.status == "done"


async def test_newer_job_arriving_during_the_call_wins(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary, old = await request_summary(session, ready_book)

    async def write(*args: Any, **kwargs: Any) -> BookSummaryDraft:
        await newer_job(session, old)  # the user asked again while the model was writing
        return await fake_write_book_summary(*args, **kwargs)

    use_summary(monkeypatch, write)
    await generate_summary(ctx, str(old.id))
    await refresh(session, summary)

    assert summary.status == "running"  # not stored by the old job
    assert await stored_chapter_positions(session, summary) == []


async def test_old_job_failing_leaves_the_newer_jobs_summary_alone(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book
) -> None:
    summary, old = await request_summary(session, ready_book)
    await newer_job(session, old)
    old.status = "running"
    old.started_at = datetime.now(UTC) - timedelta(seconds=STALE_AFTER_SECONDS + 60)
    await session.flush()

    assert await fail_stale_jobs(ctx) == 1
    await refresh(session, summary, old)

    assert old.status == "failed"
    assert summary.status == "queued"


# --------------------------------------------------------------------------- worker wiring


async def test_stale_summary_job_fails_its_summary_and_not_the_book(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book
) -> None:
    summary, job = await request_summary(session, ready_book)
    summary.status = "running"
    job.status = "running"
    job.started_at = datetime.now(UTC) - timedelta(seconds=STALE_AFTER_SECONDS + 60)
    await session.flush()

    assert await fail_stale_jobs(ctx) == 1
    await refresh(session, summary, job, ready_book)

    assert job.status == "failed"
    assert job.error_message == SUMMARY_ERROR_MESSAGE
    assert summary.status == "failed"
    assert ready_book.status == "ready"


async def test_summary_job_with_no_tries_left_fails_with_the_summary_message(
    ctx: dict[str, Any], session: AsyncSession, ready_book: Book
) -> None:
    summary, job = await request_summary(session, ready_book)

    # One try more than MAX_TRIES: the earlier ones died with the worker (app.worker.jobs).
    await generate_summary(ctx | {"job_try": MAX_TRIES + 1}, str(job.id))
    await refresh(session, summary, job)

    assert (job.status, job.error_code) == ("failed", "INTERNAL_ERROR")
    assert job.error_message == SUMMARY_ERROR_MESSAGE
    assert summary.status == "failed"


def test_worker_runs_generate_summary() -> None:
    assert generate_summary in WorkerSettings.functions
