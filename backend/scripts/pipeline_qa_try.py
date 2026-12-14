"""Questions on a real model, by hand: retrieval and answer_question() with verified citations.

    cd backend
    python scripts/pipeline_qa_try.py --base-url http://localhost:11434/v1     # Ollama, all books
    python scripts/pipeline_qa_try.py --book the-prince.pdf --timeout 600
    python scripts/pipeline_qa_try.py --id tp-03 --id pp-03
    python scripts/pipeline_qa_try.py --book the-prince.pdf -q "Why are mercenaries dangerous?"

The questions come from tests/fixtures/qa/questions.json (ten for each of three books, with the
chapter that answers them or null), or from -q for one book. Every book is parsed and chunked by
the real parser and chunker, and every chunk is embedded with embed_texts() in batches of
EMBED_BATCH_SIZE. For every question the RETRIEVAL_K nearest chunks (cosine distance, computed
here as pgvector does it) are given to answer_question() with LLM_MODEL_STRONG. No database.

For every question the script prints and writes to a JSON report: the rank of the expected
chapter in the top RETRIEVAL_K (or null), the distance of the nearest passage, answerable, the
statements and citations the model gave and how many of them passed the check, the warnings,
the time, the input and output tokens, the answer with its citations and the raw answers of the
model (to see why a quote failed the check). The report goes to --output (default: the system
temp folder, outside the repository; never commit it). At the end the distances of the nearest
passage are summed up for calibrating MAX_RELEVANT_DISTANCE.

The server and the key come from the settings (LLM_BASE_URL, LLM_API_KEY in .env; --base-url
overrides the server). Free with Ollama (`ollama pull bge-m3`, `ollama pull gemma3:12b`, and a
context of at least 8,192 tokens: OLLAMA_CONTEXT_LENGTH=8192); a paid provider bills the calls.
Never run by the tests or CI.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import openai
from pipeline_embed_try import ScriptEmbedder  # the scripts' folder is on sys.path
from pipeline_notes_try import ScriptLLMClient

from app.core.config import get_settings
from app.db.models import UsageStep
from app.llm.base import LLMError, LLMResult
from app.llm.factory import NO_KEY
from app.parsing.parser import parse_book
from app.pipeline import EMBED_BATCH_SIZE, RETRIEVAL_K, Passage, validate_answer
from app.pipeline.chunking import chunk_chapter
from app.pipeline.embedding import embed_texts
from app.pipeline.qa import MAX_RELEVANT_DISTANCE, _check, answer_question

BACKEND = Path(__file__).resolve().parents[1]
BOOKS = BACKEND / "tests" / "fixtures" / "books"
QUESTIONS = BACKEND / "tests" / "fixtures" / "qa" / "questions.json"
DEFAULT_CONTEXT_TOKENS = 8192


@dataclass(frozen=True, slots=True)
class Question:
    id: str
    book: str
    question: str
    language: str
    expected_chapter_position: int | None


class RecordingLLMClient(ScriptLLMClient):
    """ScriptLLMClient that also keeps the text of every answer, to count the statements and
    citations the model gave before answer_question() checked them."""

    def __init__(self, sdk: openai.AsyncOpenAI) -> None:
        super().__init__(sdk, concurrency=1)
        self.texts: list[str] = []

    async def complete(
        self, *, step: UsageStep, model: str, system: str, user: str, max_tokens: int
    ) -> LLMResult:
        result = await super().complete(
            step=step, model=model, system=system, user=user, max_tokens=max_tokens
        )
        self.texts.append(result.text)
        return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    parser.add_argument("--book", default=None, help="only this book, e.g. the-prince.pdf")
    parser.add_argument("--id", action="append", help="only these questions, e.g. --id tp-03")
    parser.add_argument("-q", "--question", action="append", help="ask this instead (--book)")
    parser.add_argument("--language", default="en", choices=["en", "cnr"], help="for -q")
    parser.add_argument("--embedding-model", default="bge-m3", help="OpenRouter: baai/bge-m3")
    parser.add_argument("--model", default=None, help="default: LLM_MODEL_STRONG")
    parser.add_argument("--base-url", default=None, help="default: LLM_BASE_URL")
    parser.add_argument("--context-tokens", type=int, default=DEFAULT_CONTEXT_TOKENS)
    parser.add_argument("--timeout", type=float, default=None, help="LLM_TIMEOUT_SECONDS")
    parser.add_argument("--output", type=Path, default=None, help="the JSON report")
    return parser.parse_args()


def load_questions(args: argparse.Namespace) -> list[Question]:
    if args.question:
        if args.id:
            raise SystemExit("--id chooses questions of --questions; it cannot be used with -q")
        book = args.book or "the-prince.pdf"
        return [
            Question(f"q{number}", book, text, args.language, None)
            for number, text in enumerate(args.question, start=1)
        ]
    items = json.loads(args.questions.read_text(encoding="utf-8"))
    questions = [Question(**item) for item in items]
    unknown = sorted(set(args.id or ()) - {q.id for q in questions})
    if unknown:
        raise SystemExit(f"no question with --id {', '.join(unknown)} in {args.questions}")
    return [
        q
        for q in questions
        if (args.book is None or q.book == args.book) and (args.id is None or q.id in args.id)
    ]


def raw_counts(texts: list[str], language: str) -> tuple[int, int]:
    """Statements and citations in the last valid answer of the model (before the check)."""
    for text in reversed(texts):
        answer, _ = _check(text, language)  # the same parsing answer_question() does
        if answer is not None:
            return len(answer.statements), sum(len(s.citations) for s in answer.statements)
    return 0, 0


async def ask(
    question: Question,
    chunks: list[tuple[Any, Any]],
    vectors: list[tuple[float, ...]],
    *,
    embedder: ScriptEmbedder,
    llm: RecordingLLMClient,
    args: argparse.Namespace,
    model: str,
) -> dict[str, Any]:
    started = time.perf_counter()
    embed_calls = len(embedder.calls)
    (query,) = await embed_texts(
        [question.question], embedder=embedder, model=args.embedding_model, step=UsageStep.QA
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
    expected = question.expected_chapter_position
    rank = next(
        (p.number for p in passages if expected is not None and p.chapter_position == expected),
        None,
    )
    record: dict[str, Any] = {
        "id": question.id,
        "book": question.book,
        "language": question.language,
        "question": question.question,
        "expected_chapter_position": expected,
        "expected_rank": rank,
        "nearest_distance": round(passages[0].distance, 4),
        "passages": [
            {"number": p.number, "chapter": p.chapter_position, "distance": round(p.distance, 4)}
            for p in passages
        ],
    }

    qa_calls, texts = len(llm.calls), len(llm.texts)
    try:
        draft = await answer_question(
            question.question,
            passages,
            language=question.language,
            llm=llm,
            model=model,
            context_tokens=args.context_tokens,
        )
        validate_answer(draft, passages)
    except LLMError as error:
        draft = None
        record["error"] = f"LLMError {error.code} (retryable={error.retryable}): {error.message}"
    calls = llm.calls[qa_calls:]
    question_embed = embedder.calls[embed_calls:]
    record |= {
        "seconds": round(time.perf_counter() - started, 1),
        "llm_calls": len(calls),
        "input_tokens": sum(c[1] for c in calls) + sum(c[2] for c in question_embed),
        "output_tokens": sum(c[2] for c in calls),
        "raw_answers": llm.texts[texts:],  # what the model wrote, before the check
    }
    if draft is None:
        return record

    statements_given, citations_given = raw_counts(llm.texts[texts:], question.language)
    not_found = sum("is not in the passages" in w for w in draft.warnings)
    # "quote matched apart from punctuation" (no word left out) is not counted as shortened.
    shortened = sum("quote shortened to its verbatim part" in w for w in draft.warnings)
    removed = sum(w.startswith("removed statement") for w in draft.warnings)
    by_chunk = {p.chunk_id: p for p in passages}
    record |= {
        "answerable": draft.answerable,
        "statements_given": statements_given,
        "statements_kept": statements_given - removed if draft.answerable else 0,
        "citations_given": citations_given,
        "citations_verified": citations_given - not_found,
        "citations_shortened": shortened,
        "citations_final": len(draft.citations),
        "warnings": list(draft.warnings),
        "answer": draft.answer,
        "citations": [
            {
                "position": c.position,
                "passage": by_chunk[c.chunk_id].number,
                "chapter": by_chunk[c.chunk_id].chapter_position,
                "quote": c.quote,
            }
            for c in draft.citations
        ],
    }
    return record


def print_record(record: dict[str, Any]) -> None:
    print(
        f"\n=== {record['id']} [{record['language']}] {record['question']}\n"
        f"expected chapter {record['expected_chapter_position']}, rank {record['expected_rank']}, "
        f"nearest {record['nearest_distance']:.3f}, {record['seconds']} s, "
        f"{record['input_tokens']} in / {record['output_tokens']} out tokens"
    )
    if "error" in record:
        print(record["error"])
        return
    print(
        f"answerable: {record['answerable']}   statements {record['statements_kept']}/"
        f"{record['statements_given']}   citations verified {record['citations_verified']}/"
        f"{record['citations_given']} (shortened {record['citations_shortened']})"
    )
    print(record["answer"])
    for citation in record["citations"]:
        print(
            f"  [{citation['position']}] passage {citation['passage']}, "
            f"chapter {citation['chapter']}: {citation['quote']!r}"
        )
    for warning in record["warnings"]:
        print(f"  warning: {warning}")


def summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    """recall@k and the nearest distances, per book and over all books."""
    result: dict[str, Any] = {}
    for book in [*sorted({r["book"] for r in records}), "all"]:
        rows = [r for r in records if book in ("all", r["book"])]
        answered = [r for r in rows if r["expected_chapter_position"] is not None]
        not_answered = [r for r in rows if r["expected_chapter_position"] is None]
        ranks = [r["expected_rank"] for r in answered if r["expected_rank"] is not None]
        timed = [r for r in rows if "error" not in r]
        result[book] = {
            f"recall_at_{RETRIEVAL_K}": f"{len(ranks)}/{len(answered)}",
            "mean_rank": round(statistics.mean(ranks), 2) if ranks else None,
            "max_nearest_answered": max((r["nearest_distance"] for r in answered), default=None),
            "min_nearest_not_answered": min(
                (r["nearest_distance"] for r in not_answered), default=None
            ),
            "not_answered_refused": sum(r.get("answerable") is False for r in not_answered),
            "not_answered": len(not_answered),
            "mean_seconds": round(statistics.mean(r["seconds"] for r in timed), 1)
            if timed
            else None,
            "mean_input_tokens": round(statistics.mean(r["input_tokens"] for r in timed))
            if timed
            else None,
            "mean_output_tokens": round(statistics.mean(r["output_tokens"] for r in timed))
            if timed
            else None,
        }
    return result


async def main() -> int:
    args = parse_args()
    settings = get_settings()
    questions = load_questions(args)
    if not questions:
        print("no questions (check --book and --id)")
        return 1
    model = args.model or settings.llm_model_strong
    base_url = args.base_url or settings.llm_base_url
    output = args.output or Path(tempfile.gettempdir()) / (
        f"bookcrunch-qa-{datetime.now():%Y%m%d-%H%M%S}.json"
    )
    sdk = openai.AsyncOpenAI(
        base_url=base_url,
        api_key=settings.llm_api_key or NO_KEY,
        timeout=args.timeout or settings.llm_timeout_seconds,
        max_retries=0,
    )
    embedder = ScriptEmbedder(sdk)
    llm = RecordingLLMClient(sdk)
    print(f"server: {base_url}   embeddings: {args.embedding_model}   model: {model}")
    print(f"context: {args.context_tokens}   MAX_RELEVANT_DISTANCE: {MAX_RELEVANT_DISTANCE}")

    records: list[dict[str, Any]] = []
    report: dict[str, Any] = {
        "date": datetime.now().isoformat(timespec="seconds"),
        "server": base_url,
        "embedding_model": args.embedding_model,
        "model": model,
        "context_tokens": args.context_tokens,
        "max_relevant_distance": MAX_RELEVANT_DISTANCE,
        "books": {},
        "questions": records,
    }
    try:
        for book_file in dict.fromkeys(q.book for q in questions):
            started = time.perf_counter()
            book = parse_book(BOOKS / book_file)
            chunks = [(ch, draft) for ch in book.chapters for draft in chunk_chapter(ch)]
            calls = len(embedder.calls)
            vectors: list[tuple[float, ...]] = []
            for start in range(0, len(chunks), EMBED_BATCH_SIZE):
                batch = [draft.text for _, draft in chunks[start : start + EMBED_BATCH_SIZE]]
                vectors += await embed_texts(
                    batch, embedder=embedder, model=args.embedding_model, step=UsageStep.EMBED
                )
            book_calls = embedder.calls[calls:]
            report["books"][book_file] = {
                "title": book.title,
                "chunks": len(chunks),
                "embed_calls": len(book_calls),
                "embed_tokens": sum(c[2] for c in book_calls),
                "embed_seconds": round(time.perf_counter() - started, 1),
            }
            print(f"\n##### {book.title} ({book_file}): {report['books'][book_file]}")
            for question in (q for q in questions if q.book == book_file):
                record = await ask(
                    question, chunks, vectors, embedder=embedder, llm=llm, args=args, model=model
                )
                records.append(record)
                print_record(record)
                report["summary"] = summary(records)
                output.write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
    except LLMError as error:  # the embeddings: without them nothing can be asked
        print(f"LLMError {error.code} (retryable={error.retryable}): {error.message}")
        return 1

    print("\n##### summary")
    for book, row in report["summary"].items():
        print(f"{book}: {row}")
    print(f"\nreport: {output}")
    return 0


if __name__ == "__main__":
    # The Windows console is cp1252 by default: no č, ć, š, ž, đ in the questions or the book.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    sys.exit(asyncio.run(main()))
