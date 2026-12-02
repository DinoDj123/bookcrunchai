"""Pipeline contract (chunking, chapter notes, embeddings, questions), version 1.1.

This file is shared between the two tracks:
  - Track A (LLM pipeline, Dino) produces the chunks of a chapter and the chapter notes, embeds
    texts, retrieves the passages for a question and answers it with citations.
  - Track B (worker, API, database, Daris) stores them and provides the clients (LLM, embeddings).

Do not change this file without the agreement of both developers.
Every change bumps CONTRACT_VERSION and is described in docs/contracts/pipeline.md.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Protocol
from uuid import UUID

from app.parsing import Chapter, ChapterKind, count_words

if TYPE_CHECKING:
    # Only for type hints: app.llm comes with the LLM client (pull requests #13 and #19).
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.db.models import UsageStep
    from app.llm.base import LLMClient

CONTRACT_VERSION = "1.1"

PARAGRAPH_SEPARATOR = "\n\n"  # between the paragraphs of a chunk
TARGET_CHUNK_WORDS = 350  # FR-006
MAX_CHUNK_WORDS = 500  # FR-006
MAX_NOTES_WORDS = 500  # the notes should be about 150-300 words (FR-007)

# Input budget of one notes request, counted with estimate_tokens(). The worker passes the real
# value from its settings (NOTES_BUDGET_TOKENS); this is the default for those settings.
DEFAULT_NOTES_BUDGET_TOKENS = 6000

# Kinds of chapter that get notes. Back matter (notes, index, other works) does not: it adds cost
# and little to a summary of the book.
NOTES_KINDS = frozenset({ChapterKind.CHAPTER, ChapterKind.FRONT_MATTER})


def needs_notes(kind: ChapterKind) -> bool:
    return kind in NOTES_KINDS


def estimate_tokens(text: str) -> int:
    """About four characters per token. Used for budgets and display, never for billing (the
    cost comes from the token counts the API returns)."""
    return math.ceil(len(text) / 4)


# --------------------------------------------------------------------------- data


@dataclass(frozen=True, slots=True)
class ChunkDraft:
    position: int  # 1, 2, 3 ... inside the chapter
    text: str  # the chapter's paragraphs joined with PARAGRAPH_SEPARATOR
    word_count: int  # count_words(text)
    token_count: int  # estimate_tokens(text)
    page_start: int | None  # PDF page where the chunk starts; None for EPUB


@dataclass(frozen=True, slots=True)
class ChapterForNotes:
    position: int
    title: str
    kind: ChapterKind
    chunks: tuple[str, ...]  # the stored chunk texts, in order


class PipelineContractViolation(AssertionError):
    """Output of chunk_chapter() or write_chapter_notes() that breaks this contract (a bug)."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("Output breaks the pipeline contract:\n  - " + "\n  - ".join(problems))


# --------------------------------------------------------------------------- functions


class ChunkChapterFn(Protocol):
    def __call__(self, chapter: Chapter) -> tuple[ChunkDraft, ...]: ...


class WriteChapterNotesFn(Protocol):
    """language is books.source_language; None means the language of the text. budget_tokens is
    the input budget of one LLM request (estimate_tokens); a longer chapter is split into sections
    of whole chunks."""

    async def __call__(
        self,
        chapter: ChapterForNotes,
        *,
        language: str | None,
        llm: LLMClient,
        model: str,
        budget_tokens: int,
    ) -> str: ...


# --------------------------------------------------------------------------- validation


def validate_chunks(chapter: Chapter, chunks: tuple[ChunkDraft, ...]) -> None:
    """Checks every rule of section 3 of the contract that can be checked; raises
    PipelineContractViolation with every problem found."""
    where = f"chapter {chapter.position}"
    problems: list[str] = []
    if not isinstance(chunks, tuple):
        problems.append(f"{where}: chunks must be a tuple")
    if not chunks:
        raise PipelineContractViolation([f"{where}: no chunks"])

    if [chunk.position for chunk in chunks] != list(range(1, len(chunks) + 1)):
        problems.append(f"{where}: positions must be 1..{len(chunks)}")

    for chunk in chunks:
        label = f"{where}, chunk {chunk.position}"
        words = count_words(chunk.text)
        if words == 0:
            problems.append(f"{label}: has no words")
        if words > MAX_CHUNK_WORDS:
            problems.append(f"{label}: {words} words, more than {MAX_CHUNK_WORDS}")
        if chunk.word_count != words:
            problems.append(f"{label}: word_count {chunk.word_count}, counted {words}")
        if chunk.token_count != estimate_tokens(chunk.text):
            problems.append(f"{label}: token_count is not estimate_tokens(text)")

    # Nothing lost, nothing changed: the same words in the same order.
    chunk_words = " ".join(chunk.text for chunk in chunks).split()
    chapter_words = " ".join(paragraph.text for paragraph in chapter.paragraphs).split()
    if chunk_words != chapter_words:
        problems.append(f"{where}: the words of the chunks differ from the chapter's paragraphs")

    # Paragraphs stay whole, except a paragraph longer than the maximum.
    whole = {paragraph.text for paragraph in chapter.paragraphs}
    too_long = [p.text for p in chapter.paragraphs if count_words(p.text) > MAX_CHUNK_WORDS]
    for chunk in chunks:
        for piece in chunk.text.split(PARAGRAPH_SEPARATOR):
            if piece not in whole and not any(piece in paragraph for paragraph in too_long):
                problems.append(f"{where}, chunk {chunk.position}: cuts a paragraph")
                break

    pages = [paragraph.page for paragraph in chapter.paragraphs]
    if all(page is None for page in pages):  # EPUB
        if any(chunk.page_start is not None for chunk in chunks):
            problems.append(f"{where}: page_start must be None for EPUB")
    else:  # PDF
        starts = [chunk.page_start for chunk in chunks]
        if any(start not in pages for start in starts):
            problems.append(f"{where}: every page_start must be the page of a paragraph")
        elif starts != sorted(starts):  # type: ignore[type-var]  # all ints here
            problems.append(f"{where}: page_start must never decrease")

    if problems:
        raise PipelineContractViolation(problems)


def validate_chapter_notes(notes: str) -> None:
    words = count_words(notes) if isinstance(notes, str) else 0
    if words == 0:
        raise PipelineContractViolation(["chapter notes are empty"])
    if words > MAX_NOTES_WORDS:
        raise PipelineContractViolation(
            [f"chapter notes have {words} words, more than {MAX_NOTES_WORDS}"]
        )


# =========================================================================== 1.1: embeddings, Q&A

EMBEDDING_DIMENSIONS = 1024  # BAAI bge-m3 (FR-010); the size of chunks.embedding
RETRIEVAL_K = 8  # passages retrieved for a question (FR-011)

# Context of the model in tokens. The worker and the API pass settings.llm_context_tokens; this is
# the default of answer_question() (the same value as in write_book_summary()).
DEFAULT_CONTEXT_TOKENS = 8192

# A citation marker in an answer: [1], [2] ... Several are written one after another: [1][3].
CITATION_MARKER = re.compile(r"\[(\d+)\]")


@dataclass(frozen=True, slots=True)
class EmbeddingResult:
    vectors: tuple[tuple[float, ...], ...]  # one per text, in the order of the texts
    model: str
    input_tokens: int  # as the API returns them (llm_usage)
    cost_usd: Decimal


class Embedder(Protocol):
    async def embed(self, *, step: UsageStep, model: str, texts: Sequence[str]) -> EmbeddingResult:
        """Embed every text: one vector per text, in the same order.

        step says what the call is for and is stored with its cost (llm_usage.step), like
        LLMClient.complete(). Raises LLMError and nothing else for a failed call; its retryable
        says whether trying again later may work.
        """
        ...


@dataclass(frozen=True, slots=True)
class Passage:
    number: int  # 1..k, the most similar first
    chunk_id: UUID
    chapter_position: int
    chapter_title: str
    chunk_position: int
    text: str  # chunks.text
    page_start: int | None  # chunks.page_start
    distance: float  # cosine distance to the question; 0 = the same direction


@dataclass(frozen=True, slots=True)
class CitationDraft:
    position: int  # 1..n: the marker [position] in the answer
    chunk_id: UUID  # the chunk of one of the passages
    quote: str  # verbatim from that chunk's text


@dataclass(frozen=True, slots=True)
class AnswerDraft:
    answer: str  # the answer with markers [1], [2] ...; or why the book does not answer it
    answerable: bool  # False: the book does not answer the question, and there are no citations
    citations: tuple[CitationDraft, ...]
    warnings: tuple[str, ...]  # for the log: statements removed, passages dropped ...


class EmbedTextsFn(Protocol):
    """One vector per text, in order. Splits the texts into batches itself; LLMError from the
    embedder is passed on unchanged."""

    async def __call__(
        self, texts: Sequence[str], *, embedder: Embedder, model: str, step: UsageStep
    ) -> tuple[tuple[float, ...], ...]: ...


class RetrievePassagesFn(Protocol):
    """The k chunks of the book nearest to query_vector by cosine distance, numbered 1..m
    (m <= k) from the most similar. Only chunks that have an embedding. Reads only."""

    async def __call__(
        self,
        session: AsyncSession,
        *,
        book_id: UUID,
        query_vector: Sequence[float],
        k: int = RETRIEVAL_K,
    ) -> tuple[Passage, ...]: ...


class AnswerQuestionFn(Protocol):
    """Answers question only from passages, in language (en | cnr), and returns a draft that
    passes validate_answer(). Asks once more when the model's JSON is invalid; LLMError from llm
    is passed on unchanged. When no passage answers the question: answerable=False and a short
    message in language, nothing invented. Passages that do not fit context_tokens are dropped,
    the least similar first (docs/contracts/pipeline.md, section 12)."""

    async def __call__(
        self,
        question: str,
        passages: tuple[Passage, ...],
        *,
        language: str,
        llm: LLMClient,
        model: str,
        context_tokens: int = DEFAULT_CONTEXT_TOKENS,
    ) -> AnswerDraft: ...


MAX_LISTED_VECTOR_PROBLEMS = 10  # a whole book of bad vectors would make an unreadable error


def validate_embeddings(vectors: Sequence[Sequence[float]], expected_count: int) -> None:
    """expected_count vectors, each of EMBEDDING_DIMENSIONS finite numbers, not all zero (a zero
    vector has no direction, so its cosine distance is undefined). Raises
    PipelineContractViolation with every problem found."""
    if len(vectors) != expected_count:
        raise PipelineContractViolation([f"{len(vectors)} vectors for {expected_count} texts"])
    problems: list[str] = []
    for index, vector in enumerate(vectors, start=1):
        if len(vector) != EMBEDDING_DIMENSIONS:
            problems.append(f"vector {index}: {len(vector)} dimensions, not {EMBEDDING_DIMENSIONS}")
        elif not all(_finite_number(value) for value in vector):
            problems.append(f"vector {index}: not all values are finite numbers")
        elif not any(vector):
            problems.append(f"vector {index}: all zero")
    if problems:
        hidden = len(problems) - MAX_LISTED_VECTOR_PROBLEMS
        if hidden > 0:
            problems = problems[:MAX_LISTED_VECTOR_PROBLEMS] + [f"... and {hidden} more"]
        raise PipelineContractViolation(problems)


def _finite_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _collapse_spaces(text: str) -> str:
    return " ".join(text.split())


def validate_answer(draft: AnswerDraft, passages: Sequence[Passage]) -> None:
    """Checks every rule of section 11 of the contract that can be checked. Raises
    PipelineContractViolation with every problem found."""
    if not isinstance(draft.answer, str) or not draft.answer.strip():
        raise PipelineContractViolation(["the answer is empty"])
    if not isinstance(draft.citations, tuple):
        raise PipelineContractViolation(["citations must be a tuple"])
    problems: list[str] = []

    positions = [citation.position for citation in draft.citations]
    if positions != list(range(1, len(positions) + 1)):
        problems.append(f"citation positions must be 1..{len(positions)}, got {positions}")

    markers = {int(number) for number in CITATION_MARKER.findall(draft.answer)}
    if missing := sorted(markers - set(positions)):
        problems.append(f"markers without a citation: {missing}")
    if unused := sorted(set(positions) - markers):
        problems.append(f"citations without a marker in the answer: {unused}")

    if draft.answerable and not draft.citations:
        problems.append("an answerable answer needs at least one citation")
    if not draft.answerable and draft.citations:
        problems.append("an unanswerable answer must have no citations")

    texts = {passage.chunk_id: _collapse_spaces(passage.text) for passage in passages}
    for citation in draft.citations:
        label = f"citation {citation.position}"
        quote = _collapse_spaces(citation.quote) if isinstance(citation.quote, str) else ""
        if citation.chunk_id not in texts:
            problems.append(f"{label}: chunk {citation.chunk_id} is not one of the passages")
        elif not quote:
            problems.append(f"{label}: the quote is empty")
        elif quote not in texts[citation.chunk_id]:
            problems.append(f"{label}: the quote is not in the text of its chunk")

    if problems:
        raise PipelineContractViolation(problems)
