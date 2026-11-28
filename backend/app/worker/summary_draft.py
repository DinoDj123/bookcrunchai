"""TEMPORARY: the book summary (reduce step) as proposed in the worker's draft contract, with a
fake implementation, so that generate_summary can be built and tested before Track A's code is
used. Chunking and chapter notes are in app.pipeline (pipeline contract 1.0).

    BOOKCRUNCH_SUMMARY=fake   a summary of the target length without any LLM call (default; "real"
                              is not wired yet)
    FAKE_SUMMARY_DELAY=5      waits 5 seconds before the summary, to see its job in the UI
"""

import asyncio
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.db.models import Language, SummaryLength
from app.llm.base import LLMClient
from app.parsing import count_words
from app.pipeline import PipelineContractViolation

# The book summary (FR-008, FR-009): 220 words per minute, accepted within 15 %, and how many key
# ideas each length has. The word count covers everything the reader reads: the overview, the
# chapter summaries and the key ideas.
TARGET_WORDS = {SummaryLength.FIVE_MIN: 1100, SummaryLength.FIFTEEN_MIN: 3300}
LENGTH_TOLERANCE = 0.15
KEY_IDEA_RANGE = {SummaryLength.FIVE_MIN: (5, 10), SummaryLength.FIFTEEN_MIN: (10, 15)}


@dataclass(frozen=True, slots=True)
class ChapterForSummary:
    """One chapter the summary is built from: only chapters with notes, in reading order."""

    position: int
    title: str
    notes: str


@dataclass(frozen=True, slots=True)
class ChapterSummaryDraft:
    chapter_position: int  # one of the positions of the ChapterForSummary items
    content: str  # in the output language


@dataclass(frozen=True, slots=True)
class KeyIdeaDraft:
    text: str
    chapter_position: int  # the chapter the idea comes from (FR-009)


@dataclass(frozen=True, slots=True)
class SummaryDraft:
    """What the reduce step returns (FR-008); the real one parses it from the model's JSON."""

    overview: str  # one paragraph
    chapters: tuple[ChapterSummaryDraft, ...]  # in reading order
    key_ideas: tuple[KeyIdeaDraft, ...]  # in the order shown


# write_book_summary(title, chapters, *, length, language, llm, model) -> SummaryDraft. The real one
# calls the LLM with UsageStep.REDUCE and raises LLMError for a failed call.
WriteBookSummaryFn = Callable[..., Awaitable[SummaryDraft]]


def summary_word_count(draft: SummaryDraft) -> int:
    """Words the reader reads: overview, chapter summaries and key ideas (summaries.word_count)."""
    texts = [draft.overview]
    texts += [chapter.content for chapter in draft.chapters]
    texts += [idea.text for idea in draft.key_ideas]
    return sum(count_words(text) for text in texts)


def drop_invalid_key_ideas(draft: SummaryDraft, positions: set[int]) -> SummaryDraft:
    """FR-009: a key idea that points to a chapter the summary was not built from is discarded, not
    a reason to reject the whole summary. So is an empty one."""
    kept = tuple(
        idea
        for idea in draft.key_ideas
        if idea.chapter_position in positions and count_words(idea.text) > 0
    )
    return SummaryDraft(overview=draft.overview, chapters=draft.chapters, key_ideas=kept)


def validate_summary(draft: SummaryDraft, positions: set[int], length: SummaryLength) -> None:
    """FR-008: valid structure, existing chapter references, length within 15 % of the target, and
    the number of key ideas of FR-009. Call drop_invalid_key_ideas() first. A chapter the model
    left out is accepted; an unknown or repeated one is not. Raises PipelineContractViolation with
    every problem found."""
    problems: list[str] = []
    if count_words(draft.overview) == 0:
        problems.append("the overview is empty")
    if not draft.chapters:
        problems.append("there are no chapter summaries")
    seen: set[int] = set()
    for chapter in draft.chapters:
        position = chapter.chapter_position
        if position not in positions:
            problems.append(f"a summary of unknown chapter {position}")
        elif position in seen:
            problems.append(f"a summary of chapter {position} more than once")
        seen.add(position)
        if count_words(chapter.content) == 0:
            problems.append(f"the summary of chapter {position} is empty")

    target = TARGET_WORDS[length]
    low = round(target * (1 - LENGTH_TOLERANCE))
    high = round(target * (1 + LENGTH_TOLERANCE))
    words = summary_word_count(draft)
    if not low <= words <= high:
        problems.append(f"{words} words, outside {low}-{high}")
    fewest, most = KEY_IDEA_RANGE[length]
    if not fewest <= len(draft.key_ideas) <= most:
        problems.append(f"{len(draft.key_ideas)} key ideas, not {fewest}-{most}")

    if problems:
        raise PipelineContractViolation(problems)


# --------------------------------------------------------------------------- fake


def _filler(source: str, count: int) -> str:
    """count words taken in turn from source."""
    words = source.split() or ["fake"]
    return " ".join(words[n % len(words)] for n in range(count))


async def fake_write_book_summary(
    title: str,
    chapters: tuple[ChapterForSummary, ...],
    *,
    length: SummaryLength,
    language: Language,
    llm: LLMClient,
    model: str,
) -> SummaryDraft:
    """A summary of exactly the target length, made of the chapter notes' own words, with the
    fewest key ideas allowed. Makes no LLM call and costs nothing."""
    delay = float(os.getenv("FAKE_SUMMARY_DELAY", "0"))
    if delay > 0:
        await asyncio.sleep(delay)
    fewest, _ = KEY_IDEA_RANGE[length]
    key_ideas = tuple(
        KeyIdeaDraft(f"Fake key idea {n}.", chapters[(n - 1) % len(chapters)].position)
        for n in range(1, fewest + 1)
    )
    overview = f"Fake {language} overview of “{title}” from {len(chapters)} chapters."
    used = count_words(overview) + sum(count_words(idea.text) for idea in key_ideas)
    share, extra = divmod(TARGET_WORDS[length] - used, len(chapters))
    summaries = tuple(
        ChapterSummaryDraft(
            chapter.position, _filler(chapter.notes, max(1, share + (1 if i < extra else 0)))
        )
        for i, chapter in enumerate(chapters)
    )
    return SummaryDraft(overview=overview, chapters=summaries, key_ideas=key_ideas)


# --------------------------------------------------------------------------- choosing


def summary_implementation() -> str:
    """'fake' or 'real'; the fake needs no LLM client (and no API key)."""
    name = os.getenv("BOOKCRUNCH_SUMMARY", "fake").strip().lower()
    if name == "fake":
        return name
    raise ValueError(f"BOOKCRUNCH_SUMMARY must be 'fake' until the real one is wired, got {name!r}")


def get_write_book_summary() -> WriteBookSummaryFn:
    summary_implementation()
    return fake_write_book_summary
