"""write_book_summary(): the summary of a whole book from its chapter notes, the reduce step
(FR-008, FR-009).

No database and no I/O apart from the model, which is called only through `llm`.

Length. The target is 1,100 words for 5 minutes and 3,300 for 15 (220 words a minute). About 10 %
goes to the overview, 10 % to the key ideas and 80 % to the chapter summaries, shared in proportion
to the chapters' word counts with at least MIN_CHAPTER_WORDS each (allocate_words()). Every request
names the number of words for every chapter it covers.

Size of a request. Both the input and the output of every request are limited:
  - the output to MAX_OUTPUT_WORDS_PER_CALL words (max_tokens = words x 2 + 200), because small
    models often cut off or break a long JSON answer;
  - the input to min(budget_tokens, context_tokens - max_tokens - CONTEXT_MARGIN_TOKENS), so that
    the prompt and the longest allowed answer fit the model's context (8,192 tokens by default).
    RETRY_RESERVE_TOKENS of the input are kept free for the list of problems of a second try.

Requests. If the whole summary fits one request (input and output), one request returns it
(prompt book_summary): a 5-minute summary of a short book. Otherwise the chapters are cut into
groups of consecutive chapters; a group is closed when one more chapter would take it over its
input budget or would take its chapters' target words over MAX_OUTPUT_WORDS_PER_CALL. The groups
are summarised in parallel (summary_group) and one more request writes the overview and the key
ideas from the table of contents and the chapter summaries (summary_final); its output, about 20 %
of the target, is always below the limit; if its input does not fit, the chapter summaries are
shortened in that prompt only (final_prompt_within()). A 15-minute summary is always made in
groups. A chapter whose own target is over the limit gets a group of its own and keeps its target:
its words are not cut, only that request is longer. Every request is UsageStep.REDUCE.

Checks. An answer is JSON checked with a Pydantic model. Hard problems: no valid JSON or wrong
structure, a chapter without its summary, a summary of a chapter that is not asked for or given
twice, Cyrillic (U+0400-U+04FF) in any field, an empty field, too few or too many key ideas after
key ideas of unknown chapters are discarded (FR-009: such an idea is dropped, it does not fail the
summary). Soft problem: the length of the answer is outside +-15 % of its target.
An answer with any problem is asked for once more with the list of problems. If the second answer
still has a hard problem, SummaryError is raised (or the first answer is kept if it had only soft
problems). LLMError from the client is passed on unchanged.

Rules for the caller (the worker):
  1. Validation and the one retry happen only here. The caller does not validate the draft again
     and does not call again because of an invalid answer; it retries only an LLMError with
     retryable=True (through run_job). SummaryError means two invalid answers: fail the job.
  2. A chapter with notes but without a summary is a hard problem: retried once, then
     SummaryError. Every chapter of the book gets a summary, and key ideas link to chapters.
  3. A total length outside +-15 % of the target is a soft problem: the summary is accepted and
     the deviation is in warnings (to be logged). This also covers a 15-minute summary of a book
     too short to fill it.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ValidationError

from app.db.models import UsageStep
from app.parsing import ChapterKind, count_words

from .contract import DEFAULT_CONTEXT_TOKENS, estimate_tokens, needs_notes
from .notes import _gather_or_cancel
from .prompts import load_prompt

if TYPE_CHECKING:
    from app.llm.base import LLMClient

SummaryLength = Literal["5min", "15min"]
SummaryLanguage = Literal["en", "cnr"]

TARGET_WORDS: dict[str, int] = {"5min": 1100, "15min": 3300}  # FR-008, 220 words a minute
KEY_IDEAS_COUNT: dict[str, tuple[int, int]] = {"5min": (5, 10), "15min": (10, 15)}  # FR-009
OVERVIEW_SHARE = 0.10
KEY_IDEAS_SHARE = 0.10
MIN_CHAPTER_WORDS = 15
LENGTH_TOLERANCE = 0.15  # FR-008: +-15 %

# The model is allowed about two tokens a word plus a margin, so an answer of the right length is
# never cut off; a much longer one is (and then fails as invalid JSON).
TOKENS_PER_WORD = 2
MAX_TOKENS_MARGIN = 200

# The longest answer one request may be asked for (about 2,400 tokens with max_tokens below): the
# whole 5-minute summary. Small models cut off or break longer JSON answers.
MAX_OUTPUT_WORDS_PER_CALL = 1100

# The input of a request is limited so that the input, the longest allowed answer and a margin for
# the error of estimate_tokens() fit the model's context (DEFAULT_CONTEXT_TOKENS, from the
# contract, by default).
CONTEXT_MARGIN_TOKENS = 300

# Room kept in every request for the list of problems that the second try appends. The list is
# shortened to stay inside it (MAX_LISTED_PROBLEMS of at most MAX_PROBLEM_CHARS each).
RETRY_RESERVE_TOKENS = 300
MAX_LISTED_PROBLEMS = 5
MAX_PROBLEM_CHARS = 200

LANGUAGE_INSTRUCTIONS: dict[str, str] = {
    "en": "Write every text field in English.",
    "cnr": (
        "Write every text field in Montenegrin, Latin script only, ijekavian "
        "(e.g. 'vrijeme', 'mlijeko', 'lijepo', 'rijeka'), never Cyrillic."
    ),
}

CYRILLIC = re.compile("[\u0400-\u04ff]")
CODE_FENCE = re.compile(r"^\s*```[^\n]*$", re.MULTILINE)


# --------------------------------------------------------------------------- data


@dataclass(frozen=True, slots=True)
class ChapterNotes:
    position: int
    title: str
    kind: ChapterKind
    word_count: int  # words of the chapter text, used to share the summary's length
    notes: str


@dataclass(frozen=True, slots=True)
class BookForSummary:
    """Only chapters that have notes (needs_notes(kind): chapter and front_matter), in order."""

    title: str
    author: str | None
    chapters: tuple[ChapterNotes, ...]

    def __post_init__(self) -> None:
        if not self.chapters:
            raise ValueError("a book summary needs at least one chapter with notes")
        positions = [chapter.position for chapter in self.chapters]
        if len(set(positions)) != len(positions):
            raise ValueError(f"chapter positions must be unique, got {positions}")
        for chapter in self.chapters:
            if not needs_notes(chapter.kind) or not chapter.notes.strip():
                raise ValueError(f"chapter {chapter.position} has no notes")


@dataclass(frozen=True, slots=True)
class ChapterSummaryDraft:
    position: int  # chapter position
    content: str


@dataclass(frozen=True, slots=True)
class KeyIdeaDraft:
    position: int  # position of the chapter the idea comes from
    text: str


@dataclass(frozen=True, slots=True)
class BookSummaryDraft:
    overview: str
    chapter_summaries: tuple[ChapterSummaryDraft, ...]  # in the order of the chapters
    key_ideas: tuple[KeyIdeaDraft, ...]  # in the order the model gave them
    word_count: int  # overview + chapter summaries + key ideas
    warnings: tuple[str, ...]  # accepted problems: the total length, discarded key ideas


class SummaryError(Exception):
    """The model gave an invalid answer twice for the same request."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("Invalid book summary:\n  - " + "\n  - ".join(problems))


@dataclass(frozen=True, slots=True)
class WordPlan:
    overview: int
    key_ideas: int
    chapters: dict[int, int]  # chapter position -> words of its summary

    @property
    def total(self) -> int:
        return self.overview + self.key_ideas + sum(self.chapters.values())


# --------------------------------------------------------------------------- the function


async def write_book_summary(
    book: BookForSummary,
    *,
    length: SummaryLength,
    language: SummaryLanguage,
    llm: LLMClient,
    model: str,
    budget_tokens: int,
    context_tokens: int = DEFAULT_CONTEXT_TOKENS,
) -> BookSummaryDraft:
    """budget_tokens is the input budget of one request (NOTES_BUDGET_TOKENS); context_tokens is
    the model's context. Raises SummaryError after two invalid answers to one request and passes
    LLMError on unchanged."""
    if length not in TARGET_WORDS:
        raise ValueError(f"unknown summary length {length!r}")
    if language not in LANGUAGE_INSTRUCTIONS:
        raise ValueError(f"unknown summary language {language!r}")

    plan = allocate_words(book, length)
    request = _Request(book=book, length=length, language=language, plan=plan)
    warnings: list[str] = []
    chapters: dict[int, str] = {}

    whole = request.render_whole()
    limits = _Limits(budget_tokens=budget_tokens, context_tokens=context_tokens)
    if plan.total <= MAX_OUTPUT_WORDS_PER_CALL and limits.fits(_tokens(*whole), plan.total):
        answer = await _ask(
            llm,
            model,
            whole,
            max_tokens=max_tokens_for(plan.total),
            check=lambda text: _check_whole(text, request),
            what="summary",
        )
        overview, chapters, ideas = answer.overview, answer.chapters, answer.key_ideas
        warnings += answer.warnings
    else:
        groups = split_into_groups(book.chapters, limits=limits, request=request)
        count = len(groups)
        group_answers = await _gather_or_cancel(
            _ask(
                llm,
                model,
                request.render_group(group, number, count),
                max_tokens=max_tokens_for(sum(plan.chapters[c.position] for c in group)),
                check=lambda text, group=group: _check_group(text, request, group),
                what=f"group {number} of {count}",
            )
            for number, group in enumerate(groups, start=1)
        )
        for group_answer in group_answers:
            chapters.update(group_answer.chapters)
            warnings += group_answer.warnings
        final_prompt, shortened = final_prompt_within(request, chapters, limits)
        if shortened:
            warnings.append(shortened)
        final = await _ask(
            llm,
            model,
            final_prompt,
            max_tokens=max_tokens_for(plan.overview + plan.key_ideas),
            check=lambda text: _check_final(text, request),
            what="overview and key ideas",
        )
        overview, ideas = final.overview, final.key_ideas
        warnings += final.warnings

    summaries = tuple(
        ChapterSummaryDraft(chapter.position, chapters[chapter.position])
        for chapter in book.chapters
    )
    word_count = (
        count_words(overview)
        + sum(count_words(summary.content) for summary in summaries)
        + sum(count_words(idea.text) for idea in ideas)
    )
    target = TARGET_WORDS[length]
    if not _within_tolerance(word_count, target):
        warnings.append(_length_problem("the summary", word_count, target))
    return BookSummaryDraft(
        overview=overview,
        chapter_summaries=summaries,
        key_ideas=tuple(ideas),
        word_count=word_count,
        warnings=tuple(warnings),
    )


# --------------------------------------------------------------------------- length


def allocate_words(book: BookForSummary, length: str) -> WordPlan:
    """10 % overview, 10 % key ideas, the rest to the chapters in proportion to their word
    counts, at least MIN_CHAPTER_WORDS each. The total is the target unless the minimums alone
    need more (a book with very many chapters)."""
    target = TARGET_WORDS[length]
    overview = round(target * OVERVIEW_SHARE)
    key_ideas = round(target * KEY_IDEAS_SHARE)
    weights = {chapter.position: max(chapter.word_count, 1) for chapter in book.chapters}
    chapters = _share(target - overview - key_ideas, weights, minimum=MIN_CHAPTER_WORDS)
    return WordPlan(overview=overview, key_ideas=key_ideas, chapters=chapters)


def _share(total: int, weights: dict[int, int], *, minimum: int) -> dict[int, int]:
    """Whole numbers in proportion to weights that add up to total, none below minimum.
    A chapter whose share is below the minimum gets the minimum and the rest is shared again
    among the others; rounding gives the leftover words to the largest remainders."""
    fixed: dict[int, int] = {}
    free = dict(weights)
    shares: dict[int, float] = {}
    while free:
        remaining = total - minimum * len(fixed)
        weight_sum = sum(free.values())
        shares = {key: remaining * weight / weight_sum for key, weight in free.items()}
        low = [key for key, share in shares.items() if share < minimum]
        if not low:
            break
        for key in low:
            fixed[key] = minimum
            del free[key]
        shares = {}

    result = {key: math.floor(share) for key, share in shares.items()}
    leftover = total - minimum * len(fixed) - sum(result.values())
    by_remainder = sorted(shares, key=lambda key: shares[key] - result[key], reverse=True)
    for key in by_remainder[:leftover]:
        result[key] += 1
    result.update(fixed)
    return {key: result[key] for key in weights}  # in the order of the chapters


def _within_tolerance(words: int, target: int) -> bool:
    return abs(words - target) <= target * LENGTH_TOLERANCE


def _length_problem(what: str, words: int, target: int) -> str:
    low = math.ceil(target * (1 - LENGTH_TOLERANCE))
    high = math.floor(target * (1 + LENGTH_TOLERANCE))
    return f"{what} has {words} words; the target is {target} ({low}-{high})"


def max_tokens_for(words: int) -> int:
    return words * TOKENS_PER_WORD + MAX_TOKENS_MARGIN


@dataclass(frozen=True, slots=True)
class _Limits:
    budget_tokens: int
    context_tokens: int

    def input_budget(self, output_words: int) -> int:
        """Input tokens allowed for a request whose answer is output_words long."""
        room = self.context_tokens - max_tokens_for(output_words) - CONTEXT_MARGIN_TOKENS
        return min(self.budget_tokens, room)

    def fits(self, input_tokens: int, output_words: int) -> bool:
        return input_tokens + RETRY_RESERVE_TOKENS <= self.input_budget(output_words)


# --------------------------------------------------------------------------- prompts


@dataclass(frozen=True)
class _Request:
    """Everything the three prompts are rendered from."""

    book: BookForSummary
    length: str
    language: str
    plan: WordPlan

    @property
    def positions(self) -> frozenset[int]:
        return frozenset(chapter.position for chapter in self.book.chapters)

    def _common(self) -> dict[str, str]:
        return {
            "title": self.book.title,
            "author": self.book.author or "unknown",
            "language_instruction": LANGUAGE_INSTRUCTIONS[self.language],
        }

    def contents_line(self, chapter: ChapterNotes) -> str:
        return f"{chapter.position}. {chapter.title}: {self.plan.chapters[chapter.position]} words"

    def render_whole(self) -> tuple[str, str]:
        low, high = KEY_IDEAS_COUNT[self.length]
        return load_prompt("book_summary").render(
            **self._common(),
            target_words=str(self.plan.total),
            overview_words=str(self.plan.overview),
            key_ideas_words=str(self.plan.key_ideas),
            key_ideas_count=f"{low}-{high}",
            contents="\n".join(self.contents_line(c) for c in self.book.chapters),
            notes=_blocks(self.book.chapters),
        )

    def render_group(
        self, group: tuple[ChapterNotes, ...], number: int, count: int
    ) -> tuple[str, str]:
        return load_prompt("summary_group").render(
            **self._common(),
            part=f"{number} of {count}",
            target_words=str(sum(self.plan.chapters[c.position] for c in group)),
            contents="\n".join(self.contents_line(c) for c in group),
            notes=_blocks(group),
        )

    def render_final(self, summaries: dict[int, str]) -> tuple[str, str]:
        low, high = KEY_IDEAS_COUNT[self.length]
        return load_prompt("summary_final").render(
            **self._common(),
            overview_words=str(self.plan.overview),
            key_ideas_words=str(self.plan.key_ideas),
            key_ideas_count=f"{low}-{high}",
            contents="\n".join(f"{c.position}. {c.title}" for c in self.book.chapters),
            summaries="\n\n".join(
                _block("summary", c.position, summaries[c.position]) for c in self.book.chapters
            ),
        )

    def group_overhead_tokens(self) -> int:
        """The group prompt without any chapter, with the longest part label."""
        system, user = load_prompt("summary_group").render(
            **self._common(),
            part="9999 of 9999",
            target_words="999999",
            contents="",
            notes="",
        )
        return _tokens(system, user)


def final_prompt_within(
    request: _Request, summaries: dict[int, str], limits: _Limits
) -> tuple[tuple[str, str], str | None]:
    """The final prompt, and a warning if it had to be shortened to fit the limits.

    The chapter summaries are about 80 % of the target, so for a 15-minute summary of a book with
    many chapters they can be too long for one request of a small context. Then every chapter
    summary is cut to the same share of its words (90 %, 80 % ... 10 %, at least
    MIN_CHAPTER_WORDS) in this prompt only; the stored chapter summaries stay whole. If even 10 %
    does not fit, that prompt is sent anyway."""
    output = request.plan.overview + request.plan.key_ideas
    prompt = request.render_final(summaries)
    if limits.fits(_tokens(*prompt), output):
        return prompt, None
    for tenths in range(9, 0, -1):
        cut = {
            position: _first_words(text, max(MIN_CHAPTER_WORDS, count_words(text) * tenths // 10))
            for position, text in summaries.items()
        }
        prompt = request.render_final(cut)
        if limits.fits(_tokens(*prompt), output):
            break
    return prompt, (
        f"the overview and key ideas were written from the first {tenths * 10} % of every "
        "chapter summary, to fit the model's context"
    )


def _first_words(text: str, count: int) -> str:
    words = text.split()
    return text if len(words) <= count else " ".join(words[:count]) + " ..."


def _block(tag: str, position: int, text: str) -> str:
    # A closing tag inside the text would end the block early; it is broken up instead.
    safe = text.replace(f"</{tag}>", f"</ {tag}>")
    return f'<{tag} chapter_position="{position}">\n{safe}\n</{tag}>'


def _blocks(chapters: tuple[ChapterNotes, ...]) -> str:
    return "\n\n".join(_block("notes", c.position, c.notes) for c in chapters)


def _tokens(system: str, user: str) -> int:
    return estimate_tokens(system + user)


def split_into_groups(
    chapters: tuple[ChapterNotes, ...], *, limits: _Limits, request: _Request
) -> list[tuple[ChapterNotes, ...]]:
    """Consecutive chapters. A group is closed when one more chapter would take its input over
    limits.input_budget() for its output (with the retry reserve) or its target words over
    MAX_OUTPUT_WORDS_PER_CALL. A chapter costs its table of contents line and its notes block,
    plus two tokens for the line breaks that join them, which is never less than what they add
    to the rendered prompt. A chapter too big on its own (input or output) still gets a group of
    its own and keeps its target words."""
    overhead = request.group_overhead_tokens()
    groups: list[tuple[ChapterNotes, ...]] = []
    current: list[ChapterNotes] = []
    used, words = overhead, 0
    for chapter in chapters:
        cost = (
            estimate_tokens(request.contents_line(chapter))
            + estimate_tokens(_block("notes", chapter.position, chapter.notes))
            + 2
        )
        target = request.plan.chapters[chapter.position]
        too_long = words + target > MAX_OUTPUT_WORDS_PER_CALL
        if current and (too_long or not limits.fits(used + cost, words + target)):
            groups.append(tuple(current))
            current, used, words = [], overhead, 0
        current.append(chapter)
        used += cost
        words += target
    if current:
        groups.append(tuple(current))
    return groups


# --------------------------------------------------------------------------- answers


class _ChapterOut(BaseModel):
    chapter_position: int
    content: str


class _IdeaOut(BaseModel):
    text: str
    chapter_position: int


class _WholeOut(BaseModel):
    overview: str
    chapters: list[_ChapterOut]
    key_ideas: list[_IdeaOut]


class _GroupOut(BaseModel):
    chapters: list[_ChapterOut]


class _FinalOut(BaseModel):
    overview: str
    key_ideas: list[_IdeaOut]


@dataclass
class _Checked:
    """One answer after the checks. hard and soft decide about the second try; warnings are
    kept with an accepted answer (discarded key ideas)."""

    hard: list[str] = field(default_factory=list)
    soft: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    overview: str = ""
    chapters: dict[int, str] = field(default_factory=dict)
    key_ideas: list[KeyIdeaDraft] = field(default_factory=list)


def extract_json(text: str) -> object:
    """The first complete JSON object in an answer, without code fences and text around it.
    Raises ValueError if there is none."""
    text = CODE_FENCE.sub("", text)
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start != -1:
        try:
            value, _ = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            start = text.find("{", start + 1)
            continue
        if isinstance(value, dict):
            return value
        start = text.find("{", start + 1)
    raise ValueError("the answer contains no complete JSON object")


def _parse[T: BaseModel](text: str, model: type[T], checked: _Checked) -> T | None:
    try:
        data = extract_json(text)
    except ValueError as error:
        checked.hard.append(f"no valid JSON: {error}")
        return None
    try:
        return model.model_validate(data)
    except ValidationError as error:
        fields = "; ".join(
            f"{'.'.join(str(part) for part in e['loc']) or 'answer'}: {e['msg']}"
            for e in error.errors()[:MAX_LISTED_PROBLEMS]
        )
        checked.hard.append(f"the JSON does not have the required structure: {fields}")
        return None


def _check_text(checked: _Checked, label: str, text: str) -> None:
    if not text.strip():
        checked.hard.append(f"{label} is empty")
    elif CYRILLIC.search(text):
        checked.hard.append(f"{label} contains Cyrillic letters; use the Latin script only")


def _check_chapters(
    checked: _Checked, chapters: list[_ChapterOut], expected: tuple[ChapterNotes, ...]
) -> None:
    wanted = {chapter.position for chapter in expected}
    for item in chapters:
        position = item.chapter_position
        if position not in wanted:
            checked.hard.append(f"chapter_position {position} is not one of the chapters asked for")
        elif position in checked.chapters:
            checked.hard.append(f"chapter {position} has more than one summary")
        else:
            _check_text(checked, f"the summary of chapter {position}", item.content)
            checked.chapters[position] = item.content.strip()
    missing = sorted(wanted - checked.chapters.keys())
    if missing:
        checked.hard.append(f"no summary for chapters {missing}")


def _check_ideas(checked: _Checked, ideas: list[_IdeaOut], request: _Request) -> None:
    for item in ideas:
        if item.chapter_position not in request.positions:
            checked.warnings.append(
                f"key idea discarded, chapter {item.chapter_position} does not exist: "
                f"{item.text[:60]!r}"
            )
            continue
        _check_text(checked, f"key idea {len(checked.key_ideas) + 1}", item.text)
        checked.key_ideas.append(KeyIdeaDraft(item.chapter_position, item.text.strip()))
    low, high = KEY_IDEAS_COUNT[request.length]
    if not low <= len(checked.key_ideas) <= high:
        checked.hard.append(
            f"{len(checked.key_ideas)} key ideas with an existing chapter; {low}-{high} are needed"
        )


def _check_length(checked: _Checked, what: str, target: int) -> None:
    words = (
        count_words(checked.overview)
        + sum(count_words(content) for content in checked.chapters.values())
        + sum(count_words(idea.text) for idea in checked.key_ideas)
    )
    if not _within_tolerance(words, target):
        checked.soft.append(_length_problem(what, words, target))


def _check_whole(text: str, request: _Request) -> _Checked:
    checked = _Checked()
    answer = _parse(text, _WholeOut, checked)
    if answer is None:
        return checked
    _check_text(checked, "the overview", answer.overview)
    checked.overview = answer.overview.strip()
    _check_chapters(checked, answer.chapters, request.book.chapters)
    _check_ideas(checked, answer.key_ideas, request)
    if not checked.hard:
        _check_length(checked, "the summary", request.plan.total)
    return checked


def _check_group(text: str, request: _Request, group: tuple[ChapterNotes, ...]) -> _Checked:
    checked = _Checked()
    answer = _parse(text, _GroupOut, checked)
    if answer is None:
        return checked
    _check_chapters(checked, answer.chapters, group)
    if not checked.hard:
        target = sum(request.plan.chapters[chapter.position] for chapter in group)
        _check_length(checked, "the chapter summaries", target)
    return checked


def _check_final(text: str, request: _Request) -> _Checked:
    checked = _Checked()
    answer = _parse(text, _FinalOut, checked)
    if answer is None:
        return checked
    _check_text(checked, "the overview", answer.overview)
    checked.overview = answer.overview.strip()
    _check_ideas(checked, answer.key_ideas, request)
    if not checked.hard:
        target = request.plan.overview + request.plan.key_ideas
        _check_length(checked, "the overview and key ideas", target)
    return checked


# --------------------------------------------------------------------------- requests


def _retry_message(problems: list[str]) -> str:
    """At most RETRY_RESERVE_TOKENS long, whatever the problems are."""
    listed = [_shorten(problem) for problem in problems[:MAX_LISTED_PROBLEMS]]
    more = len(problems) - len(listed)
    lines = "\n".join(f"- {problem}" for problem in listed)
    if more:
        lines += f"\n- and {more} more"
    return (
        "Your previous answer had these problems:\n"
        f"{lines}\n"
        "Answer again with the corrected JSON object only."
    )


def _shorten(problem: str) -> str:
    if len(problem) <= MAX_PROBLEM_CHARS:
        return problem
    return problem[: MAX_PROBLEM_CHARS - 3] + "..."


async def _ask(
    llm: LLMClient,
    model: str,
    prompt: tuple[str, str],
    *,
    max_tokens: int,
    check: Callable[[str], _Checked],
    what: str,
) -> _Checked:
    """One request, and one more with the list of problems if the answer has any."""
    system, user = prompt
    first = await _complete(llm, model, system, user, max_tokens, check)
    if not first.hard and not first.soft:
        return first
    retry_user = f"{user}\n\n{_retry_message(first.hard + first.soft)}"
    second = await _complete(llm, model, system, retry_user, max_tokens, check)
    if not second.hard:
        return second  # a soft problem left is reported by the total length check
    if not first.hard:
        return first
    raise SummaryError([f"{what}: {problem}" for problem in second.hard])


async def _complete(
    llm: LLMClient,
    model: str,
    system: str,
    user: str,
    max_tokens: int,
    check: Callable[[str], _Checked],
) -> _Checked:
    result = await llm.complete(  # LLMError is passed on unchanged
        step=UsageStep.REDUCE, model=model, system=system, user=user, max_tokens=max_tokens
    )
    checked = check(result.text)
    if result.stop_reason == "length":
        checked.hard.insert(0, "the answer was cut off at max_tokens; keep to the word counts")
    return checked
