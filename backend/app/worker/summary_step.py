"""The reduce step that generate_summary runs (FR-008): which implementation, and a fake one.

Track A's write_book_summary() (app.pipeline.summary) writes the summary with the model. For
working on the API or the UI without a model there is a fake with the same arguments and result:

    BOOKCRUNCH_SUMMARY  real -> app.pipeline.summary.write_book_summary  (default)
                        fake -> fake_write_book_summary: no LLM call, costs nothing
    FAKE_SUMMARY_DELAY=5     waits 5 seconds before the fake summary, to see its job in the UI

The choice is made here, in the worker, and not in app.pipeline like the chunker's and the
notes': the summary is not part of the pipeline contract (docs/contracts/pipeline.md) yet.
"""

import asyncio
import os
from typing import Protocol

from app.llm.base import LLMClient
from app.parsing import count_words
from app.pipeline.summary import (
    DEFAULT_CONTEXT_TOKENS,
    KEY_IDEAS_COUNT,
    TARGET_WORDS,
    BookForSummary,
    BookSummaryDraft,
    ChapterSummaryDraft,
    KeyIdeaDraft,
    SummaryLanguage,
    SummaryLength,
    write_book_summary,
)


class WriteBookSummaryFn(Protocol):
    """The signature of app.pipeline.summary.write_book_summary()."""

    async def __call__(
        self,
        book: BookForSummary,
        *,
        length: SummaryLength,
        language: SummaryLanguage,
        llm: LLMClient,
        model: str,
        budget_tokens: int,
        context_tokens: int = DEFAULT_CONTEXT_TOKENS,
    ) -> BookSummaryDraft: ...


def _filler(source: str, count: int) -> str:
    """count words taken in turn from source."""
    words = source.split() or ["fake"]
    return " ".join(words[n % len(words)] for n in range(count))


async def fake_write_book_summary(
    book: BookForSummary,
    *,
    length: SummaryLength,
    language: SummaryLanguage,
    llm: LLMClient,
    model: str,
    budget_tokens: int,
    context_tokens: int = DEFAULT_CONTEXT_TOKENS,
) -> BookSummaryDraft:
    """A summary of exactly the target length, made of the chapter notes' own words, with the
    fewest key ideas allowed. Makes no LLM call and costs nothing."""
    delay = float(os.getenv("FAKE_SUMMARY_DELAY", "0"))
    if delay > 0:
        await asyncio.sleep(delay)
    chapters = book.chapters
    fewest, _ = KEY_IDEAS_COUNT[length]
    key_ideas = tuple(
        KeyIdeaDraft(chapters[(n - 1) % len(chapters)].position, f"Fake key idea {n}.")
        for n in range(1, fewest + 1)
    )
    overview = f"Fake {language} overview of “{book.title}” from {len(chapters)} chapters."
    used = count_words(overview) + sum(count_words(idea.text) for idea in key_ideas)
    share, extra = divmod(TARGET_WORDS[length] - used, len(chapters))
    summaries = tuple(
        ChapterSummaryDraft(
            chapter.position, _filler(chapter.notes, max(1, share + (1 if i < extra else 0)))
        )
        for i, chapter in enumerate(chapters)
    )
    word_count = used + sum(count_words(summary.content) for summary in summaries)
    return BookSummaryDraft(
        overview=overview,
        chapter_summaries=summaries,
        key_ideas=key_ideas,
        word_count=word_count,
        warnings=(),
    )


def summary_implementation() -> str:
    """'fake' or 'real', from BOOKCRUNCH_SUMMARY."""
    name = os.getenv("BOOKCRUNCH_SUMMARY", "real").strip().lower()
    if name not in ("fake", "real"):
        raise ValueError(f"BOOKCRUNCH_SUMMARY must be 'fake' or 'real', got {name!r}")
    return name


def get_write_book_summary() -> WriteBookSummaryFn:
    if summary_implementation() == "fake":
        return fake_write_book_summary
    return write_book_summary
