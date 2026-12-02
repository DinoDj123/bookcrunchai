"""Fakes for Track B (worker, database, API, UI): chunker, chapter notes, embedder, answers.

They follow every checked rule of the contract, so the worker and the API can be built and tested
before the real implementations exist. They make no LLM or embedding call and cost nothing.

Environment variables for testing the worker:
    FAKE_NOTES_DELAY=1   -> waits 1 second per chapter, to see the chapter_notes stage in the UI
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from app.parsing import Chapter, count_words

from .contract import (
    DEFAULT_CONTEXT_TOKENS,
    EMBED_BATCH_SIZE,
    EMBEDDING_DIMENSIONS,
    MAX_CHUNK_WORDS,
    AnswerDraft,
    ChapterForNotes,
    ChunkDraft,
    CitationDraft,
    Passage,
    estimate_tokens,
)

if TYPE_CHECKING:
    from app.db.models import UsageStep
    from app.llm.base import Embedder, LLMClient


# TODO: remove when app.llm.base has it (Daris's PR), and import it from there.
@dataclass(frozen=True)
class EmbeddingResult:
    vectors: tuple[tuple[float, ...], ...]  # one per text, in the order of the texts
    model: str
    input_tokens: int
    cost_usd: Decimal


def _chunk(position: int, text: str, page: int | None) -> ChunkDraft:
    return ChunkDraft(
        position=position,
        text=text,
        word_count=count_words(text),
        token_count=estimate_tokens(text),
        page_start=page,
    )


def fake_chunk_chapter(chapter: Chapter) -> tuple[ChunkDraft, ...]:
    """One chunk per paragraph; a paragraph over the maximum is cut every 500 words. Follows the
    checked rules, so it works on real books too, but its chunks are smaller than the target of
    about 350 words and it does not look for sentence boundaries."""
    chunks: list[ChunkDraft] = []
    for paragraph in chapter.paragraphs:
        words = paragraph.text.split()  # normalised text: single spaces, so nothing is lost
        for start in range(0, len(words), MAX_CHUNK_WORDS):
            text = " ".join(words[start : start + MAX_CHUNK_WORDS])
            chunks.append(_chunk(len(chunks) + 1, text, paragraph.page))
    return tuple(chunks)


async def fake_write_chapter_notes(
    chapter: ChapterForNotes,
    *,
    language: str | None,
    llm: LLMClient,
    model: str,
    budget_tokens: int,
) -> str:
    """Fixed notes from the first words of the chapter. Makes no LLM call and costs nothing."""
    delay = float(os.getenv("FAKE_NOTES_DELAY", "0"))
    if delay > 0:
        await asyncio.sleep(delay)
    first_words = " ".join(" ".join(chapter.chunks).split()[:40])
    return f"Fake notes for “{chapter.title}”: {first_words} …"


# --------------------------------------------------------------------------- embeddings


def fake_vector(text: str) -> tuple[float, ...]:
    """A bag of words: every lower-case word adds 1 to a dimension chosen by its hash, and the sum
    is scaled to length 1. Texts that share words point in similar directions, so retrieval with
    these vectors finds passages that use the words of the question. A text without words is
    hashed whole, so the vector is never zero."""
    vector = [0.0] * EMBEDDING_DIMENSIONS
    for word in re.findall(r"\w+", text.lower()) or [text]:
        digest = hashlib.sha256(word.encode()).digest()  # hash() differs between processes
        vector[int.from_bytes(digest[:4], "big") % EMBEDDING_DIMENSIONS] += 1.0
    length = math.sqrt(sum(value * value for value in vector))
    return tuple(value / length for value in vector)


class FakeEmbedder:
    """An Embedder without network or cost: fake_vector() for every text; input_tokens is the
    number of words."""

    async def embed(self, *, step: UsageStep, model: str, texts: Sequence[str]) -> EmbeddingResult:
        return EmbeddingResult(
            vectors=tuple(fake_vector(text) for text in texts),
            model=model,
            input_tokens=sum(count_words(text) for text in texts),
            cost_usd=Decimal(0),
        )


async def fake_embed_texts(
    texts: Sequence[str], *, embedder: Embedder, model: str, step: UsageStep
) -> tuple[tuple[float, ...], ...]:
    """One batch in one call to embedder, like the real embed_texts()."""
    if not 1 <= len(texts) <= EMBED_BATCH_SIZE:
        raise ValueError(f"embed_texts() takes 1..{EMBED_BATCH_SIZE} texts, got {len(texts)}")
    result = await embedder.embed(step=step, model=model, texts=list(texts))
    return result.vectors


# --------------------------------------------------------------------------- questions

FAKE_QUOTE_MAX_WORDS = 40
NOT_ANSWERED = {
    "en": "The book does not appear to answer this question.",
    "cnr": "Čini se da knjiga ne odgovara na ovo pitanje.",
}
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s")


async def fake_answer_question(
    question: str,
    passages: tuple[Passage, ...],
    *,
    language: str,
    llm: LLMClient,
    model: str,
    context_tokens: int = DEFAULT_CONTEXT_TOKENS,
) -> AnswerDraft:
    """Answers with the first sentence of passage 1 (at most 40 words), cited as [1]. Without
    passages the book does not answer the question. Makes no LLM call and costs nothing."""
    if not passages:
        message = NOT_ANSWERED.get(language, NOT_ANSWERED["en"])
        return AnswerDraft(answer=message, answerable=False, citations=(), warnings=())
    first = passages[0]
    sentence = _SENTENCE_END.split(" ".join(first.text.split()), maxsplit=1)[0]
    quote = " ".join(sentence.split()[:FAKE_QUOTE_MAX_WORDS])
    return AnswerDraft(
        answer=f"{quote} [1]",
        answerable=True,
        citations=(CitationDraft(position=1, chunk_id=first.chunk_id, quote=quote),),
        warnings=(),
    )
