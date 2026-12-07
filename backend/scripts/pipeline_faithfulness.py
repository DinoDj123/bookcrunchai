"""Faithfulness evaluation of the summaries (FR-016): claims to label by hand, then the score.

    cd backend
    python scripts/pipeline_faithfulness.py export                    # against Railway
    python scripts/pipeline_faithfulness.py export --embed-base-url http://localhost:11434/v1
    python scripts/pipeline_faithfulness.py score                     # after the labelling

export logs in to the application (BASE_URL, default the Railway address in docs/deploy.md) with
EVAL_EMAIL and EVAL_PASSWORD from the environment, and registers that account if it does not
exist yet. For the three demo books (Pride and Prejudice, The Prince, Meditations) it gets the
5-minute summary in English and in Montenegrin (POST /summaries: from the cache if it exists,
otherwise generated and paid for once), splits the overview, every chapter summary and every key
idea into sentences with split_sentences() (one sentence = one claim) and draws a random sample
of 25 claims per book and language (random.Random(2026), the same sample on every run of the same
summaries). Every sampled claim gets the 3 most similar passages of the book as help for the
labelling: the book is parsed and chunked here from tests/fixtures/books/ and the claims and
chunks are embedded with bge-m3 (LLM_BASE_URL, or --embed-base-url), cosine similarity in
memory. Without embeddings those columns stay empty and the passages can be found in the reader
of the application.

Written to docs/reports/faithfulness/: claims.xlsx (sheet "claims" with empty label and note
columns, sheet "instructions"), summaries/<book>-<language>.md (the whole summaries) and
cost.json (GET /books/{id}/usage of every book).

score reads the labelled claims.xlsx and prints and writes results.json: per book and language
the number of claims, supported, partially, not_supported, the faithfulness rate (supported ÷
labelled claims, and with "partially" counted as half) and the claims that are not supported.
An empty or unknown label is an error that lists the claim_ids.

The password is only read from the environment and never written anywhere. Never run by the
tests or CI.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import random
import re
import sys
import time
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from app.pipeline.sentences import split_sentences

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
BOOKS_DIR = BACKEND / "tests" / "fixtures" / "books"
REPORT_DIR = REPO / "docs" / "reports" / "faithfulness"
DEFAULT_BASE_URL = "https://proxy-production-43ff3358.up.railway.app"  # docs/deploy.md

# Title in the demo library -> file in tests/fixtures/books/ (the same books, app/worker/demo_seed).
BOOKS = {
    "Pride and Prejudice": "pride-and-prejudice.epub",
    "The Prince": "the-prince.pdf",
    "Meditations": "meditations.epub",
}
LANGUAGES = ("en", "cnr")
LENGTH = "5min"
SAMPLE_SIZE = 25  # per book and language, agreed with the mentors (specification Appendix E)
SEED = 2026
PASSAGES = 3
PASSAGE_CHARACTERS = 400

LABELS = ("supported", "partially", "not_supported")
CLAIM_COLUMNS = (
    "claim_id",
    "book",
    "language",
    "section",
    "chapter_position",
    "chapter_title",
    "claim",
)
# label and note right after the claim, so the labeller does not scroll past the passages.
COLUMNS = (
    *CLAIM_COLUMNS,
    "label",
    "note",
    *(f"passage_{n}_{part}" for n in range(1, PASSAGES + 1) for part in ("chapter", "text")),
)
INSTRUCTIONS = (
    "Faithfulness evaluation of the 5-minute summaries (FR-016)",
    "",
    "Every row of the sheet 'claims' is one sentence of a summary. Check it against the BOOK,",
    "not against the chapter notes, and write one label in the column 'label':",
    "",
    "supported - everything the claim says is in the book.",
    "partially - the claim is right, but with a wrong detail or an exaggeration.",
    "not_supported - the claim is not in the book, or the book says the opposite.",
    "",
    "Judge only the content, not the language or the style (also for the Montenegrin summaries).",
    "A claim that only names the book or the author ('Machiavelli writes about princes') is",
    "supported when that is true.",
    "",
    "The columns passage_1..3 hold the start of the three passages of the book most similar to",
    "the claim (bge-m3), as help. They are not proof: when they do not settle the claim, open",
    "the chapter in the reader of the application (chapter_position) or search the book.",
    "Write in 'note' why a claim is partially or not supported.",
    "",
    "When all rows have a label: python scripts/pipeline_faithfulness.py score",
)


class EvalError(Exception):
    """A problem that stops the script, with a message for the user."""


@dataclass(frozen=True, slots=True)
class Claim:
    claim_id: str
    book: str
    language: str
    section: str  # overview | chapter | key_idea
    chapter_position: int | None  # None for the overview
    chapter_title: str  # "" for the overview
    claim: str
    passages: tuple[tuple[str, str], ...] = field(default=())  # (chapter, start of the text)


# ---------------------------------------------------------------- claims and sample


def split_claims(text: str) -> list[str]:
    """The sentences of a summary text. Paragraphs and list lines are split first, because
    split_sentences() only cuts at a single space."""
    claims: list[str] = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", line).strip()  # a list marker
        if line:
            claims += [sentence.strip() for sentence in split_sentences(line) if sentence.strip()]
    return claims


def book_slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def claims_from_summary(
    summary: dict[str, Any], *, book: str, language: str, chapter_titles: dict[int, str]
) -> list[Claim]:
    """Every sentence of the overview, the chapter summaries and the key ideas, in the order of
    the summary. claim_id is <book>-<language>-<number>, numbered over all claims of the summary,
    so it does not depend on the sample."""
    parts: list[tuple[str, int | None, str, str]] = [("overview", None, "", summary["overview"])]
    parts += [
        ("chapter", c["chapter_position"], c["title"], c["content"]) for c in summary["chapters"]
    ]
    parts += [
        (
            "key_idea",
            k["chapter_position"],
            chapter_titles.get(k["chapter_position"], ""),
            k["text"],
        )
        for k in summary["key_ideas"]
    ]
    claims: list[Claim] = []
    for section, position, title, text in parts:
        for sentence in split_claims(text or ""):
            claim_id = f"{book_slug(book)}-{language}-{len(claims) + 1:03d}"
            claims.append(Claim(claim_id, book, language, section, position, title, sentence))
    return claims


def sample_claims(
    groups: dict[tuple[str, str], list[Claim]], *, size: int = SAMPLE_SIZE, seed: int = SEED
) -> tuple[list[Claim], list[tuple[str, str, int]]]:
    """`size` random claims of every (book, language), in the order of the summary, and the
    groups that had fewer (all their claims are taken). One random.Random(seed) for all groups,
    drawn in the order of `groups`, so the same summaries always give the same sample."""
    rng = random.Random(seed)
    sample: list[Claim] = []
    short: list[tuple[str, str, int]] = []
    for (book, language), claims in groups.items():
        if len(claims) <= size:
            if len(claims) < size:
                short.append((book, language, len(claims)))
            chosen = list(range(len(claims)))
        else:
            chosen = sorted(rng.sample(range(len(claims)), size))
        sample += [claims[i] for i in chosen]
    return sample, short


# ---------------------------------------------------------------- the application's API


class Api:
    """The API of the application with the session cookie kept in memory."""

    def __init__(self, base_url: str, *, timeout: float = 60) -> None:
        self._client = httpx.Client(base_url=base_url.rstrip("/") + "/api/v1", timeout=timeout)

    def close(self) -> None:
        self._client.close()

    def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        response = self._client.request(method, path, **kwargs)
        if response.status_code >= 400:
            raise EvalError(f"{method} {path}: {response.status_code} {response.text[:300]}")
        return response

    def log_in(self, email: str, password: str) -> None:
        """Log in, or register the account when the login is refused and the email is free."""
        credentials = {"email": email, "password": password}
        response = self._client.post("/auth/login", json=credentials)
        if response.status_code == 200:
            print(f"logged in as {email}")
            return
        if response.status_code != 401:
            raise EvalError(f"login: {response.status_code} {response.text[:300]}")
        response = self._client.post("/auth/register", json=credentials)
        if response.status_code == 409:
            raise EvalError(f"{email} has an account, but EVAL_PASSWORD is not its password")
        if response.status_code != 201:
            raise EvalError(f"register: {response.status_code} {response.text[:300]}")
        print(f"registered {email}")

    def find_books(self, titles: Iterable[str]) -> dict[str, dict[str, Any]]:
        """The ready book of every title (case ignored); an error when one is missing or not
        ready."""
        books = self.request("GET", "/books").json()["books"]
        found: dict[str, dict[str, Any]] = {}
        problems: list[str] = []
        for title in titles:
            matches = [b for b in books if b["title"].casefold() == title.casefold()]
            matches.sort(key=lambda b: not b["is_demo"])  # the demo book first
            if not matches:
                problems.append(f"'{title}' is not in the library")
            elif matches[0]["status"] != "ready":
                problems.append(f"'{title}' is {matches[0]['status']}, not ready")
            else:
                found[title] = matches[0]
        if problems:
            available = ", ".join(sorted({f"{b['title']} ({b['status']})" for b in books}))
            raise EvalError("; ".join(problems) + f". The library has: {available or 'nothing'}")
        return found

    def summary(
        self, book_id: str, language: str, *, timeout: float, interval: float = 5
    ) -> dict[str, Any]:
        """The ready summary: from the cache, or generated (polling its job)."""
        body = {"length": LENGTH, "language": language}
        response = self.request("POST", f"/books/{book_id}/summaries", json=body)
        if response.status_code == 202:
            job_id = response.json()["job"]["id"]
            print(f"  {language}: generating (job {job_id})", flush=True)
            deadline = time.monotonic() + timeout
            while True:
                job = self.request("GET", f"/jobs/{job_id}").json()
                if job["status"] == "done":
                    break
                if job["status"] == "failed":
                    raise EvalError(
                        f"summary {language} failed: {job['error_code']} {job['error_message']}"
                    )
                if time.monotonic() > deadline:
                    raise EvalError(f"summary {language} not ready after {timeout:.0f} s")
                time.sleep(interval)
        summary = self.request("GET", f"/books/{book_id}/summaries", params=body).json()
        if summary["status"] != "ready":
            raise EvalError(f"summary {language} is {summary['status']}, not ready")
        return summary


# ---------------------------------------------------------------- passages (bge-m3)


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


async def embed_all(texts: list[str], embedder: Any, model: str) -> list[tuple[float, ...]]:
    from app.db.models import UsageStep
    from app.pipeline import EMBED_BATCH_SIZE
    from app.pipeline.embedding import embed_texts

    vectors: list[tuple[float, ...]] = []
    for start in range(0, len(texts), EMBED_BATCH_SIZE):
        batch = texts[start : start + EMBED_BATCH_SIZE]
        vectors += await embed_texts(batch, embedder=embedder, model=model, step=UsageStep.EMBED)
    return vectors


async def add_passages(
    claims: list[Claim], *, base_url: str, model: str, timeout: float
) -> list[Claim]:
    """The claims with the PASSAGES most similar chunks of their book."""
    import openai
    from pipeline_embed_try import ScriptEmbedder  # the scripts' folder is on sys.path

    from app.core.config import get_settings
    from app.llm.factory import NO_KEY
    from app.parsing.parser import parse_book
    from app.pipeline.chunking import chunk_chapter

    sdk = openai.AsyncOpenAI(
        base_url=base_url,
        api_key=get_settings().llm_api_key or NO_KEY,
        timeout=timeout,
        max_retries=0,
    )
    embedder = ScriptEmbedder(sdk)
    result: list[Claim] = []
    for book in dict.fromkeys(c.book for c in claims):
        parsed = parse_book(BOOKS_DIR / BOOKS[book])
        chunks = [
            (f"{chapter.position}. {chapter.title}", draft.text)
            for chapter in parsed.chapters
            for draft in chunk_chapter(chapter)
        ]
        book_claims = [c for c in claims if c.book == book]
        print(f"  {book}: embedding {len(chunks)} chunks and {len(book_claims)} claims", flush=True)
        chunk_vectors = await embed_all([text for _, text in chunks], embedder, model)
        claim_vectors = await embed_all([c.claim for c in book_claims], embedder, model)
        for claim, vector in zip(book_claims, claim_vectors, strict=True):
            ranked = sorted(
                range(len(chunks)), key=lambda i: cosine(vector, chunk_vectors[i]), reverse=True
            )
            passages = tuple(
                (chunks[i][0], chunks[i][1][:PASSAGE_CHARACTERS]) for i in ranked[:PASSAGES]
            )
            result.append(_with_passages(claim, passages))
    order = {c.claim_id: n for n, c in enumerate(claims)}
    return sorted(result, key=lambda c: order[c.claim_id])


def _with_passages(claim: Claim, passages: tuple[tuple[str, str], ...]) -> Claim:
    values = asdict(claim) | {"passages": passages}
    return Claim(**values)


# ---------------------------------------------------------------- files


def write_claims_xlsx(path: Path, claims: list[Claim]) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "claims"
    sheet.append(list(COLUMNS))
    for claim in claims:
        passages = [part for passage in claim.passages for part in passage]
        passages += [""] * (2 * PASSAGES - len(passages))
        sheet.append(
            [
                claim.claim_id,
                claim.book,
                claim.language,
                claim.section,
                claim.chapter_position,
                claim.chapter_title,
                claim.claim,
                None,
                None,
                *passages,
            ]
        )
    last_row = max(sheet.max_row, 2)
    label_column = get_column_letter(COLUMNS.index("label") + 1)
    validation = DataValidation(
        type="list", formula1=f'"{",".join(LABELS)}"', allow_blank=True, showDropDown=False
    )
    validation.error = f"Choose one of: {', '.join(LABELS)}"
    validation.add(f"{label_column}2:{label_column}{last_row}")
    sheet.add_data_validation(validation)

    widths = {"claim_id": 22, "book": 18, "section": 10, "chapter_title": 28, "claim": 70}
    widths |= {"label": 15, "note": 30, "language": 9, "chapter_position": 9}
    for index, name in enumerate(COLUMNS):
        sheet.column_dimensions[get_column_letter(index + 1)].width = widths.get(
            name, 60 if name.endswith("_text") else 22
        )
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    wrap = Alignment(wrap_text=True, vertical="top")
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = wrap
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions

    instructions = workbook.create_sheet("instructions")
    instructions.column_dimensions["A"].width = 100
    for line in INSTRUCTIONS:
        instructions.append([line])
    instructions["A1"].font = Font(bold=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def summary_markdown(book: str, language: str, summary: dict[str, Any]) -> str:
    lines = [
        f"# {book}: {LENGTH} summary ({language})",
        "",
        f"{summary['word_count']} words. Generated by bookcrunch.ai for the faithfulness",
        "evaluation (FR-016); the claims in claims.xlsx are the sentences of this text.",
        "",
        "## Overview",
        "",
        summary["overview"],
        "",
    ]
    for chapter in summary["chapters"]:
        lines += [
            f"## {chapter['chapter_position']}. {chapter['title']}",
            "",
            chapter["content"],
            "",
        ]
    lines += ["## Key ideas", ""]
    lines += [f"- {k['text']} (chapter {k['chapter_position']})" for k in summary["key_ideas"]]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- score


def read_labels(path: Path) -> list[dict[str, Any]]:
    """The rows of the sheet "claims" as dicts by column name, labels normalised. An error lists
    the claim_ids with an empty or unknown label."""
    from openpyxl import load_workbook

    sheet = load_workbook(path, read_only=True, data_only=True)["claims"]
    rows = sheet.iter_rows(values_only=True)
    header = [str(name) if name is not None else "" for name in next(rows)]
    missing = [name for name in (*CLAIM_COLUMNS, "label", "note") if name not in header]
    if missing:
        raise EvalError(f"{path}: the sheet 'claims' has no column {', '.join(missing)}")
    records: list[dict[str, Any]] = []
    empty: list[str] = []
    unknown: list[str] = []
    for values in rows:
        record = dict(zip(header, values, strict=False))
        if not record.get("claim_id"):
            continue  # an empty row at the end
        label = str(record.get("label") or "").strip().lower().replace(" ", "_")
        label = {"partially_supported": "partially"}.get(label, label)
        if not label:
            empty.append(str(record["claim_id"]))
        elif label not in LABELS:
            unknown.append(f"{record['claim_id']} ({record['label']!r})")
        record["label"] = label
        records.append(record)
    problems = []
    if empty:
        problems.append(f"{len(empty)} claims have no label: {', '.join(empty)}")
    if unknown:
        problems.append(f"unknown label ({', '.join(LABELS)}): {', '.join(unknown)}")
    if problems:
        raise EvalError("; ".join(problems))
    return records


def score(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts and faithfulness rates per book and language, per language and over all."""

    def rates(rows: list[dict[str, Any]]) -> dict[str, Any]:
        counts = {label: sum(r["label"] == label for r in rows) for label in LABELS}
        total = len(rows)
        return {
            "claims": total,
            **counts,
            "faithfulness": round(counts["supported"] / total, 4) if total else None,
            "faithfulness_partially_half": (
                round((counts["supported"] + counts["partially"] / 2) / total, 4) if total else None
            ),
            "not_supported_claims": [
                {"claim_id": r["claim_id"], "claim": r["claim"], "note": r.get("note") or ""}
                for r in rows
                if r["label"] == "not_supported"
            ],
        }

    groups = dict.fromkeys((r["book"], r["language"]) for r in records)
    return {
        "by_book_and_language": [
            {"book": book, "language": language}
            | rates([r for r in records if (r["book"], r["language"]) == (book, language)])
            for book, language in groups
        ],
        "by_language": {
            language: rates([r for r in records if r["language"] == language])
            for language in dict.fromkeys(r["language"] for r in records)
        },
        "all": rates(records),
    }


def print_score(result: dict[str, Any]) -> None:
    def line(name: str, row: dict[str, Any]) -> str:
        return (
            f"{name:<28} {row['claims']:>6} {row['supported']:>9} {row['partially']:>9} "
            f"{row['not_supported']:>13} {row['faithfulness']:>8.1%} "
            f"{row['faithfulness_partially_half']:>8.1%}"
        )

    print(
        f"{'book / language':<28} {'claims':>6} {'supported':>9} {'partially':>9} "
        f"{'not_supported':>13} {'rate':>8} {'½ part.':>8}"
    )
    for row in result["by_book_and_language"]:
        print(line(f"{row['book']} ({row['language']})", row))
    for language, row in result["by_language"].items():
        print(line(f"all ({language})", row))
    print(line("all", result["all"]))
    for row in result["by_book_and_language"]:
        for claim in row["not_supported_claims"]:
            note = f"  [{claim['note']}]" if claim["note"] else ""
            print(f"not supported {claim['claim_id']}: {claim['claim']}{note}")


# ---------------------------------------------------------------- commands


def export(args: argparse.Namespace) -> int:
    email, password = os.environ.get("EVAL_EMAIL"), os.environ.get("EVAL_PASSWORD")
    if not email or not password:
        raise EvalError("set EVAL_EMAIL and EVAL_PASSWORD (the evaluation account)")
    output: Path = args.output_dir
    api = Api(args.base_url)
    try:
        print(f"application: {args.base_url}")
        api.log_in(email, password)
        books = api.find_books(BOOKS)
        groups: dict[tuple[str, str], list[Claim]] = {}
        costs: dict[str, Any] = {}
        for title, book in books.items():
            print(f"{title} ({book['id']})", flush=True)
            chapters = api.request("GET", f"/books/{book['id']}/chapters").json()["chapters"]
            chapter_titles = {c["position"]: c["title"] for c in chapters}
            for language in LANGUAGES:
                summary = api.summary(book["id"], language, timeout=args.timeout)
                claims = claims_from_summary(
                    summary, book=title, language=language, chapter_titles=chapter_titles
                )
                groups[(title, language)] = claims
                print(f"  {language}: {summary['word_count']} words, {len(claims)} claims")
                markdown = output / "summaries" / f"{book_slug(title)}-{language}.md"
                markdown.parent.mkdir(parents=True, exist_ok=True)
                markdown.write_text(summary_markdown(title, language, summary), "utf-8")
            costs[title] = {"book_id": book["id"]} | api.request(
                "GET", f"/books/{book['id']}/usage"
            ).json()
    finally:
        api.close()

    sample, short = sample_claims(groups, size=args.sample, seed=args.seed)
    for book, language, count in short:
        print(f"WARNING: {book} ({language}) has only {count} claims, all are taken")

    if args.no_passages:
        print("passages: skipped (--no-passages)")
    else:
        print(f"passages: {args.embedding_model} at {args.embed_base_url}", flush=True)
        try:
            sample = asyncio.run(
                add_passages(
                    sample,
                    base_url=args.embed_base_url,
                    model=args.embedding_model,
                    timeout=args.embed_timeout,
                )
            )
        except Exception as error:  # noqa: BLE001 - any failure leaves the columns empty
            print(
                f"WARNING: no embeddings ({type(error).__name__}: {error}); the passage columns "
                "stay empty, use the reader of the application for the labelling"
            )

    claims_path = output / "claims.xlsx"
    write_claims_xlsx(claims_path, sample)
    (output / "cost.json").write_text(
        json.dumps(
            {
                "date": datetime.now().isoformat(timespec="seconds"),
                "application": args.base_url,
                "note": "GET /books/{id}/usage: all calls for the book (processing and every "
                "summary); reduce is the step of the summaries",
                "books": costs,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        "utf-8",
    )
    print("\nclaims per book and language (all / sampled):")
    for (book, language), claims in groups.items():
        sampled = sum(c.book == book and c.language == language for c in sample)
        print(f"  {book} ({language}): {len(claims)} / {sampled}")
    with_passages = sum(bool(c.passages) for c in sample)
    print(f"passages filled for {with_passages} of {len(sample)} claims")
    for title, usage in costs.items():
        steps = ", ".join(f"{s['step']} {s['cost_usd']} USD" for s in usage["steps"])
        print(f"cost {title}: {usage['total']['cost_usd']} USD ({steps})")
    print(f"\nwritten: {claims_path}")
    return 0


def score_command(args: argparse.Namespace) -> int:
    result = score(read_labels(args.claims))
    print_score(result)
    path = args.claims.parent / "results.json"
    saved = {"date": datetime.now().isoformat(timespec="seconds"), "claims_file": args.claims.name}
    path.write_text(json.dumps(saved | result, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(f"\nwritten: {path}")
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    export_parser = commands.add_parser("export", help="claims.xlsx, summaries and cost.json")
    export_parser.add_argument("--base-url", default=os.environ.get("BASE_URL") or DEFAULT_BASE_URL)
    export_parser.add_argument("--output-dir", type=Path, default=REPORT_DIR)
    export_parser.add_argument("--sample", type=int, default=SAMPLE_SIZE)
    export_parser.add_argument("--seed", type=int, default=SEED)
    export_parser.add_argument("--timeout", type=float, default=1800, help="per summary, s")
    export_parser.add_argument("--no-passages", action="store_true")
    export_parser.add_argument("--embed-base-url", default=None, help="default: LLM_BASE_URL")
    export_parser.add_argument(
        "--embedding-model", default="bge-m3", help="OpenRouter: baai/bge-m3"
    )
    export_parser.add_argument("--embed-timeout", type=float, default=300)

    score_parser = commands.add_parser("score", help="results.json from the labelled claims")
    score_parser.add_argument("--claims", type=Path, default=REPORT_DIR / "claims.xlsx")
    args = parser.parse_args(argv)
    if args.command == "export" and args.embed_base_url is None:
        from app.core.config import get_settings

        args.embed_base_url = get_settings().llm_base_url
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        return export(args) if args.command == "export" else score_command(args)
    except EvalError as error:
        print(f"ERROR: {error}")
        return 1


if __name__ == "__main__":
    # The Windows console is cp1252 by default: no č, ć, š, ž, đ in the Montenegrin claims.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    sys.exit(main())
