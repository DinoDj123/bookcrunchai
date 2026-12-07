"""Questions on a real model, by hand: retrieval and answer_question() with verified citations.

    cd backend
    python scripts/pipeline_qa_try.py --base-url http://localhost:11434/v1     # Ollama
    python scripts/pipeline_qa_try.py -q "Why are mercenaries dangerous?" --language cnr

The book is one of tests/fixtures/books/ (default The Prince), parsed and chunked by the real
parser and chunker. Every chunk is embedded with embed_texts(); for every question the RETRIEVAL_K
nearest chunks (cosine distance, computed here as pgvector does it) are given to
answer_question(), and the answer, its citations and warnings are printed. No database.

The server and the key come from the settings (LLM_BASE_URL, LLM_API_KEY in .env; --base-url
overrides the server). Free with Ollama (`ollama pull bge-m3`, `ollama pull gemma3:12b`, and a
context of at least 8,192 tokens: OLLAMA_CONTEXT_LENGTH=8192); a paid provider bills the calls.
Never run by the tests or CI.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
import uuid
from pathlib import Path

import openai
from pipeline_embed_try import ScriptEmbedder  # the scripts' folder is on sys.path
from pipeline_notes_try import ScriptLLMClient

from app.core.config import get_settings
from app.db.models import UsageStep
from app.llm.base import LLMError
from app.llm.factory import NO_KEY
from app.parsing.parser import parse_book
from app.pipeline import EMBED_BATCH_SIZE, RETRIEVAL_K, Passage, validate_answer
from app.pipeline.chunking import chunk_chapter
from app.pipeline.embedding import embed_texts
from app.pipeline.qa import answer_question

BOOKS = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "books"
QUESTIONS = {
    "the-prince.pdf": [
        "Is it better for a prince to be loved or feared?",
        "Why are mercenaries dangerous?",
        "What did Machiavelli eat for breakfast?",  # not in the book
    ],
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("book", nargs="?", default="the-prince.pdf")
    parser.add_argument("--embedding-model", default="bge-m3")
    parser.add_argument("--model", default=None, help="default: LLM_MODEL_STRONG")
    parser.add_argument("--base-url", default=None, help="default: LLM_BASE_URL")
    parser.add_argument("--language", default="en", choices=["en", "cnr"])
    parser.add_argument("--context-tokens", type=int, default=None, help="LLM_CONTEXT_TOKENS")
    parser.add_argument("--timeout", type=float, default=None, help="LLM_TIMEOUT_SECONDS")
    parser.add_argument("-q", "--question", action="append", help="default: three questions")
    return parser.parse_args()


async def main() -> int:
    args = parse_args()
    settings = get_settings()
    questions = args.question or QUESTIONS.get(args.book)
    if not questions:
        print(f"no default questions for {args.book}: give them with -q")
        return 1
    model = args.model or settings.llm_model_strong
    context_tokens = args.context_tokens or settings.llm_context_tokens

    book = parse_book(BOOKS / args.book)
    chunks = [(chapter, draft) for chapter in book.chapters for draft in chunk_chapter(chapter)]
    base_url = args.base_url or settings.llm_base_url
    sdk = openai.AsyncOpenAI(
        base_url=base_url,
        api_key=settings.llm_api_key or NO_KEY,
        timeout=args.timeout or settings.llm_timeout_seconds,
        max_retries=0,
    )
    embedder = ScriptEmbedder(sdk)
    llm = ScriptLLMClient(sdk, concurrency=1)
    print(f"server: {base_url}   embeddings: {args.embedding_model}   model: {model}")
    print(f"book:   {book.title} ({args.book}), {len(chunks)} chunks, context {context_tokens}")

    try:
        vectors: list[tuple[float, ...]] = []
        for start in range(0, len(chunks), EMBED_BATCH_SIZE):
            batch = [draft.text for _, draft in chunks[start : start + EMBED_BATCH_SIZE]]
            vectors += await embed_texts(
                batch, embedder=embedder, model=args.embedding_model, step=UsageStep.EMBED
            )
        for question in questions:
            (query,) = await embed_texts(
                [question], embedder=embedder, model=args.embedding_model, step=UsageStep.QA
            )
            # Both vectors have length 1, so the cosine distance is 1 - their dot product.
            ranked = sorted(
                (1 - sum(a * b for a, b in zip(query, vector, strict=True)), index)
                for index, vector in enumerate(vectors)
            )[:RETRIEVAL_K]
            passages = tuple(
                Passage(
                    number=number,
                    chunk_id=uuid.uuid4(),
                    chapter_position=chunks[index][0].position,
                    chapter_title=chunks[index][0].title,
                    chunk_position=chunks[index][1].position,
                    text=chunks[index][1].text,
                    page_start=chunks[index][1].page_start,
                    distance=distance,
                )
                for number, (distance, index) in enumerate(ranked, start=1)
            )
            started = time.perf_counter()
            draft = await answer_question(
                question,
                passages,
                language=args.language,
                llm=llm,
                model=model,
                context_tokens=context_tokens,
            )
            validate_answer(draft, passages)
            seconds = time.perf_counter() - started
            by_chunk = {passage.chunk_id: passage for passage in passages}

            print(f"\n=== {question}   ({seconds:.1f} s, nearest {passages[0].distance:.3f})")
            print(f"answerable: {draft.answerable}")
            print(draft.answer)
            for citation in draft.citations:
                source = by_chunk[citation.chunk_id]
                print(
                    f"  [{citation.position}] passage {source.number}, "
                    f"{source.chapter_title[:45]}, p. {source.page_start}: {citation.quote!r}"
                )
            for warning in draft.warnings:
                print(f"  warning: {warning}")
    except LLMError as error:
        print(f"LLMError {error.code} (retryable={error.retryable}): {error.message}")
        return 1

    calls = [call for call in llm.calls if call[0] == UsageStep.QA]
    print(
        f"\nAnswers: {len(calls)} calls, {sum(c[1] for c in calls)} input and "
        f"{sum(c[2] for c in calls)} output tokens, {sum(c[3] for c in calls):.1f} s"
    )
    return 0


if __name__ == "__main__":
    # The Windows console is cp1252 by default: no č, ć, š, ž, đ in the questions or the book.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    sys.exit(asyncio.run(main()))
