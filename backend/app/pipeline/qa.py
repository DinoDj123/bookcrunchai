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
     passage, with a warning. A quote found in no passage as it is (the model added or changed a
     word at one of its ends) is shortened to its longest unbroken run of whole words that is in a
     passage (the longest of all passages; the cited one on a tie), if that run has at least
     MIN_PART_WORDS words, at most MAX_MISSING_WORDS words of the quote are left out, none of
     them is in the passage next to the run and the passage has no negation (NEGATIONS) next to
     the run on a side where words are left out; if the longest run fails, the quote is rejected.
     The stored quote is again the passage's own text, so the rule of validate_answer() still
     holds (warning "quote shortened to its verbatim part", or "quote matched apart from
     punctuation" when no word is left out). A statement without a verified quote is removed
     (warning); if none is left, the book does not answer the question.
  5. Citations are numbered 1..n in the order of first use (the same chunk and quote share a
     number); the markers [n] go at the end of their statement, before its final punctuation.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import Match, SequenceMatcher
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

# A quote that is not in the passages as it is (a word added or changed at either end) is replaced
# by its longest unbroken run of whole words that is, if that run has at least MIN_PART_WORDS words
# and at most MAX_MISSING_WORDS words of the quote are left out (find_verbatim_part()). The words
# left out on a side must not be in the passage among the len(left out) + _NEAR_WORDS words next
# to the run on that side, or the model left out or changed a word inside the quote, which can
# turn its meaning around.
MIN_PART_WORDS = 6
MAX_MISSING_WORDS = 2
_NEAR_WORDS = 3
# Nor may the passage have a negation among the len(left out) + 1 words next to the run on a side
# where words of the quote are left out: the model replaced "not", "never" or "can't" with a word
# of its own ("It's true" for "It is not true"), and the run would say the opposite. Compared
# with the words' keys (_comparable(): case folded, typographic apostrophe as "'"); besides these,
# every word that ends in "n't" is a negation (_is_negation()).
NEGATIONS = frozenset(
    {"not", "no", "never", "nor", "cannot", "ne", "ni", "nije", "nisu", "nikad", "nikada"}
)

_SPACE_BEFORE_PUNCTUATION = re.compile(r"\s+([.,;:!?])")
# Between the words of a quote or a passage when a verbatim part is looked for (_words()).
_WORD_SEPARATORS = re.compile(r"\s+|\.{3}|…|--|[—–]")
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


@dataclass(frozen=True, slots=True)
class _Word:
    key: str  # the word as it is compared: _comparable(), without the punctuation around it
    start: int  # the word in its text, without the punctuation around it
    end: int


def _words(text: str) -> list[_Word]:
    """The words of text (whitespace collapsed), for find_verbatim_part(). Words are separated by
    whitespace, ellipses and dashes, not by a hyphen or an apostrophe inside a word: "can't",
    "prince's" and "well-known" are one word each, so a part never ends inside them."""
    words: list[_Word] = []
    start = 0
    for separator in [*_WORD_SEPARATORS.finditer(text), None]:
        end = separator.start() if separator else len(text)
        while start < end and not text[start].isalnum():
            start += 1
        while end > start and not (text[end - 1].isalnum() or unicodedata.combining(text[end - 1])):
            end -= 1
        if start < end:
            words.append(_Word(_comparable(text[start:end])[0], start, end))
        if separator:
            start = separator.end()
    return words


def _is_negation(key: str) -> bool:
    """A word key (_Word.key) that negates: one of NEGATIONS or a word ending in "n't"."""
    return key in NEGATIONS or key.endswith("n't")


@dataclass(frozen=True, slots=True)
class _Run:
    text: str  # the part of the passage (whitespace collapsed) that the run is
    count: int  # its number of words
    accepted: bool  # it passes the rules of find_verbatim_part()


def _longest_run(quote_keys: list[str], text: str) -> _Run | None:
    """The longest unbroken run of the words of a quote (quote_keys) that is in text, and whether
    it passes the rules of find_verbatim_part(); None if no word of the quote is in text."""
    text = collapse_spaces(text)
    words = _words(text)
    keys = [word.key for word in words]
    # Longest common run of whole words, in time proportional to the two lengths (no list of
    # every run of the quote).
    match = SequenceMatcher(None, quote_keys, keys, autojunk=False).find_longest_match(
        0, len(quote_keys), 0, len(keys)
    )
    if match.size == 0:
        return None
    first, last = words[match.b], words[match.b + match.size - 1]
    return _Run(text[first.start : last.end], match.size, _run_accepted(quote_keys, keys, match))


def _run_accepted(quote_keys: list[str], keys: list[str], match: Match) -> bool:
    """The rules of find_verbatim_part() for the run match of quote_keys in the passage keys."""
    if match.size < MIN_PART_WORDS or len(quote_keys) - match.size > MAX_MISSING_WORDS:
        return False
    before = quote_keys[: match.a]
    after = quote_keys[match.a + match.size :]
    end = match.b + match.size
    # The words of the quote that are not kept must not be in the passage next to the part:
    # there the model left a word of the passage out or changed one inside the quote
    # ("It is [not] true that ..."), and the part would not say what the passage says.
    near_before = keys[max(0, match.b - len(before) - _NEAR_WORDS) : match.b]
    near_after = keys[end : end + len(after) + _NEAR_WORDS]
    if set(before).intersection(near_before) or set(after).intersection(near_after):
        return False
    # Nor may a negation of the passage be next to the part on a side where words are left out:
    # the model replaced it ("It's true" for "It is not true", "can" for "can't").
    negation_before = keys[max(0, match.b - len(before) - 1) : match.b] if before else []
    negation_after = keys[end : end + len(after) + 1] if after else []
    return not any(_is_negation(key) for key in [*negation_before, *negation_after])


def find_verbatim_part(quote: str, text: str) -> str | None:
    """For a quote the model did not copy exactly (find_quote() comes first): its longest unbroken
    run of whole words that is in text, compared as in find_quote() and without the punctuation
    around words, as the part of text it is. None unless the run has at least MIN_PART_WORDS words,
    at most MAX_MISSING_WORDS words of the quote are left out, none of those is in the passage
    next to the run, and the passage has no negation (NEGATIONS) next to the run on a side where
    words are left out."""
    run = _longest_run([word.key for word in _words(collapse_spaces(quote))], text)
    return run.text if run is not None and run.accepted else None


@dataclass(frozen=True, slots=True)
class _Verified:
    chunk_id: UUID
    quote: str


def _verify(
    statement_number: int, citation: _CitationOut, in_prompt: list[_InPrompt], warnings: list[str]
) -> _Verified | None:
    """The citation's quote in its passage, or else in another passage of the prompt; if it is in
    none of them as it is, its longest verbatim part (find_verbatim_part()) in any of them, in the
    cited passage on a tie. If that longest run fails the rules, the quote is rejected: a shorter
    run of another passage is not tried (the longest one shows how the model read the passage)."""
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

    quote_keys = [word.key for word in _words(collapse_spaces(citation.quote))]
    best: tuple[_InPrompt, _Run] | None = None
    for item in [cited, *others] if cited is not None else others:  # the cited one wins a tie
        run = _longest_run(quote_keys, item.text)
        if run is not None and (best is None or run.count > best[1].count):
            best = (item, run)
    if best is not None and best[1].accepted:
        item, run = best
        where = f"in passage {item.number} (given for passage {citation.passage})"
        if run.count == len(quote_keys):  # every word kept: only punctuation differs
            warnings.append(
                f"statement {statement_number}: quote matched apart from punctuation, "
                f"{where}: {preview!r}"
            )
        else:
            warnings.append(
                f"statement {statement_number}: quote shortened to its verbatim part, "
                f"{run.count} of {len(quote_keys)} words, {where}: {preview!r}"
            )
        return _Verified(item.passage.chunk_id, run.text)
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
