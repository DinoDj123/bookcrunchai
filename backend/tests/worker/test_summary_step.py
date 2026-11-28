"""The reduce step the worker picks for generate_summary (app.worker.summary_step): Track A's
write_book_summary by default, or the fake that makes no LLM call."""

import pytest

from app.llm.fake import FakeLLMClient
from app.parsing import ChapterKind, count_words
from app.pipeline import DEFAULT_NOTES_BUDGET_TOKENS
from app.pipeline.summary import (
    KEY_IDEAS_COUNT,
    TARGET_WORDS,
    BookForSummary,
    BookSummaryDraft,
    ChapterNotes,
    write_book_summary,
)
from app.worker.summary_step import (
    fake_write_book_summary,
    get_write_book_summary,
    summary_implementation,
)

pytestmark = pytest.mark.anyio


def book(count: int) -> BookForSummary:
    return BookForSummary(
        title="A Book",
        author=None,
        chapters=tuple(
            ChapterNotes(
                position=position,
                title=f"Chapter {position}",
                kind=ChapterKind.CHAPTER,
                word_count=1000 * position,
                notes=f"Notes of chapter {position} with a few words.",
            )
            for position in range(1, count + 1)
        ),
    )


async def fake_summary(count: int = 4, length: str = "5min") -> BookSummaryDraft:
    return await fake_write_book_summary(
        book(count),
        length=length,  # type: ignore[arg-type]
        language="en",
        llm=FakeLLMClient(),
        model="any",
        budget_tokens=DEFAULT_NOTES_BUDGET_TOKENS,
    )


@pytest.mark.parametrize("length", ["5min", "15min"])
@pytest.mark.parametrize("count", [1, 4, 60])
async def test_fake_summary_has_the_target_length_and_every_chapter(
    length: str, count: int
) -> None:
    draft = await fake_summary(count, length)

    texts = [draft.overview]
    texts += [chapter.content for chapter in draft.chapter_summaries]
    texts += [idea.text for idea in draft.key_ideas]
    assert sum(count_words(text) for text in texts) == TARGET_WORDS[length]
    assert draft.word_count == TARGET_WORDS[length]
    assert [chapter.position for chapter in draft.chapter_summaries] == list(range(1, count + 1))
    assert all(chapter.content for chapter in draft.chapter_summaries)
    assert len(draft.key_ideas) == KEY_IDEAS_COUNT[length][0]
    assert {idea.position for idea in draft.key_ideas} <= set(range(1, count + 1))
    assert draft.warnings == ()


async def test_fake_summary_names_the_language_and_the_book() -> None:
    draft = await fake_write_book_summary(
        book(2),
        length="5min",
        language="cnr",
        llm=FakeLLMClient(),
        model="any",
        budget_tokens=DEFAULT_NOTES_BUDGET_TOKENS,
    )
    assert "cnr" in draft.overview
    assert "A Book" in draft.overview


async def test_fake_makes_no_llm_call() -> None:
    llm = FakeLLMClient()
    await fake_write_book_summary(
        book(3),
        length="15min",
        language="en",
        llm=llm,
        model="any",
        budget_tokens=DEFAULT_NOTES_BUDGET_TOKENS,
    )
    assert llm.calls == []


def test_the_implementation_is_picked_by_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOOKCRUNCH_SUMMARY", "fake")
    assert summary_implementation() == "fake"
    assert get_write_book_summary() is fake_write_book_summary
    monkeypatch.setenv("BOOKCRUNCH_SUMMARY", " Real ")
    assert summary_implementation() == "real"
    assert get_write_book_summary() is write_book_summary
    monkeypatch.delenv("BOOKCRUNCH_SUMMARY")
    assert get_write_book_summary() is write_book_summary  # default
    monkeypatch.setenv("BOOKCRUNCH_SUMMARY", "something-else")
    with pytest.raises(ValueError, match="BOOKCRUNCH_SUMMARY must be 'fake' or 'real'"):
        get_write_book_summary()
