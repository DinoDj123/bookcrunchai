"""Faithfulness evaluation of the summaries (FR-016): claims to label by hand, then the score.

    cd backend
    python scripts/pipeline_faithfulness.py export --embed-base-url http://localhost:11434/v1
    python scripts/pipeline_faithfulness.py merge                     # after the labelling
    python scripts/pipeline_faithfulness.py score                     # after label_final

export logs in to the application (BASE_URL, default the Railway address in docs/deploy.md) with
EVAL_EMAIL and EVAL_PASSWORD from the environment, and registers that account if it does not
exist yet. It first checks that the three books (Pride and Prejudice, The Prince, Meditations)
are in the demo library and ready, and that each has a ready 5-minute summary in English and in
Montenegrin (GET /summaries). It never generates a summary: if one is missing it stops and says
which. The overview, every chapter summary and every key idea are split into sentences with
split_sentences() (one sentence = one claim), and a random sample of 25 claims per book and
language is drawn (random.Random(2026), the same sample on every run of the same summaries).

The 150 claims are divided between the two labellers (assign_claims()): 10 for calibration and
20 for agreement, labelled by both, and 60 for each of Dino and Daris alone. Every sampled claim
gets the 3 most similar passages of the book as help for the labelling: the book is parsed and
chunked here from tests/fixtures/books/, and the claims and chunks are embedded with bge-m3
(LLM_BASE_URL, or --embed-base-url), cosine similarity in memory. Without embeddings those
columns stay empty and the passages can be found in the reader of the application.

Written to docs/reports/faithfulness/: claims_dino.xlsx and claims_daris.xlsx (sheet "claims"
with the labeller's 90 claims and empty label and note columns, sheet "instructions"),
claims.csv (all 150 claims and who labels them), summaries/<book>-<language>.md (the whole
summaries), meta.json (the summaries' ids, the model, the sample and the division) and cost.json
(GET /books/{id}/usage of every book).

merge reads both labelled files and writes labels.csv: one row per claim with label_dino,
label_daris and label_final, which is the label when one labeller labelled the claim or both gave
the same one, and empty where they disagree on a "both" claim and for the calibration claims
(those may stay unlabelled in the files: they are decided at the joint session). The empty ones
are checked together and written by hand.

score reads labels.csv (an empty or unknown label_final is an error that lists the claim_ids)
and prints and writes results.json: per book and language the number of claims, supported,
partially, not_supported, the faithfulness rate (supported ÷ labelled claims, and with
"partially" counted as half) and the claims that are not supported; the same rates with the
stricter of the two labels instead of label_final (a lower bound); and the agreement of the two
labellers on the 20 claims both labelled alone (share of equal labels, Cohen's kappa, the
disagreements).

The password is only read from the environment and never written anywhere. Never run by the
tests or CI.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import os
import random
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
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
# The API does not return the models; these are LLM_MODEL_STRONG (summaries) and LLM_MODEL_FAST
# (chapter notes) on Railway as docs/deploy.md gives them, checked in the Railway database for
# the 12 demo summaries on 08.12.2026. --summary-model and --notes-model override them.
SUMMARY_MODEL = "google/gemma-4-31b-it"
NOTES_MODEL = "google/gemma-4-26b-a4b-it"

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

# Who labels a claim: both labellers (calibration first, then the agreement set), or one of them.
LABELLERS = ("dino", "daris")
CALIBRATION_CLAIMS = 10
BOTH_CLAIMS = 20
SHARED = ("calibration", "both")

LABELS = ("supported", "partially", "not_supported")  # from the mildest to the strictest
CLAIM_COLUMNS = (
    "claim_id",
    "assigned_to",
    "book",
    "language",
    "section",
    "chapter_position",
    "chapter_title",
    "claim",
)
PASSAGE_COLUMNS = tuple(
    f"passage_{n}_{part}" for n in range(1, PASSAGES + 1) for part in ("chapter", "text")
)
# label and note right after the claim, so the labeller does not scroll past the passages.
COLUMNS = (*CLAIM_COLUMNS, "label", "note", *PASSAGE_COLUMNS)
CSV_COLUMNS = (*CLAIM_COLUMNS, *PASSAGE_COLUMNS)
LABELS_COLUMNS = (
    *CLAIM_COLUMNS,
    *(f"label_{labeller}" for labeller in LABELLERS),
    "label_final",
    *(f"note_{labeller}" for labeller in LABELLERS),
)


def instructions(labeller: str) -> tuple[str, ...]:
    other = next(name for name in LABELLERS if name != labeller)
    return (
        f"Faithfulness evaluation of the 5-minute summaries (FR-016): claims for {labeller}",
        "",
        "Every row of the sheet 'claims' is one sentence of a summary. Check it against the BOOK,",
        "not against the chapter notes, and write one label in the column 'label':",
        "",
        "supported - everything the claim says is in the book.",
        "partially - the claim is right, but with a wrong detail or an exaggeration.",
        "not_supported - the claim is not in the book, or the book says the opposite.",
        "",
        "Judge only the content, not the language or the style (also for the Montenegrin",
        "summaries). A claim that only names the book or the author ('Machiavelli writes about",
        "princes') is supported when that is true. Write in 'note' why a claim is partially or",
        "not supported.",
        "",
        "The column assigned_to says who labels the claim:",
        f"calibration ({CALIBRATION_CLAIMS}) - first, by both of you. Then compare the labels with "
        f"{other} and agree on how to read the three labels; change yours if you agree.",
        f"both ({BOTH_CLAIMS}) - by both of you, alone: they measure the agreement. Do not compare "
        "them before both files are done.",
        f"{labeller} - only by you.",
        f"Do not open claims_{other}.xlsx until both of you are done.",
        "",
        "The columns passage_1..3 hold the start of the three passages of the book most similar to",
        "the claim (bge-m3), as help. They are not proof: when they do not settle the claim, open",
        "the chapter in the reader of the application (chapter_position) or search the book.",
        "",
        "When both files are labelled: python scripts/pipeline_faithfulness.py merge. It writes",
        "labels.csv with both labels and label_final, which is empty where you disagree: check",
        "those together, write label_final by hand (save as CSV UTF-8), then run score.",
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
    assigned_to: str = ""  # calibration | both | dino | daris
    passages: tuple[tuple[str, str], ...] = field(default=())  # (chapter, start of the text)


# ---------------------------------------------------------------- claims, sample, division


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


def assign_claims(sample: list[Claim], *, seed: int = SEED) -> list[Claim]:
    """The sample, in its order, with assigned_to set. The claims of every (book, language) are
    shuffled (random.Random(seed)) and dealt in turn from every group, so every share mixes the
    books and languages: the first CALIBRATION_CLAIMS are for calibration, the next BOTH_CLAIMS
    are labelled by both, and each of the rest goes to one labeller, alternating from turn to
    turn within every group, so both labellers get every book and language (60 each for 150)."""
    rng = random.Random(seed)
    groups: dict[tuple[str, str], list[Claim]] = {}
    for claim in sample:
        groups.setdefault((claim.book, claim.language), []).append(claim)
    for claims in groups.values():
        rng.shuffle(claims)
    longest = max((len(claims) for claims in groups.values()), default=0)
    # (turn, number of the group, claim), one claim of every group per turn.
    dealt = [
        (turn, group, claims[turn])
        for turn in range(longest)
        for group, claims in enumerate(groups.values())
        if turn < len(claims)
    ]
    roles: dict[str, str] = {}
    for index, (turn, group, claim) in enumerate(dealt):
        if index < CALIBRATION_CLAIMS:
            roles[claim.claim_id] = "calibration"
        elif index < CALIBRATION_CLAIMS + BOTH_CLAIMS:
            roles[claim.claim_id] = "both"
        else:
            roles[claim.claim_id] = LABELLERS[(turn + group) % 2]
    return [replace(claim, assigned_to=roles[claim.claim_id]) for claim in sample]


def claims_for(labeller: str, claims: list[Claim]) -> list[Claim]:
    """The claims one labeller labels: the calibration claims first, then the others in the
    order of the sample."""
    calibration = [c for c in claims if c.assigned_to == "calibration"]
    rest = [c for c in claims if c.assigned_to in ("both", labeller)]
    return calibration + rest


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
        """Log in, or register the account (one attempt) when the login is refused."""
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
        """The ready demo book of every title (case ignored); an error when one is missing or
        not ready."""
        books = [b for b in self.request("GET", "/books").json()["books"] if b["is_demo"]]
        found: dict[str, dict[str, Any]] = {}
        problems: list[str] = []
        for title in titles:
            matches = [b for b in books if b["title"].casefold() == title.casefold()]
            if not matches:
                problems.append(f"'{title}' is not in the demo library")
            elif matches[0]["status"] != "ready":
                problems.append(f"'{title}' is {matches[0]['status']}, not ready")
            else:
                found[title] = matches[0]
        if problems:
            available = ", ".join(sorted({f"{b['title']} ({b['status']})" for b in books}))
            raise EvalError(
                "; ".join(problems) + f". The demo library has: {available or 'nothing'}"
            )
        return found

    def ready_summaries(
        self, books: dict[str, dict[str, Any]]
    ) -> dict[tuple[str, str], dict[str, Any]]:
        """The ready 5-minute summary of every book and language, read with GET only. An error
        that lists every missing one: nothing is generated here."""
        found: dict[tuple[str, str], dict[str, Any]] = {}
        missing: list[str] = []
        for title, book in books.items():
            for language in LANGUAGES:
                params = {"length": LENGTH, "language": language}
                response = self._client.get(f"/books/{book['id']}/summaries", params=params)
                if response.status_code == 404:
                    missing.append(f"{title} {LENGTH} {language} (none)")
                    continue
                if response.status_code != 200:
                    raise EvalError(
                        f"GET summary {title} {language}: {response.status_code} "
                        f"{response.text[:300]}"
                    )
                summary = response.json()
                if summary["status"] != "ready":
                    missing.append(f"{title} {LENGTH} {language} ({summary['status']})")
                else:
                    found[(title, language)] = summary
        if missing:
            raise EvalError("summaries are missing, nothing was generated: " + ", ".join(missing))
        return found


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
    with_passages: dict[str, Claim] = {}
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
            with_passages[claim.claim_id] = replace(claim, passages=passages)
    return [with_passages[c.claim_id] for c in claims]


# ---------------------------------------------------------------- files


def _claim_values(claim: Claim) -> dict[str, Any]:
    passages = [part for passage in claim.passages for part in passage]
    passages += [""] * (2 * PASSAGES - len(passages))
    return {
        "claim_id": claim.claim_id,
        "assigned_to": claim.assigned_to,
        "book": claim.book,
        "language": claim.language,
        "section": claim.section,
        "chapter_position": claim.chapter_position,
        "chapter_title": claim.chapter_title,
        "claim": claim.claim,
        "label": None,
        "note": None,
        **dict(zip(PASSAGE_COLUMNS, passages, strict=True)),
    }


def write_claims_xlsx(path: Path, claims: list[Claim], labeller: str) -> None:
    """The claims of one labeller (claims_for()), with empty label and note columns."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "claims"
    sheet.append(list(COLUMNS))
    for claim in claims_for(labeller, claims):
        values = _claim_values(claim)
        sheet.append([values[name] or None for name in COLUMNS])
    last_row = max(sheet.max_row, 2)
    label_column = get_column_letter(COLUMNS.index("label") + 1)
    validation = DataValidation(
        type="list", formula1=f'"{",".join(LABELS)}"', allow_blank=True, showDropDown=False
    )
    validation.error = f"Choose one of: {', '.join(LABELS)}"
    validation.add(f"{label_column}2:{label_column}{last_row}")
    sheet.add_data_validation(validation)

    widths = {"claim_id": 22, "assigned_to": 12, "book": 18, "section": 10, "chapter_title": 28}
    widths |= {"claim": 70, "label": 15, "note": 30, "language": 9, "chapter_position": 9}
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

    guide = workbook.create_sheet("instructions")
    guide.column_dimensions["A"].width = 100
    for line in instructions(labeller):
        guide.append([line])
    guide["A1"].font = Font(bold=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def write_claims_csv(path: Path, claims: list[Claim]) -> None:
    """All claims and who labels them. UTF-8 with a BOM, so Excel shows č, ć, š, ž, đ."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for claim in claims:
            writer.writerow(_claim_values(claim))


def summary_markdown(book: str, language: str, summary: dict[str, Any]) -> str:
    lines = [
        f"# {book}: {LENGTH} summary ({language})",
        "",
        f"Summary {summary['id']}, {summary['word_count']} words. Generated by bookcrunch.ai; the",
        "claims of the faithfulness evaluation (FR-016) are the sentences of this text.",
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


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")  # LF also on Windows


# ---------------------------------------------------------------- score


def normalise_label(value: Any) -> str:
    """A label as typed, in the form of LABELS ("Not supported" -> "not_supported"); "" if
    empty."""
    label = str(value or "").strip().lower().replace(" ", "_")
    return {"partially_supported": "partially"}.get(label, label)


def read_labels(path: Path) -> list[dict[str, Any]]:
    """The rows of the sheet "claims" as dicts by column name, labels normalised. An error lists
    the claim_ids with an empty or unknown label; only a calibration claim may stay empty (it is
    decided at the joint session)."""
    from openpyxl import load_workbook

    sheet = load_workbook(path, read_only=True, data_only=True)["claims"]
    rows = sheet.iter_rows(values_only=True)
    header = [str(name) if name is not None else "" for name in next(rows)]
    missing = [name for name in (*CLAIM_COLUMNS, "label", "note") if name not in header]
    if missing:
        raise EvalError(f"{path.name}: the sheet 'claims' has no column {', '.join(missing)}")
    records: list[dict[str, Any]] = []
    empty: list[str] = []
    unknown: list[str] = []
    for values in rows:
        record = dict(zip(header, values, strict=False))
        if not record.get("claim_id"):
            continue  # an empty row at the end
        label = normalise_label(record.get("label"))
        if not label:
            if record.get("assigned_to") != "calibration":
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
        raise EvalError(f"{path.name}: " + "; ".join(problems))
    return records


def merge_labels(labelled: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """One row of labels.csv per claim, by claim_id: label_<labeller> and note_<labeller> of
    every labeller who labelled it, and label_final: the label when one labeller labelled the
    claim or both gave the same one, empty when they disagree and for every calibration claim.
    The empty ones are written by hand after the joint check."""
    by_claim: dict[str, dict[str, dict[str, Any]]] = {}
    for labeller, records in labelled.items():
        for record in records:
            by_claim.setdefault(str(record["claim_id"]), {})[labeller] = record
    rows: list[dict[str, Any]] = []
    problems: list[str] = []
    for claim_id, records in sorted(by_claim.items()):
        first = next(iter(records.values()))
        if first["assigned_to"] in SHARED and len(records) != len(labelled):
            problems.append(f"{claim_id} ({first['assigned_to']}) is only in one file")
            continue
        labels = {record["label"] for record in records.values()}
        row = {name: first.get(name) for name in CLAIM_COLUMNS}
        for labeller in LABELLERS:
            record = records.get(labeller, {})
            row[f"label_{labeller}"] = record.get("label", "")
            row[f"note_{labeller}"] = record.get("note") or ""
        decided = len(labels) == 1 and first["assigned_to"] != "calibration"
        row["label_final"] = labels.pop() if decided else ""
        rows.append(row)
    if problems:
        raise EvalError("; ".join(problems))
    return rows


def write_labels_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """labels.csv, UTF-8 with a BOM, so Excel shows č, ć, š, ž, đ."""
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=LABELS_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def read_labels_csv(path: Path) -> list[dict[str, Any]]:
    """The rows of labels.csv, labels normalised. Excel may save it with ";" between the
    columns; it must be saved as "CSV UTF-8". An error lists the claim_ids without a valid
    label_final."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise EvalError(f'{path.name} is not UTF-8: save it in Excel as "CSV UTF-8"') from error
    header = text.split("\n", 1)[0]
    delimiter = ";" if header.count(";") > header.count(",") else ","
    rows = [row for row in csv.DictReader(text.splitlines(), delimiter=delimiter)]
    missing = [name for name in LABELS_COLUMNS if rows and name not in rows[0]]
    if missing or not rows:
        raise EvalError(f"{path.name}: no rows, or no column {', '.join(missing)}")
    empty: list[str] = []
    unknown: list[str] = []
    for row in rows:
        for name in (*(f"label_{labeller}" for labeller in LABELLERS), "label_final"):
            row[name] = normalise_label(row[name])
        if not row["label_final"]:
            empty.append(row["claim_id"])
        elif row["label_final"] not in LABELS:
            unknown.append(f"{row['claim_id']} ({row['label_final']!r})")
    problems = []
    if empty:
        problems.append(f"{len(empty)} claims have no label_final: {', '.join(empty)}")
    if unknown:
        problems.append(f"unknown label_final ({', '.join(LABELS)}): {', '.join(unknown)}")
    if problems:
        raise EvalError(f"{path.name}: " + "; ".join(problems))
    return rows


def stricter_label(row: dict[str, Any]) -> str:
    """The stricter of the labellers' labels of a claim (its only label if one labelled it;
    label_final if nobody did, as for calibration claims decided together)."""
    labels = [row[f"label_{labeller}"] for labeller in LABELLERS if row[f"label_{labeller}"]]
    return max(labels, key=LABELS.index) if labels else row["label_final"]


def cohen_kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Agreement of two labellers beyond chance; None when it is undefined (no pairs, or both
    used one and the same label for everything)."""
    if not pairs:
        return None
    observed = sum(a == b for a, b in pairs) / len(pairs)
    expected = sum(
        (sum(a == label for a, _ in pairs) / len(pairs))
        * (sum(b == label for _, b in pairs) / len(pairs))
        for label in LABELS
    )
    return None if expected == 1 else round((observed - expected) / (1 - expected), 4)


def agreement(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Agreement of the labellers on the calibration claims and on the claims both labelled
    alone ("both": the measure of agreement; calibration was discussed). Only claims both
    labelled count: calibration claims left for the joint session give no pairs."""
    first, second = LABELLERS
    result: dict[str, Any] = {}
    for role in SHARED:
        shared = [
            row
            for row in rows
            if row["assigned_to"] == role and row[f"label_{first}"] and row[f"label_{second}"]
        ]
        pairs = [(row[f"label_{first}"], row[f"label_{second}"]) for row in shared]
        agreed = sum(a == b for a, b in pairs)
        result[role] = {
            "claims": len(shared),
            "agreed": agreed,
            "agreement": round(agreed / len(shared), 4) if shared else None,
            "cohen_kappa": cohen_kappa(pairs),
            "disagreements": [
                {
                    "claim_id": row["claim_id"],
                    "claim": row["claim"],
                    first: row[f"label_{first}"],
                    second: row[f"label_{second}"],
                }
                for row in shared
                if row[f"label_{first}"] != row[f"label_{second}"]
            ],
        }
    return result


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
    if "stricter_label" in result:
        print(line("all, stricter label", result["stricter_label"]["all"]))
    for role, row in result.get("agreement", {}).items():
        if not row["claims"]:
            continue  # calibration decided together, not labelled alone
        print(
            f"agreement on {role}: {row['agreed']}/{row['claims']}, "
            f"Cohen's kappa {row['cohen_kappa']}"
        )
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
        summaries = api.ready_summaries(books)
        print("demo books ready, all summaries ready: " + ", ".join(books))
        groups: dict[tuple[str, str], list[Claim]] = {}
        costs: dict[str, Any] = {}
        for title, book in books.items():
            chapters = api.request("GET", f"/books/{book['id']}/chapters").json()["chapters"]
            chapter_titles = {c["position"]: c["title"] for c in chapters}
            for language in LANGUAGES:
                summary = summaries[(title, language)]
                groups[(title, language)] = claims_from_summary(
                    summary, book=title, language=language, chapter_titles=chapter_titles
                )
                markdown = output / "summaries" / f"{book_slug(title)}-{language}.md"
                markdown.parent.mkdir(parents=True, exist_ok=True)
                text = summary_markdown(title, language, summary)
                markdown.write_text(text, encoding="utf-8", newline="\n")  # LF also on Windows
            usage = api.request("GET", f"/books/{book['id']}/usage").json()
            costs[title] = {"book_id": book["id"]} | usage
    finally:
        api.close()

    sample, short = sample_claims(groups, size=args.sample, seed=args.seed)
    for book, language, count in short:
        print(f"WARNING: {book} ({language}) has only {count} claims, all are taken")
    sample = assign_claims(sample, seed=args.seed)

    passages_from: str | None = None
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
            passages_from = f"{args.embedding_model} at {args.embed_base_url}"
        except Exception as error:  # noqa: BLE001 - any failure leaves the columns empty
            print(
                f"WARNING: no embeddings ({type(error).__name__}: {error}); the passage columns "
                "stay empty, use the reader of the application for the labelling"
            )

    for labeller in LABELLERS:
        write_claims_xlsx(output / f"claims_{labeller}.xlsx", sample, labeller)
    write_claims_csv(output / "claims.csv", sample)
    date = datetime.now().isoformat(timespec="seconds")
    write_json(
        output / "meta.json",
        {
            "date": date,
            "application": args.base_url,
            "account": email,
            "length": LENGTH,
            "summary_model": args.summary_model,
            "notes_model": args.notes_model,
            "models_source": "LLM_MODEL_STRONG (summaries) and LLM_MODEL_FAST (chapter notes) "
            "on Railway as docs/deploy.md gives them; the API does not return the models",
            "seed": args.seed,
            "sample_per_book_and_language": args.sample,
            "passages": passages_from,
            "division": {
                role: sum(c.assigned_to == role for c in sample) for role in (*SHARED, *LABELLERS)
            },
            "summaries": [
                {
                    "book": title,
                    "book_id": books[title]["id"],
                    "language": language,
                    "summary_id": summaries[(title, language)]["id"],
                    "word_count": summaries[(title, language)]["word_count"],
                    "claims": len(claims),
                    "sampled": sum(c.book == title and c.language == language for c in sample),
                }
                for (title, language), claims in groups.items()
            ],
        },
    )
    write_json(
        output / "cost.json",
        {
            "date": date,
            "application": args.base_url,
            "note": "GET /books/{id}/usage: all calls for the book (processing, every summary "
            "and the questions asked about it); reduce is the step of the summaries",
            "books": costs,
        },
    )

    print("\nclaims per book and language (all / sampled):")
    for (book, language), claims in groups.items():
        sampled = sum(c.book == book and c.language == language for c in sample)
        print(f"  {book} ({language}): {len(claims)} / {sampled}")
    division = {role: sum(c.assigned_to == role for c in sample) for role in (*SHARED, *LABELLERS)}
    print(f"division: {division}")
    print(f"passages filled for {sum(bool(c.passages) for c in sample)} of {len(sample)} claims")
    for title, usage in costs.items():
        steps = ", ".join(f"{s['step']} {s['cost_usd']} USD" for s in usage["steps"])
        print(f"cost {title}: {usage['total']['cost_usd']} USD ({steps})")
    print(f"\nwritten to {output}")
    return 0


def merge_command(args: argparse.Namespace) -> int:
    files = {labeller: args.claims_dir / f"claims_{labeller}.xlsx" for labeller in LABELLERS}
    path = args.claims_dir / "labels.csv"
    if path.exists() and not args.force:
        raise EvalError(f"{path} exists and may hold label_final written by hand; --force")
    rows = merge_labels({name: read_labels(file) for name, file in files.items()})
    write_labels_csv(path, rows)
    for role, row in agreement(rows).items():
        if row["claims"]:
            print(
                f"agreement on {role}: {row['agreed']}/{row['claims']}, "
                f"Cohen's kappa {row['cohen_kappa']}"
            )
    open_rows = [row["claim_id"] for row in rows if not row["label_final"]]
    print(f"written: {path} ({len(rows)} claims)")
    if open_rows:
        print(
            f"label_final is empty for {len(open_rows)} claims (calibration and disagreements); "
            f"check them together and write it by hand: {', '.join(open_rows)}"
        )
    return 0


def score_command(args: argparse.Namespace) -> int:
    rows = read_labels_csv(args.claims_dir / "labels.csv")

    def notes(row: dict[str, Any]) -> str:
        return "; ".join(
            f"{name}: {row[f'note_{name}']}" for name in LABELLERS if row[f"note_{name}"]
        )

    final = [row | {"label": row["label_final"], "note": notes(row)} for row in rows]
    stricter = score([row | {"label": stricter_label(row)} for row in rows])
    for group in (*stricter["by_book_and_language"], *stricter["by_language"].values()):
        group.pop("not_supported_claims")
    stricter["all"].pop("not_supported_claims")
    result = score(final) | {"stricter_label": stricter, "agreement": agreement(rows)}
    print_score(result)
    path = args.claims_dir / "results.json"
    saved = {"date": datetime.now().isoformat(timespec="seconds"), "file": "labels.csv"}
    saved["stricter_label_note"] = (
        "the same rates with the stricter of the two labels of every claim both labelled, "
        "instead of label_final: a lower bound"
    )
    write_json(path, saved | result)
    print(f"\nwritten: {path}")
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    export_parser = commands.add_parser("export", help="claims to label, summaries, meta, cost")
    export_parser.add_argument("--base-url", default=os.environ.get("BASE_URL") or DEFAULT_BASE_URL)
    export_parser.add_argument("--output-dir", type=Path, default=REPORT_DIR)
    export_parser.add_argument("--sample", type=int, default=SAMPLE_SIZE)
    export_parser.add_argument("--seed", type=int, default=SEED)
    export_parser.add_argument("--summary-model", default=SUMMARY_MODEL)
    export_parser.add_argument("--notes-model", default=NOTES_MODEL)
    export_parser.add_argument("--no-passages", action="store_true")
    export_parser.add_argument("--embed-base-url", default=None, help="default: LLM_BASE_URL")
    export_parser.add_argument(
        "--embedding-model", default="bge-m3", help="OpenRouter: baai/bge-m3"
    )
    export_parser.add_argument("--embed-timeout", type=float, default=300)

    merge_parser = commands.add_parser("merge", help="labels.csv from the two labelled files")
    merge_parser.add_argument("--claims-dir", type=Path, default=REPORT_DIR)
    merge_parser.add_argument("--force", action="store_true", help="overwrite labels.csv")

    score_parser = commands.add_parser("score", help="results.json from labels.csv")
    score_parser.add_argument("--claims-dir", type=Path, default=REPORT_DIR)
    args = parser.parse_args(argv)
    if args.command == "export" and args.embed_base_url is None:
        from app.core.config import get_settings

        args.embed_base_url = get_settings().llm_base_url
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        command = {"export": export, "merge": merge_command, "score": score_command}
        return command[args.command](args)
    except EvalError as error:
        print(f"ERROR: {error}")
        return 1


if __name__ == "__main__":
    # The Windows console is cp1252 by default: no č, ć, š, ž, đ in the Montenegrin claims.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    sys.exit(main())
