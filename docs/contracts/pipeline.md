# Pipeline contract (chunking, chapter notes, embeddings and questions) — version 1.2

This is the agreement between the two tracks of bookcrunch.ai for the steps after parsing:

| Track | Owner | Role in the contract |
|---|---|---|
| A — parsing and LLM pipeline | Dino Đerekerac | **Producer**: implements `chunk_chapter()` and `write_chapter_notes()`; since 1.1 also `embed_texts()`, `retrieve_passages()` and `answer_question()` (sections 11–14) |
| B — platform, API, UI | Daris Velović | **Consumer**: the worker calls them after `parse_book()` and stores the result; since 1.1 also provides the `Embedder` and the questions API |

The code of the contract is `backend/app/pipeline/contract.py`. This document explains it.
If the two ever disagree, the code wins and this document must be fixed.

It grew out of Daris's draft `chunk_chapter` contract 0.1 (25.11.2026). The answers to its open
questions are in section 9.

## 1. Why a contract

- Paragraphs are **not stored** in the database: the worker keeps only `position`, `title`, `kind`
  and `word_count` of every chapter (`parse_book` contract 5.4). So chunking runs in the same job,
  right after parsing, on the `ParsedBook` still in memory.
- The chunks are then the only stored copy of the book's text. The chapter reader, the chapter
  notes, the embeddings and the citations all read the text from them. That is why section 3 asks
  that no text is lost or changed.
- Chapter notes are written from the **stored chunks**, not from `ParsedBook`: a retried job that
  skips parsing (rule 4.6) has no `ParsedBook`, only chunks.

## 2. The functions and the data

```python
from app.parsing import Chapter                        # the parse_book contract's Chapter
from app.pipeline.contract import ChunkDraft, ChapterForNotes
from app.llm.base import LLMClient

def chunk_chapter(chapter: Chapter) -> tuple[ChunkDraft, ...]: ...

async def write_chapter_notes(
    chapter: ChapterForNotes, *, language: str | None, llm: LLMClient, model: str,
    budget_tokens: int,
) -> str: ...
```

- The real implementations live in `backend/app/pipeline/chunking.py` and
  `backend/app/pipeline/notes.py`.
- The worker never imports them directly. It calls `get_chunk_chapter()` and
  `get_write_chapter_notes()` from `app.pipeline`, which pick the implementation from
  `BOOKCRUNCH_CHUNKER` and `BOOKCRUNCH_NOTES` (`fake` or `real`, default `real`), like
  `get_parse_book()`.

```
ChunkDraft                       frozen dataclass
├── position: int        1, 2, 3 ... inside the chapter
├── text: str            the chunk's paragraphs joined with "\n\n" (PARAGRAPH_SEPARATOR)
├── word_count: int      count_words(text)
├── token_count: int     estimate_tokens(text)
└── page_start: int|None 1-based PDF page where the chunk starts; None for EPUB

ChapterForNotes                  frozen dataclass
├── position: int
├── title: str
├── kind: ChapterKind
└── chunks: tuple[str]   the stored chunk texts, in order
```

`ChunkDraft` has no IDs: the worker adds `book_id` and `chapter_id` when it stores it as a
`chunks` row (specification 6.2). `embedding` stays `NULL` until the embedding step (week 3).

**Text format.** Paragraphs never contain a newline (`parse_book` rule 6), so
`text.split("\n\n")` gives the paragraphs of a chunk back, and the reader can show them as
paragraphs. A piece of a split long paragraph (rule 3) contains no `"\n\n"`.

**Token count.** `estimate_tokens(text) = ceil(len(text) / 4)`. Pure and deterministic, the same
number everywhere; only an estimate (some 20 % off, more for Montenegrin). It is used for budgets
and display, never for billing: cost comes from the token counts the API returns (`llm_usage`).
Nobody counts tokens any other way, like `count_words()` for words.

## 3. Chunking: rules for the producer (Track A)

Every rule below is checked by `validate_chunks(chapter, chunks)` unless marked *(not checked)*.

**Sizes** (FR-006)
1. The target is about **350 words** (`TARGET_CHUNK_WORDS`), the maximum **500 words**
   (`MAX_CHUNK_WORDS`), counted with `count_words`.
2. Paragraphs are grouped **in order**. A paragraph is never cut, except rule 3.
3. A paragraph longer than 500 words is split on **sentence boundaries** into pieces of at most 500
   words, and every piece is its own chunk. A single sentence longer than 500 words is split
   between words. *(how sentences are found is not checked)*
4. Every chunk has at least one word and at most 500.
5. Chunks shorter than 100 words appear only when the chapter itself is that short or when a split
   paragraph leaves a short last piece; a short last chunk is merged into the one before it if the
   result stays within 500 words. *(not checked: a guideline)*

**Nothing lost, nothing changed**
6. The words of all chunks, in order, are exactly the words of the chapter's paragraphs, in order.
   No word is dropped, repeated or changed.
7. Inside a chunk, paragraphs are joined with `"\n\n"` and nothing else. No other text is added
   (no titles, no "Chapter 3:" prefix, no "…").

**Order and pages**
8. One chapter at a time: a chunk never crosses a chapter boundary. Positions are exactly `1..n`.
9. EPUB: every `page_start` is `None`.
10. PDF: `page_start` is the page of the chunk's first paragraph (for a piece of a split paragraph,
    that paragraph's page) and never decreases through the chapter.

**Counts**
11. `word_count == count_words(text)` and `token_count == estimate_tokens(text)`.

**Behaviour** *(not checked)*
12. No database, no network, no writing files, no global state.
13. Deterministic: the same chapter always gives the same chunks. Citations stored for a chunk
    must keep pointing to the same text when a book is processed again.
14. There are no expected failures: every chapter that passed `validate_parsed_book()` can be
    chunked. Any exception is a bug.
15. Fast: Pride and Prejudice (about 126,000 words) is chunked in under 2 seconds.

A simple sentence rule is enough for the MVP: `.`, `!`, `?` or `…`, optionally followed by a closing
quote, then a space and an upper-case letter or an opening quote. Abbreviations such as "Mr. Darcy"
sometimes split a sentence; that only moves a chunk boundary and loses nothing (rule 6 still holds).

## 4. Chunking: rules for the consumer (Track B)

1. Get the function with `get_chunk_chapter()`; never import `chunking.py` or `fake.py` in worker
   code.
2. Stage `chunking` (`jobs.stage`) is committed before chunking starts, so the UI shows it.
3. Call `chunk_chapter()` for every chapter, in a thread (`asyncio.to_thread`), and
   `validate_chunks()` on every result **before** saving anything.
4. Map the outcome:

   | Outcome | `books.status` | `jobs.error_code` |
   |---|---|---|
   | Valid chunks for every chapter | stays `processing`; the next stage starts | — |
   | `PipelineContractViolation` | `failed` | `CHUNKER_CONTRACT_VIOLATION` |
   | Any other exception | `failed` | `CHUNKER_INTERNAL_ERROR` |

   Both fail the job at once: chunking is deterministic, so another try would fail the same way.
   The user sees the generic message; the error goes to the log as a bug for Track A.
5. Chapters and their chunks are stored in **one transaction**: re-parsing replaces both.
6. A retried job continues from the last completed step (specification 4.5): if the book already
   has chapters with chunks, parsing and chunking are skipped, so notes already paid for are kept.
7. `chunks.position` is the chunk's `position`; the unique index on (`chapter_id`, `position`)
   holds because rule 8 holds.

## 5. Which chapters get notes

`NOTES_KINDS = {chapter, front_matter}`; `needs_notes(kind)` says whether a chapter gets notes.
`back_matter` (notes, index, other works printed after the main text) does not: it adds cost and
little to a summary of the book. The summary step (FR-008) works from the notes that exist.

## 6. Chapter notes: rules for the producer (Track A)

FR-007. The input is a `ChapterForNotes` built from the stored chunks of one chapter whose kind is
in `NOTES_KINDS`.

1. **Language.** `language` is `books.source_language`; the notes are written in that language.
   `None` means: the same language as the text.
2. **Model and client.** `llm` is made by the worker (`make_llm_client`), so the cost limit,
   retries and `llm_usage` recording are already handled; every call uses step `map`. `model` is
   the worker's setting (`settings.llm_model_fast`); the model name is configuration, not part of
   Track A's code.
3. **Budget.** `budget_tokens` is the input budget of **one** LLM request, counted with
   `estimate_tokens()`. A chapter that does not fit is split into **sections of whole chunks**,
   each section fits the budget, each is summarised and the results are merged into one set of
   notes. The worker reads the value from its settings (`NOTES_BUDGET_TOKENS`, default
   `DEFAULT_NOTES_BUDGET_TOKENS = 6000`, which leaves room for the prompt, the answer and the error
   of the estimate in a model context of 8,192 tokens).
4. **Output.** Plain text of about 150–300 words, only information present in the text, that
   passes `validate_chapter_notes()`: not empty, at most 500 words (`MAX_NOTES_WORDS`).
5. **Invalid answers.** If the model returns notes that fail `validate_chapter_notes()`, the
   request is made once more. If the second answer fails too, `write_chapter_notes()` raises
   `LLMError(LLM_REQUEST_FAILED, ..., retryable=True)`: the model, not the code, was wrong, so a
   later try of the job may succeed.
6. **Errors.** `LLMError` from the client is passed on unchanged. Any other exception is a bug.
7. No database, no file writes, no global state; the only network access is through `llm`.

## 7. Chapter notes: rules for the consumer (Track B)

1. Get the function with `get_write_chapter_notes()`; never import `notes.py` or `fake.py` in
   worker code.
2. Stage `chapter_notes`: notes for every chapter with `needs_notes(kind)` whose `notes` are still
   `NULL`. Chapters may run in parallel; the client's semaphore limits concurrency.
3. Call `validate_chapter_notes()` on every result before saving it. Each chapter's notes are
   committed as soon as they arrive, so a retried job writes only the missing ones.
4. Map the outcome:

   | Outcome | Job |
   |---|---|
   | Valid notes | stored; the book becomes `ready` when every chapter that needs notes has them |
   | `LLMError` with `retryable=True` | tried again later (on the last try fails with `error.code`) |
   | `LLMError` with `retryable=False` (also `COST_LIMIT_EXCEEDED`) | fails at once with `error.code` |
   | `PipelineContractViolation` | fails at once, `NOTES_CONTRACT_VIOLATION` |
   | Any other exception | fails at once, `NOTES_INTERNAL_ERROR` |

   Decide by `retryable`, not by the code: `LLM_REQUEST_FAILED` from rule 6.5 is retryable.

## 8. Fakes (until the real implementations are merged)

Set `BOOKCRUNCH_CHUNKER=fake` and `BOOKCRUNCH_NOTES=fake`.

- `fake_chunk_chapter()` makes one chunk per paragraph and cuts a longer paragraph every 500 words.
  It follows every checked rule, also on the three test books, but its chunks are smaller than the
  target and it ignores sentence boundaries.
- `fake_write_chapter_notes()` returns fixed notes made from the chapter title and its first
  words. It makes **no LLM call** and costs nothing.

| Variable | Effect |
|---|---|
| `FAKE_NOTES_DELAY=1` | waits 1 second per chapter, to see the `chapter_notes` stage in the UI |

At integration the values change to `real` (the default).

### Test books

`backend/tests/pipeline/test_contract.py` chunks every chapter of the fake book and of the three
test books (`backend/tests/fixtures/books/`) with the fake and calls `validate_chunks()` on each.
Track A's tests do the same with the real chunker, and add:

| Book | Check |
|---|---|
| Pride and Prejudice (EPUB) | every `page_start` is `None`; average chunk between 250 and 450 words |
| The Prince (PDF) | `page_start` on every chunk, never decreasing; paragraphs over 500 words are split |
| Meditations (EPUB) | the long books are split into several chunks, none over 500 words |

A small hand-written chapter tests the edge cases: one short paragraph, a 1,200-word paragraph, a
600-word sentence without a full stop.

## 9. Decisions on the draft 0.1

| Question | Decision |
|---|---|
| Folder `backend/app/pipeline/` with shared `contract.py`, `__init__.py`, `fake.py`, `tests/pipeline/test_contract.py` | Yes |
| Token count | Option A, `estimate_tokens = ceil(len / 4)`. Rejected: an API token counting call per chunk (network in a pure function); a local tokenizer (different for every model) |
| `"\n\n"` between paragraphs inside a chunk | Yes |
| Rule 5 (short chunks) | A guideline, not checked |
| Input of the notes | The stored chunks (`ChapterForNotes`), plus `budget_tokens` |
| Which chapters get notes | `chapter` and `front_matter`, not `back_matter` |

## 10. Changing the contract

1. Open a pull request that changes `contract.py`, this document and `test_contract.py` together.
2. Bump `CONTRACT_VERSION` (new optional field → 1.1; anything breaking → 2.0) and add a line to the
   changelog below.
3. The other developer must approve it before merge.

## 11. Embeddings and questions: the functions and the data (1.1)

FR-010 and FR-011. Every chunk gets an embedding while the book is processed; a question is
embedded, the nearest chunks of its book are retrieved, and the model answers only from them,
citing a verbatim quote for every statement.

```python
from app.pipeline.contract import Passage, AnswerDraft, RETRIEVAL_K, DEFAULT_CONTEXT_TOKENS
from app.db.models import UsageStep
from app.llm.base import Embedder, LLMClient

async def embed_texts(
    texts: Sequence[str], *, embedder: Embedder, model: str, step: UsageStep
) -> tuple[tuple[float, ...], ...]: ...

async def retrieve_passages(
    session: AsyncSession, *, book_id: UUID, query_vector: Sequence[float], k: int = RETRIEVAL_K
) -> tuple[Passage, ...]: ...

async def answer_question(
    question: str, passages: tuple[Passage, ...], *, language: str, llm: LLMClient, model: str,
    context_tokens: int = DEFAULT_CONTEXT_TOKENS,
) -> AnswerDraft: ...
```

- The real implementations live in `backend/app/pipeline/embedding.py`, `retrieval.py` and
  `qa.py` (skeletons that raise `NotImplementedError` until their pull requests are merged).
- The worker and the API never import them directly. They use the getters from `app.pipeline`:

  | Getter | `fake` | `real` (default) | Variable |
  |---|---|---|---|
  | `get_embed_texts()` | `fake_embed_texts` | `embedding.embed_texts` | `BOOKCRUNCH_EMBEDDINGS` |
  | `get_embedder_override()` | a `FakeEmbedder` | `None`: use your own `Embedder` | `BOOKCRUNCH_EMBEDDINGS` |
  | `get_retrieve_passages()` | — (no fake, section 14) | `retrieval.retrieve_passages` | — |
  | `get_answer_question()` | `fake_answer_question` | `qa.answer_question` | `BOOKCRUNCH_QA` |

`Embedder` (a protocol) and `EmbeddingResult` are defined in **`app/llm/base.py`**, next to
`LLMClient`, by Track B; the contract imports them only for type hints (`fake.py` imports
`EmbeddingResult` from there too).

```python
class Embedder(Protocol):  # app/llm/base.py
    async def embed(self, *, step: UsageStep, model: str, texts: Sequence[str]) -> EmbeddingResult:
        """One vector per text, in the same order. Records the cost under step (llm_usage),
        raises LLMError and nothing else; retryable says whether a later try may work."""
```

```
EmbeddingResult                 frozen dataclass (app/llm/base.py)
├── vectors: tuple[tuple[float]]  one per text, in order
├── model: str
├── input_tokens: int             as the API returns them
└── cost_usd: Decimal

Passage                         frozen dataclass, one retrieved chunk
├── number: int                   1..k, the most similar first
├── chunk_id: UUID
├── chapter_position: int
├── chapter_title: str
├── chunk_position: int
├── text: str                     chunks.text
├── page_start: int|None          chunks.page_start
└── distance: float               cosine distance to the question, 0 = the same direction

CitationDraft                   frozen dataclass
├── position: int                 1..n, the marker [position] in the answer
├── chunk_id: UUID                the chunk of one of the passages
└── quote: str                    verbatim from that chunk's text

AnswerDraft                     frozen dataclass
├── answer: str                   text with markers [1], [2] ...; or why the book does not answer
├── answerable: bool              False: the book does not answer the question
├── citations: tuple[CitationDraft]
└── warnings: tuple[str]          for the log only: statements removed, passages dropped ...
```

Constants: `EMBEDDING_DIMENSIONS = 1024` (bge-m3, the size of `chunks.embedding`),
`EMBED_BATCH_SIZE = 32` (the most texts of one `embed_texts()` call), `RETRIEVAL_K = 8`,
`DEFAULT_CONTEXT_TOKENS = 8192`, `CITATION_MARKER` (the regular expression `\[(\d+)\]`).

**Markers are citation positions, not passage numbers.** Passage numbers exist only inside the
prompt; `answer_question()` turns them into citations numbered 1..n in the order of first use.
Several markers stand one after another: `[1][3]`.

### Checked rules

`validate_embeddings(vectors, expected_count)`:

1. Exactly `expected_count` vectors.
2. Every vector has `EMBEDDING_DIMENSIONS` values.
3. Every value is a finite number (no NaN, no infinity, no strings or booleans).
4. No vector is all zero: it has no direction, so its cosine distance is undefined.

At most ten problems are listed, then "… and N more".

`validate_answer(draft, passages)`:

1. `answer` is not empty.
2. `citations` is a tuple; their positions are exactly `1..n`.
3. Every marker `[n]` in `answer` has citation `n`, and every citation has at least one marker.
   A marker may appear more than once; one chunk may be cited more than once.
4. The `chunk_id` of every citation is the `chunk_id` of one of `passages`.
5. Every quote is not empty and is a **verbatim** part of its passage's text after whitespace is
   collapsed (every run of spaces and line breaks counts as one space). Case and punctuation must
   match.
6. `answerable=True` has at least one citation (TC-014); `answerable=False` has none, so no
   markers either (TC-015).

## 12. Embeddings and questions: rules for the producer (Track A)

**`embed_texts()`** (FR-010)

1. Takes **one batch** of `1..EMBED_BATCH_SIZE` texts and makes exactly one `embedder.embed()`
   call with the given `step` and `model`. The caller splits the work into batches (section 13).
   An empty batch or one over `EMBED_BATCH_SIZE` raises `ValueError` before any call: it is a bug
   of the caller, not of the model.
2. One vector per text, in the order of the texts.
3. Sends the text as it is, without a prefix or an instruction, for chunks and questions alike,
   so their vectors are comparable.
4. `LLMError` from the embedder is passed on unchanged. Any other exception (apart from the
   `ValueError` of rule 1) is a bug.
5. No database, no file writes, no global state; the only network access is through `embedder`.

**`retrieve_passages()`** (FR-011)

1. Only chunks of `book_id` whose `embedding` is not `NULL`, ordered by cosine distance to
   `query_vector` (pgvector `<=>`, the HNSW index); ties by chapter position, then chunk position,
   so the order is deterministic. At most `k`.
2. `number` is `1..m` in that order (`m < k` when the book has fewer chunks); `distance` is the
   cosine distance.
3. No distance threshold: whether the passages answer the question is decided by
   `answer_question()`.
4. **Iterative scan.** Before the query, in the same transaction:
   `SET LOCAL hnsw.iterative_scan = strict_order` (pgvector 0.8+). Without it the HNSW index looks
   at only `hnsw.ef_search` (40) nearest chunks of **all** books and filters by `book_id`
   afterwards, so a book among many others would get fewer than `k` passages, or none. If the
   server does not know the parameter (pgvector < 0.8), the function rolls back to a savepoint,
   continues without it and logs a warning.
5. Reads only: no writes and no commit on `session`; `SET LOCAL` ends with the caller's
   transaction. Database errors are passed on unchanged.

**`answer_question()`** (FR-011)

1. **Only from the passages.** Nothing that is not in them; `language` (`en` | `cnr`) is the
   language of the answer, and also of the message when the book does not answer the question.
2. **Model and client.** `llm` is made by the caller (retries and `llm_usage` already handled;
   step `qa` is outside the cost limit per book, section 13 rule 7); every call uses step `qa`. `model` is the caller's setting
   (`settings.llm_model_strong`).
3. **Size of the request.** The input budget is `context_tokens − 900` (`max_tokens` of the answer,
   `MAX_ANSWER_TOKENS`) `− 300` (margin for the error of the estimate), counted with
   `estimate_tokens()` over the whole prompt (system + user). Of it, 250 tokens
   (`RETRY_RESERVE_TOKENS`) are kept free for the problems that the second try of rule 6 appends,
   so the second request fits as well: the first prompt, passages included, is at most
   `context_tokens − 1450` (6,742 tokens for 8,192). Passages that do not fit are dropped, the least
   similar first (the last by `number`), until the prompt fits; the kept passages are still
   numbered `1..m`, and every drop adds a warning ("dropped N passages to fit the context"). If
   passage 1 alone does not fit, its text is shortened to the budget (warning) instead of failing.
   Only passages that were in the prompt can be cited.
4. **Verified citations.** The model returns its statements with the number of the passage and a
   short verbatim quote for each. Every quote is looked for in its passage, then in the other
   passages of the prompt; a quote found in another passage is accepted for that passage, with a
   warning. The comparison ignores case, runs of whitespace and the typographic form of quotation
   marks, apostrophes, dashes and ellipses, and the stored quote is the chunk's own text (whitespace
   collapsed), so it passes rules 4–5 of `validate_answer`. Since 1.2, a quote that is in no
   passage even so is shortened to its verbatim part: the longest unbroken run of whole words of
   the quote that is in one of the passages (the longest over all passages, the cited one on a
   tie), compared as above and without the punctuation between words. Words are separated by
   whitespace, ellipses and dashes, so a run never ends inside a word such as "can't" or
   "well-known". The part is accepted only if
   - it has at least 6 words and at most 2 words of the quote are left out;
   - no word left out on a side of the part is among the passage's words next to the part on that
     side, counting as many words as were left out on that side plus 3 (otherwise the model left
     out or changed a word inside the quote, as in "It is [not] true that …");
   - on a side where words of the quote are left out, the passage has no negation among its words
     next to the part, counting as many words as were left out on that side plus 1. Negations,
     compared without case: "not", "no", "never", "nor", "cannot", any word ending in "n't" (also
     with a typographic apostrophe), and for Montenegrin "ne", "ni", "nije", "nisu", "nikad",
     "nikada" (otherwise the model replaced the negation with a word of its own, as in "It's true"
     for "It is not true" or "can be trusted" for "can't be trusted").

   If the longest run fails these rules, the quote is rejected; a shorter run of another passage is
   not tried. An accepted part adds a warning ("quote shortened to its verbatim part", or "quote
   matched apart from punctuation" when no word of the quote is left out) and the chunk's own text
   is stored. One limit remains: a word at an end of the quote replaced by a word that is not a
   negation ("in 1513" for "in 1531", "right" for "wrong") is cut off, and the statement is kept as
   the model wrote it, the same limit as a verbatim quote that does not support its statement. A
   statement without a verified quote is removed, with a warning (TC-016). If nothing verified
   remains, the answer is `answerable=False`.
5. **Nothing relevant.** No passages, or the model says the passages do not answer the question:
   `answerable=False`, no citations, a short message in `language` ("The book does not appear to
   answer this question."), nothing invented. With no passages, the model is not called.
6. **Invalid answers.** If the model's JSON is invalid or has the wrong structure, the request is
   made once more. If the second answer is invalid too, `answer_question()` raises
   `LLMError(LLM_REQUEST_FAILED, ..., retryable=True)`, as for notes (rule 6.5).
7. **Errors.** `LLMError` from the client is passed on unchanged. Any other exception is a bug.
8. The result passes `validate_answer(draft, passages)`. No database, no file writes, no global
   state; the only network access is through `llm`.

Track A's tests for the real implementation (`tests/pipeline/test_qa.py`, with `FakeLLMClient`)
check, besides TC-014 to TC-016: with 8 passages of 500 words and `context_tokens=8192`, no
request has input + `max_tokens` over 8,192; with `context_tokens=32768` all 8 passages are kept;
a quote from a dropped passage is not verified.

## 13. Embeddings and questions: rules for the consumer (Track B)

**Embedding stage of `process_book`** (FR-010)

1. Get the function with `get_embed_texts()`. The embedder is `get_embedder_override()` if it is
   not `None`, otherwise Track B's own `Embedder` from `app.llm`; the model is
   `settings.embedding_model` (`EMBEDDING_MODEL`, priced in `config/prices.json`).
2. Stage `embedding` (`jobs.stage`) runs after `chunking` and before `chapter_notes`
   (specification Appendix C) and is committed before it starts.
3. **Batches, resumable.** Only chunks whose `embedding` is `NULL` are embedded, so a retried job
   skips the chunks it already paid for. The worker splits them into batches of at most
   `EMBED_BATCH_SIZE` (in order of chapter and chunk position), calls `embed_texts()` once per
   batch and commits each batch as soon as it is stored.
4. Use `step=UsageStep.EMBED`.
5. Call `validate_embeddings(vectors, len(texts))` before saving anything of a batch.
6. Map the outcome:

   | Outcome | Job |
   |---|---|
   | Valid vectors | stored; the next stage starts when no chunk of the book is without an embedding |
   | `LLMError` with `retryable=True` | tried again later (on the last try fails with `error.code`) |
   | `LLMError` with `retryable=False` (also `COST_LIMIT_EXCEEDED`) | fails at once with `error.code` |
   | `PipelineContractViolation` | fails at once, `EMBEDDING_CONTRACT_VIOLATION` |
   | Any other exception | fails at once, `EMBEDDING_INTERNAL_ERROR` |

   Decide by `retryable`, not by the code. A contract violation may come from the `Embedder` (for
   example a model with other dimensions) as well as from `embed_texts()`: the log shows which.

**Questions: `POST /api/v1/books/{id}/questions`** (FR-011, Appendix C sequence)

1. The API checks ownership, that the book is `ready`, the question (1–500 characters) and the
   language (`en` | `cnr`) before any call.
2. Embed the question with `get_embed_texts()` (a batch of one), the same embedder and model as
   the chunks, and `step=UsageStep.QA` (its cost belongs to the question).
   `validate_embeddings(vectors, 1)`.
3. `get_retrieve_passages()(session, book_id=..., query_vector=vectors[0])` with the default `k`,
   inside a transaction (the session's automatic one is enough), because the function sets
   `hnsw.iterative_scan` with `SET LOCAL`. The database needs pgvector 0.8 or newer
   (`pgvector/pgvector:pg17` has it).
4. `get_answer_question()(question, passages, language=..., llm=..., model=settings.llm_model_strong,
   context_tokens=settings.llm_context_tokens)`.
5. Call `validate_answer(draft, passages)` before saving. Store the `questions` row (`answer`,
   `answerable`, `language`) and its `citations` (`position`, `chunk_id`, `quote`) in **one
   transaction**. `warnings` go to the log only. `chapter_position`, `chapter_title` and
   `page_start` of a citation in the response come from the passage with its `chunk_id`.
6. Map the outcome; nothing is stored when the question fails:

   | Outcome | Response |
   |---|---|
   | Valid draft | 200 with the answer and its citations |
   | `LLMError` with `retryable=True` | 502 `LLM_UNAVAILABLE`: the user may ask again |
   | `LLMError` with `retryable=False` | an error with `error.code` (status chosen by Track B, specification 7.2) |
   | `PipelineContractViolation`, any other exception | 500 `INTERNAL_ERROR`; logged as a bug for Track A |

7. **Cost.** Step `qa` (the question's embedding and the answer) does **not** count towards the
   cost limit per book (`BOOK_COST_LIMIT_USD`, FR-017), but every call is still recorded in
   `llm_usage`. The protection against cost from questions is a rate limit on
   `POST /questions` per user and the credit limit on the API key.

## 14. Fakes for embeddings and questions

Set `BOOKCRUNCH_EMBEDDINGS=fake` and `BOOKCRUNCH_QA=fake`.

- `FakeEmbedder` turns a text into a bag of words: every lower-case word adds 1 to one of the 1,024
  dimensions, chosen by its SHA-256 hash, and the sum is scaled to length 1. Texts that share
  words are close, so retrieval with fake vectors finds the passages that use the question's
  words. A text without words is hashed whole, so a vector is never zero. `input_tokens` is the
  number of words, the cost is 0. Deterministic across processes.
- `fake_embed_texts()` follows the same batch rule as `embed_texts()`: 1..`EMBED_BATCH_SIZE`
  texts in one call to the embedder, `ValueError` otherwise.
- `fake_answer_question()` answers with the first sentence of passage 1 (at most 40 words), cited
  as `[1]`. Without passages it returns `answerable=False` with a fixed message in `language`. It
  makes no LLM call and ignores `context_tokens`.
- `retrieve_passages()` has no fake: it is one query on PostgreSQL with pgvector, and it works on
  fake vectors as well as on real ones.

**Do not mix vectors.** Fake vectors and the vectors of a real model cannot be compared. After
changing `BOOKCRUNCH_EMBEDDINGS` or `EMBEDDING_MODEL`, the books embedded before must be embedded
again (`embedding` set to `NULL`).

### Decisions for 1.1

| Question | Decision |
|---|---|
| Model context for answers | `answer_question()` gets `context_tokens` (default 8,192) and drops the least similar passages that do not fit, rather than sending a request that is too long for the model |
| Language of the "no answer" message | `language`, the answer language chosen by the user (specification 7.2), not the language of the question |
| An answerable answer without citations | Not allowed (TC-014): if every statement was removed, the answer is not answerable |
| A fake for retrieval | No: retrieval needs PostgreSQL, and the fake vectors make it work without an embedding service |
| Step of the question's embedding | `qa`, so the cost of a question is one step in `llm_usage`; the chunks use `embed` |
| A zero vector | Rejected by `validate_embeddings()`: pgvector's cosine distance is undefined for it |
| Where `Embedder` and `EmbeddingResult` live | `app/llm/base.py`, next to `LLMClient` (Track B): they describe a client, like `LLMClient` and `LLMResult` |
| Who splits into batches | The worker, in batches of `EMBED_BATCH_SIZE = 32`, committing each: a retried job loses at most one batch. `embed_texts()` embeds one batch |
| Cost of questions | Step `qa` is outside the cost limit per book (a question must not fail because the book was expensive to process); a rate limit per user and the key's credit limit protect it instead |
| Retrieval of one book with HNSW | `SET LOCAL hnsw.iterative_scan = strict_order`, so filtering by `book_id` still gives `k` passages in exact order |

## Changelog

| Version | Date | Change |
|---|---|---|
| 1.0 | 28.11.2026 | First version, from Daris Velović's draft 0.1 (25.11.2026) with the decisions of section 9; adds `NOTES_KINDS` / `needs_notes`, `budget_tokens` and the rule for invalid notes |
| 1.1 | 02.12.2026 | Embeddings and questions (FR-010, FR-011), sections 11–14: `Passage`, `CitationDraft`, `AnswerDraft` (`Embedder` and `EmbeddingResult` in `app/llm/base.py`), `EMBED_BATCH_SIZE`, `embed_texts()` for one batch, `retrieve_passages()` with the iterative scan, `answer_question()` with `context_tokens`, `validate_embeddings()`, `validate_answer()`, their fakes and getters (`BOOKCRUNCH_EMBEDDINGS`, `BOOKCRUNCH_QA`). Nothing of 1.0 changes |
| 1.1 | 07.12.2026 | Clarifications, no change of behaviour (Dino Đerekerac): section 12 rule 3 states the 250-token reserve for the second try that `qa.py` keeps, so the first prompt is at most `context_tokens − 1450`; section 11 no longer mentions the temporary copy of `EmbeddingResult` in `fake.py` (imported from `app/llm/base.py` since PR #55) |
| 1.2 | 08.12.2026, completed 14.12.2026 | Change of behaviour of `answer_question()` (Dino Đerekerac, PR #57), section 12 rule 4: a quote that is not in the passages even after the normalisation, which removed its statement under 1.1, is shortened to its longest verbatim part over all passages if that has at least 6 words, at most 2 words of the quote are left out, none of them is in the passage next to the part and the passage has no negation next to the part on a side where words are left out; otherwise the quote is rejected. With a warning, and the chunk's own text is stored. Rule 4 now also states the normalisation, that a quote may be found in another passage, and the limit that remains (a word at an end replaced by one that is not a negation is cut off). The interface, `validate_answer()` and `test_contract.py` do not change |
