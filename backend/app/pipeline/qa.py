"""answer_question(): an answer from the retrieved passages, with verified citations (FR-011).

No database and no I/O apart from the model, which is called only through `llm`. The rules are in
docs/contracts/pipeline.md, section 12.

Steps:
  1. No passages, or (when MAX_RELEVANT_DISTANCE is set) the nearest one is too far: the book does
     not answer the question. The model is not called.
  2. Size of the request: the input budget is context_tokens - MAX_ANSWER_TOKENS -
     CONTEXT_MARGIN_TOKENS, counted with estimate_tokens() over the whole prompt (system + user).
     RETRY_RESERVE_TOKENS of it are kept free for the problems that a second try appends, so the
     second request fits as well. Passages are dropped from the last (least similar) until the
     prompt fits; if passage 1 alone does not fit, its text is shortened. Only passages that are
     in the prompt can be cited.
  3. One request (prompt qa_answer, step qa). The answer is JSON: statements, each with citations
     of a passage number and a short verbatim quote. Invalid JSON, a wrong structure or Cyrillic
     in a statement of a Montenegrin answer: asked once more with the problems; a second invalid
     answer raises LLMError(LLM_REQUEST_FAILED, retryable=True). LLMError from the client is
     passed on unchanged.
  4. Every quote is checked against its passage (find_quote()): the comparison ignores case,
     runs of whitespace and the typographic form of quotes, dashes and ellipses, but the stored
     quote is the passage's own text (with whitespace collapsed), so it passes rule 5 of
     validate_answer(). A quote found in another passage of the prompt is accepted for that
     passage, with a warning. A quote found in no passage as it is (the model changed a word, left
     words out or joined two sentences) is shortened to its longest unbroken run of whole words
     that is in a passage (the cited one first), if that run has at least MIN_PART_WORDS words and
     half of the quote's words; the stored quote is again the passage's own text, so the rule of
     validate_answer() still holds (warning "quote shortened to its verbatim part"). A statement
     without a verified quote is removed (warning); if none is left, the book does not answer the
     question.
  5. Citations are numbered 1..n in the order of first use (the same chunk and quote share a
     number); the markers [n] go at the end of their statement, before its final punctuation.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel, ValidationError

from app.db.models import UsageStep
from app.llm.base import LLMError, LLMErrorCode

from .contract import (
    CITATION_MARKER,
    DEFAULT_CONTEXT_TOKENS,
    AnswerDraft,
    CitationDraft,
    Passage,
    estimate_tokens,
)
from .prompts import load_prompt
from .summary import CYRILLIC, extract_json

if TYPE_CHECKING:
    from app.llm.base import LLMClient

MAX_ANSWER_TOKENS = 900  # max_tokens of the answer
CONTEXT_MARGIN_TOKENS = 300  # for the error of estimate_tokens()

# Room kept in the input budget for the problems the second try appends (_retry_message() is never
# longer: at most MAX_LISTED_PROBLEMS of at most MAX_PROBLEM_CHARS each, about 200 tokens).
RETRY_RESERVE_TOKENS = 250
MAX_LISTED_PROBLEMS = 3
MAX_PROBLEM_CHARS = 200

# Passages farther than this from the question (cosine distance of the nearest one) are treated as
# not answering it, without calling the model. None: off.
# Calibrated on 07.12.2026 (bge-m3 and gemma3:12b in Ollama, the 30 questions of
# tests/fixtures/qa/questions.json on three books; docs/reports/week3-qa.md): the nearest passage
# was at 0.281-0.540 for the 21 questions the books answer and at 0.433-0.639 for the 9 they do
# not. The ranges overlap (Montenegrin questions are about 0.1 farther than English ones), so no
# value refuses only questions the book does not answer; the model refused all 9 itself. Left off.
MAX_RELEVANT_DISTANCE: float | None = None

NOT_ANSWERED: dict[str, str] = {
    "en": "The book does not appear to answer this question.",
    "cnr": "Čini se da knjiga ne odgovara na ovo pitanje.",
}

LANGUAGE_INSTRUCTIONS: dict[str, str] = {
    "en": "Write the statements in English.",
    "cnr": (
        "Write the statements in Montenegrin, Latin script only, ijekavian "
        "(e.g. 'vrijeme', 'lijepo', 'rijeka'), never Cyrillic."
    ),
}

# Typographic characters compared as their plain form when quotes are checked.
_PLAIN_FORMS: dict[str, str] = {
    "‘": "'",  # ‘
    "’": "'",  # ’
    "‚": "'",  # ‚
    "‛": "'",  # ‛
    "“": '"',  # “
    "”": '"',  # ”
    "„": '"',  # „
    "‟": '"',  # ‟
    "‐": "-",  # hyphen
    "‑": "-",  # non-breaking hyphen
    "‒": "-",  # figure dash
    "–": "-",  # –
    "—": "-",  # —
    "―": "-",  # horizontal bar
    "…": "...",  # …
}
# Stripped from the ends of a quote that is not found as it is: models like to wrap a quote in
# quotation marks or end it with an ellipsis.
_QUOTE_WRAPPING = " \"'.,;:"

# A quote that is not in the passages as it is (one word changed, words left out, two sentences
# joined) is replaced by its longest unbroken run of whole words that is, if that run has at least
# MIN_PART_WORDS words and at least MIN_PART_SHARE of the quote's words (find_verbatim_part()).
MIN_PART_WORDS = 6
MIN_PART_SHARE = 0.5

_SPACE_BEFORE_PUNCTUATION = re.compile(r"\s+([.,;:!?])")
_ELLIPSIS = re.compile(r"\.{3}|…")
_FINAL_PUNCTUATION = ".!?…"


# --------------------------------------------------------------------------- the function


async def answer_question(
    question: str,
    passages: tuple[Passage, ...],
    *,
    language: str,
    llm: LLMClient,
    model: str,
    context_tokens: int = DEFAULT_CONTEXT_TOKENS,
) -> AnswerDraft:
    """Answers question only from passages, in language (en | cnr). Raises LLMError after two
    invalid answers and passes LLMError from llm on unchanged."""
    if language not in NOT_ANSWERED:
        raise ValueError(f"unknown answer language {language!r}")

    if not passages:
        return _not_answered(language, [])
    nearest = min(passage.distance for passage in passages)
    if MAX_RELEVANT_DISTANCE is not None and nearest > MAX_RELEVANT_DISTANCE:
        return _not_answered(
            language,
            [f"the nearest passage is at distance {nearest:.3f}, over {MAX_RELEVANT_DISTANCE}"],
        )

    budget = context_tokens - MAX_ANSWER_TOKENS - CONTEXT_MARGIN_TOKENS
    prompt, in_prompt, warnings = fit_passages(question, passages, language, budget)
    answer = await _ask(llm, model, prompt, language)

    if not answer.answerable or not answer.statements:
        return _not_answered(language, [*warnings, "the model found no answer in the passages"])
    return _assemble(answer.statements, in_prompt, language, warnings)


def _not_answered(language: str, warnings: list[str]) -> AnswerDraft:
    return AnswerDraft(
        answer=NOT_ANSWERED[language], answerable=False, citations=(), warnings=tuple(warnings)
    )


# --------------------------------------------------------------------------- the prompt


@dataclass(frozen=True, slots=True)
class _InPrompt:
    """A passage as the prompt shows it: number (1..m) and text (whitespace collapsed, maybe
    shortened). Quotes are checked against this text, so only what the model saw can be cited."""

    number: int
    passage: Passage
    text: str


def collapse_spaces(text: str) -> str:
    """Every run of whitespace as one space, as validate_answer() compares quotes."""
    return " ".join(text.split())


def render_prompt(question: str, items: list[_InPrompt], language: str) -> tuple[str, str]:
    blocks = "\n\n".join(
        f"[{item.number}] (Chapter: {_safe(collapse_spaces(item.passage.chapter_title))}) "
        f"{_safe(item.text)}"
        for item in items
    )
    return load_prompt("qa_answer").render(
        language_instruction=LANGUAGE_INSTRUCTIONS[language],
        passages=blocks,
        question=_safe(collapse_spaces(question)),
    )


def _safe(text: str) -> str:
    # A closing tag inside a passage or the question would end its block early; it is broken up.
    return text.replace("</passages>", "</ passages>").replace("</question>", "</ question>")


def _tokens(prompt: tuple[str, str]) -> int:
    return estimate_tokens(prompt[0] + prompt[1])


def fit_passages(
    question: str, passages: tuple[Passage, ...], language: str, budget: int
) -> tuple[tuple[str, str], list[_InPrompt], list[str]]:
    """The prompt with as many passages as fit budget (with the retry reserve), the passages in
    it and the warnings. The least similar passages (the last by number) are dropped first; the
    kept ones are numbered 1..m. If passage 1 alone does not fit, its text is shortened."""
    ordered = sorted(passages, key=lambda passage: passage.number)
    items = [
        _InPrompt(number, passage, collapse_spaces(passage.text))
        for number, passage in enumerate(ordered, start=1)
    ]
    limit = budget - RETRY_RESERVE_TOKENS
    warnings: list[str] = []
    for count in range(len(items), 0, -1):
        prompt = render_prompt(question, items[:count], language)
        if _tokens(prompt) <= limit:
            if count < len(items):
                warnings.append(f"dropped {len(items) - count} passages to fit the context")
            return prompt, items[:count], warnings

    if len(items) > 1:
        warnings.append(f"dropped {len(items) - 1} passages to fit the context")
    first = items[0]
    empty = render_prompt(question, [_InPrompt(1, first.passage, "")], language)
    # estimate_tokens() is ceil(characters / 4): the text may add this many characters.
    room = max(0, limit * 4 - len(empty[0] + empty[1]))
    text = _first_characters(first.text, room)
    while (
        text
        and _tokens(render_prompt(question, [_InPrompt(1, first.passage, text)], language)) > limit
    ):
        text = _first_characters(text, len(text) - 1)  # _safe() made the text longer
    shortened = _InPrompt(1, first.passage, text)
    warnings.append(
        f"passage 1 was shortened from {len(first.text.split())} to {len(text.split())} words "
        "to fit the context"
    )
    return render_prompt(question, [shortened], language), [shortened], warnings


def _first_characters(text: str, count: int) -> str:
    """At most count characters from the start of text, ending at a whole word."""
    if len(text) <= count:
        return text
    cut = text[: count + 1]
    return cut.rsplit(" ", 1)[0] if " " in cut else ""


# --------------------------------------------------------------------------- the answer


class _CitationOut(BaseModel):
    passage: int
    quote: str


class _StatementOut(BaseModel):
    text: str
    citations: list[_CitationOut] = []


class _AnswerOut(BaseModel):
    answerable: bool
    statements: list[_StatementOut] = []


def _check(text: str, language: str) -> tuple[_AnswerOut | None, list[str]]:
    """The parsed answer, or None and its problems."""
    try:
        data = extract_json(text)
    except ValueError as error:
        return None, [f"no valid JSON: {error}"]
    try:
        answer = _AnswerOut.model_validate(data)
    except ValidationError as error:
        fields = "; ".join(
            f"{'.'.join(str(part) for part in e['loc']) or 'answer'}: {e['msg']}"
            for e in error.errors()[:MAX_LISTED_PROBLEMS]
        )
        return None, [f"the JSON does not have the required structure: {fields}"]
    if language == "cnr":
        problems = [
            f"statement {number} contains Cyrillic letters; write it in the Latin script only"
            for number, statement in enumerate(answer.statements, start=1)
            if CYRILLIC.search(statement.text)
        ]
        if problems:
            return None, problems
    return answer, []


def _retry_message(problems: list[str]) -> str:
    listed = [
        problem if len(problem) <= MAX_PROBLEM_CHARS else problem[: MAX_PROBLEM_CHARS - 3] + "..."
        for problem in problems[:MAX_LISTED_PROBLEMS]
    ]
    lines = "\n".join(f"- {problem}" for problem in listed)
    if len(problems) > len(listed):
        lines += f"\n- and {len(problems) - len(listed)} more"
    return (
        f"Your previous answer had these problems:\n{lines}\n"
        "Answer again with the corrected JSON object only."
    )


async def _ask(llm: LLMClient, model: str, prompt: tuple[str, str], language: str) -> _AnswerOut:
    """One request, and one more with the problems if the answer is invalid."""
    system, user = prompt
    problems: list[str] = []
    for attempt in range(2):
        message = user if attempt == 0 else f"{user}\n\n{_retry_message(problems)}"
        result = await llm.complete(  # LLMError is passed on unchanged
            step=UsageStep.QA,
            model=model,
            system=system,
            user=message,
            max_tokens=MAX_ANSWER_TOKENS,
        )
        answer, problems = _check(result.text, language)
        if answer is not None:
            return answer
        if result.stop_reason == "length":
            problems.insert(0, "the answer was cut off at max_tokens; keep it short")
    raise LLMError(
        LLMErrorCode.LLM_REQUEST_FAILED,
        "the model gave an invalid answer to the question twice: " + "; ".join(problems),
        retryable=True,
    )


# --------------------------------------------------------------------------- quotes


def _comparable(text: str) -> tuple[str, list[int], list[int]]:
    """text in the form quotes are compared in (NFC, case folded, plain quotes, dashes and
    ellipses), with the span in text of every character of it: character i comes from
    text[starts[i]:ends[i]]. text has its whitespace collapsed already."""
    chars: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    index = 0
    while index < len(text):
        end = index + 1  # a letter and the combining marks that follow it
        while end < len(text) and unicodedata.combining(text[end]):
            end += 1
        for char in unicodedata.normalize("NFC", text[index:end]):
            for piece in _PLAIN_FORMS.get(char, char).casefold():
                chars.append(piece)
                starts.append(index)
                ends.append(end)
        index = end
    return "".join(chars), starts, ends


def find_quote(quote: str, text: str) -> str | None:
    """The part of text (whitespace collapsed) that quote is, compared without case, runs of
    whitespace and typographic forms (_comparable()); None if quote is not in text."""
    text = collapse_spaces(text)
    target, starts, ends = _comparable(text)
    wanted = _comparable(collapse_spaces(quote))[0].strip()
    for candidate in (wanted, wanted.strip(_QUOTE_WRAPPING)):
        if not candidate:
            continue
        at = target.find(candidate)
        if at != -1:
            return text[starts[at] : ends[at + len(candidate) - 1]]
    return None


def _is_word(token: str) -> bool:
    return any(char.isalnum() for char in token)


def _part_candidates(quote: str) -> tuple[list[tuple[int, str]], int]:
    """The runs of whole words of quote that are long enough to be accepted, longest first (then
    from the start), each as (words, comparable form); and the number of words of quote. A word is
    a whitespace-separated token with a letter or digit; a run starts and ends with a word. An
    ellipsis separates words: models mark a gap with it, also without spaces ("up...Am")."""
    tokens = collapse_spaces(_ELLIPSIS.sub(" ", quote)).split(" ")
    words = sum(_is_word(token) for token in tokens)
    needed = max(MIN_PART_WORDS, math.ceil(words * MIN_PART_SHARE))
    before = [0]  # before[i]: words among tokens[:i]
    for token in tokens:
        before.append(before[-1] + _is_word(token))
    runs = [
        (before[end] - before[start], start, end)
        for start in range(len(tokens))
        if _is_word(tokens[start])
        for end in range(start + 1, len(tokens) + 1)
        if _is_word(tokens[end - 1]) and before[end] - before[start] >= needed
    ]
    runs.sort(key=lambda run: (-run[0], run[1]))
    candidates = [
        (count, _comparable(" ".join(tokens[start:end]))[0].strip(_QUOTE_WRAPPING))
        for count, start, end in runs
    ]
    return [(count, form) for count, form in candidates if form], words


def _search_part(candidates: list[tuple[int, str]], text: str) -> tuple[str, int] | None:
    """The first candidate that is in text at word boundaries: the part of text (whitespace
    collapsed) and its words."""
    text = collapse_spaces(text)
    target, starts, ends = _comparable(text)
    for count, form in candidates:
        at = target.find(form)
        while at != -1:
            after = at + len(form)
            if (at == 0 or not target[at - 1].isalnum()) and (
                after == len(target) or not target[after].isalnum()
            ):
                return text[starts[at] : ends[after - 1]], count
            at = target.find(form, at + 1)
    return None


def find_verbatim_part(quote: str, text: str) -> str | None:
    """The longest unbroken run of whole words of quote that is in text, compared as in
    find_quote() and at word boundaries, as the part of text it is; None unless the run has at
    least MIN_PART_WORDS words and at least MIN_PART_SHARE of the words of quote. For a quote the
    model did not copy exactly; find_quote() comes first."""
    candidates, _ = _part_candidates(quote)
    found = _search_part(candidates, text)
    return found[0] if found else None


@dataclass(frozen=True, slots=True)
class _Verified:
    chunk_id: UUID
    quote: str


def _verify(
    statement_number: int, citation: _CitationOut, in_prompt: list[_InPrompt], warnings: list[str]
) -> _Verified | None:
    """The citation's quote in its passage, or else in another passage of the prompt; if it is in
    none of them as it is, its verbatim part (find_verbatim_part()) in the same order."""
    by_number = {item.number: item for item in in_prompt}
    preview = citation.quote[:60]
    cited = by_number.get(citation.passage)
    if cited is not None and (found := find_quote(citation.quote, cited.text)) is not None:
        return _Verified(cited.passage.chunk_id, found)
    others = [item for item in in_prompt if item is not cited]
    for item in others:
        if (found := find_quote(citation.quote, item.text)) is not None:
            warnings.append(
                f"statement {statement_number}: the quote given for passage {citation.passage} "
                f"was found in passage {item.number}: {preview!r}"
            )
            return _Verified(item.passage.chunk_id, found)

    candidates, words = _part_candidates(citation.quote)
    for item in [cited, *others] if cited is not None else others:
        if (part := _search_part(candidates, item.text)) is not None:
            warnings.append(
                f"statement {statement_number}: quote shortened to its verbatim part, {part[1]} "
                f"of {words} words, in passage {item.number} (given for passage "
                f"{citation.passage}): {preview!r}"
            )
            return _Verified(item.passage.chunk_id, part[0])
    warnings.append(
        f"statement {statement_number}: the quote given for passage {citation.passage} is not "
        f"in the passages: {preview!r}"
    )
    return None


# --------------------------------------------------------------------------- assembly


def _clean_statement(text: str) -> str:
    """Without markers the model may have written (they would not match the citations)."""
    text = collapse_spaces(CITATION_MARKER.sub("", text))
    return _SPACE_BEFORE_PUNCTUATION.sub(r"\1", text)


def _with_markers(text: str, positions: list[int]) -> str:
    """The markers at the end of the statement, before its final punctuation if it has any."""
    markers = "".join(f"[{position}]" for position in positions)
    body = text.rstrip(_FINAL_PUNCTUATION)
    if not body:
        return f"{markers}{text}"
    return f"{body} {markers}{text[len(body) :]}"


def _assemble(
    statements: list[_StatementOut], in_prompt: list[_InPrompt], language: str, warnings: list[str]
) -> AnswerDraft:
    positions: dict[_Verified, int] = {}
    parts: list[str] = []
    for number, statement in enumerate(statements, start=1):
        text = _clean_statement(statement.text)
        verified: list[_Verified] = []
        for citation in statement.citations:
            found = _verify(number, citation, in_prompt, warnings)
            if found is not None and found not in verified:
                verified.append(found)
        if not text or not verified:
            reason = "without a verified quote" if text else "with no text"
            warnings.append(f"removed statement {number} {reason}: {statement.text[:60]!r}")
            continue
        for found in verified:
            positions.setdefault(found, len(positions) + 1)
        parts.append(_with_markers(text, sorted(positions[found] for found in verified)))

    if not parts:
        return _not_answered(language, [*warnings, "no statement has a verified quote"])
    citations = tuple(
        CitationDraft(position=position, chunk_id=found.chunk_id, quote=found.quote)
        for found, position in positions.items()
    )
    return AnswerDraft(
        answer=" ".join(parts), answerable=True, citations=citations, warnings=tuple(warnings)
    )
