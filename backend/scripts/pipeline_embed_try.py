"""Embeddings and retrieval on a real model, by hand: to see which chunks a question finds.

    cd backend
    python scripts/pipeline_embed_try.py                                 # The Prince, bge-m3
    python scripts/pipeline_embed_try.py --model bge-m3                  # Ollama on this machine
    python scripts/pipeline_embed_try.py meditations.epub -q "What is death?" -q "Šta je smrt?"

The book is one of tests/fixtures/books/; it is parsed and chunked by the real parser and chunker.
Every chunk is embedded with embed_texts() in batches of EMBED_BATCH_SIZE, the vectors are kept in
memory, and for every question the 8 nearest chunks are listed (cosine distance, computed here the
same way pgvector does it). No database.

The server and the key come from the settings (LLM_BASE_URL, LLM_API_KEY in .env; --base-url
overrides the server). Free with Ollama (`ollama pull bge-m3`); a paid provider bills the calls.
Never run by the tests or CI.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import openai

from app.core.config import get_settings
from app.db.models import UsageStep
from app.llm.base import LLMError, LLMErrorCode
from app.llm.factory import NO_KEY
from app.parsing.parser import parse_book
from app.pipeline import EMBED_BATCH_SIZE, RETRIEVAL_K
from app.pipeline.chunking import chunk_chapter
from app.pipeline.embedding import embed_texts
from app.pipeline.fake import EmbeddingResult  # TODO: from app.llm.base after Daris's PR

BOOKS = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "books"
QUESTIONS = {
    "the-prince.pdf": [
        "How should a prince keep faith?",
        "Is it better for a prince to be loved or feared?",
        "Why are mercenaries dangerous?",
        "Kako vladar treba da izbjegava laskavce?",
        "Da li je sreća (fortuna) jača od ljudske volje?",
    ],
}
PREVIEW_CHARACTERS = 80


class ScriptEmbedder:
    """An Embedder for this script only: one SDK call per batch, no retries, no database.
    Each call is kept in self.calls as (step, number of texts, input tokens, seconds)."""

    def __init__(self, sdk: openai.AsyncOpenAI) -> None:
        self._sdk = sdk
        self.calls: list[tuple[UsageStep, int, int, float]] = []

    async def embed(self, *, step: UsageStep, model: str, texts: Sequence[str]) -> EmbeddingResult:
        started = time.perf_counter()
        try:
            response = await self._sdk.embeddings.create(model=model, input=list(texts))
        except openai.APIError as error:
            raise LLMError(LLMErrorCode.LLM_UNAVAILABLE, str(error), retryable=True) from error
        seconds = time.perf_counter() - started
        data = sorted(response.data, key=lambda item: item.index)
        input_tokens = response.usage.prompt_tokens if response.usage else 0
        self.calls.append((step, len(texts), input_tokens, seconds))
        return EmbeddingResult(
            vectors=tuple(tuple(item.embedding) for item in data),
            model=model,
            input_tokens=input_tokens,
            cost_usd=Decimal(0),
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("book", nargs="?", default="the-prince.pdf")
    parser.add_argument("--model", default="baai/bge-m3", help="Ollama: bge-m3")
    parser.add_argument("--base-url", default=None, help="default: LLM_BASE_URL")
    parser.add_argument(
        "-q", "--question", action="append", help="default: five questions for The Prince"
    )
    return parser.parse_args()


async def main() -> int:
    args = parse_args()
    settings = get_settings()
    questions = args.question or QUESTIONS.get(args.book)
    if not questions:
        print(f"no default questions for {args.book}: give them with -q")
        return 1

    book = parse_book(BOOKS / args.book)
    chunks = [
        (chapter.position, chapter.title, draft.text)
        for chapter in book.chapters
        for draft in chunk_chapter(chapter)
    ]
    base_url = args.base_url or settings.llm_base_url
    sdk = openai.AsyncOpenAI(
        base_url=base_url,
        api_key=settings.llm_api_key or NO_KEY,
        timeout=settings.llm_timeout_seconds,
        max_retries=0,
    )
    embedder = ScriptEmbedder(sdk)
    print(f"server: {base_url}   model: {args.model}")
    print(
        f"book:   {book.title} ({args.book}), {len(book.chapters)} chapters, {len(chunks)} chunks"
    )

    started = time.perf_counter()
    vectors: list[tuple[float, ...]] = []
    try:
        for start in range(0, len(chunks), EMBED_BATCH_SIZE):
            batch = [chunk_text for _, _, chunk_text in chunks[start : start + EMBED_BATCH_SIZE]]
            vectors += await embed_texts(
                batch, embedder=embedder, model=args.model, step=UsageStep.EMBED
            )
    except LLMError as error:
        print(f"LLMError {error.code} (retryable={error.retryable}): {error.message}")
        return 1
    book_seconds = time.perf_counter() - started
    book_tokens = sum(call[2] for call in embedder.calls)
    print(
        f"chunks embedded: {len(embedder.calls)} calls, {book_tokens} tokens, {book_seconds:.1f} s"
    )

    for question in questions:
        (query,) = await embed_texts(
            [question], embedder=embedder, model=args.model, step=UsageStep.QA
        )
        # Both vectors have length 1, so the cosine distance is 1 - their dot product.
        ranked = sorted(
            (1 - sum(a * b for a, b in zip(query, vector, strict=True)), index)
            for index, vector in enumerate(vectors)
        )
        print(f"\n=== {question}")
        for number, (distance, index) in enumerate(ranked[:RETRIEVAL_K], start=1):
            position, title, chunk_text = chunks[index]
            preview = " ".join(chunk_text.split())[:PREVIEW_CHARACTERS]
            print(f"{number}. [{position:>2}] {title[:50]:<50} {distance:.4f}  {preview}")

    total_tokens = sum(call[2] for call in embedder.calls)
    print(
        f"\nTotal: {len(embedder.calls)} calls, {total_tokens} tokens, "
        f"{time.perf_counter() - started:.1f} s"
    )
    return 0


if __name__ == "__main__":
    # The Windows console is cp1252 by default: no č, ć, š, ž, đ in the questions or the book.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    sys.exit(asyncio.run(main()))
