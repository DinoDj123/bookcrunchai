"""Tests of the pipeline contract itself and of its fakes.

Track A adds its own tests for the real implementations in other files of this folder and calls
the validators (validate_chunks(), validate_chapter_notes(), validate_embeddings(),
validate_answer()) on their output.
"""

import math
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from app.db import models
from app.db.models import UsageStep
from app.parsing import Chapter, ChapterKind, Paragraph, ParsedBook
from app.parsing.fake import fake_parse_book
from app.parsing.parser import parse_book
from app.pipeline import (
    DEFAULT_NOTES_BUDGET_TOKENS,
    EMBED_BATCH_SIZE,
    EMBEDDING_DIMENSIONS,
    MAX_CHUNK_WORDS,
    MAX_NOTES_WORDS,
    PARAGRAPH_SEPARATOR,
    AnswerDraft,
    ChapterForNotes,
    ChunkDraft,
    CitationDraft,
    Passage,
    PipelineContractViolation,
    estimate_tokens,
    get_answer_question,
    get_chunk_chapter,
    get_embed_texts,
    get_embedder_override,
    get_retrieve_passages,
    get_write_chapter_notes,
    needs_notes,
    validate_answer,
    validate_chapter_notes,
    validate_chunks,
    validate_embeddings,
)
from app.pipeline.fake import (
    NOT_ANSWERED,
    FakeEmbedder,
    fake_answer_question,
    fake_chunk_chapter,
    fake_embed_texts,
    fake_vector,
    fake_write_chapter_notes,
)

BOOKS = Path(__file__).parent.parent / "fixtures" / "books"
REAL_BOOKS = ["meditations.epub", "pride-and-prejudice.epub", "the-prince.pdf"]


def chapter(*texts: str, pages: list[int] | None = None) -> Chapter:
    return Chapter(
        position=3,
        title="Chapter",
        kind=ChapterKind.CHAPTER,
        paragraphs=tuple(
            Paragraph(text=text, page=pages[i] if pages else None) for i, text in enumerate(texts)
        ),
    )


def chunk(position: int, text: str, page: int | None = None) -> ChunkDraft:
    return ChunkDraft(position, text, len(text.split()), estimate_tokens(text), page)


def words(count: int, word: str = "word") -> str:
    return " ".join(f"{word}{n}" for n in range(count))


# --------------------------------------------------------------------------- helpers


def test_estimate_tokens_is_a_quarter_of_the_characters_rounded_up() -> None:
    assert estimate_tokens("") == 0
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("Twelve characters.") == 5  # 18 characters


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        (ChapterKind.CHAPTER, True),
        (ChapterKind.FRONT_MATTER, True),
        (ChapterKind.BACK_MATTER, False),
    ],
)
def test_needs_notes(kind: ChapterKind, expected: bool) -> None:
    assert needs_notes(kind) is expected


# --------------------------------------------------------------------------- validate_chunks

# Every checked rule: chunks that follow it and chunks that break it, for the same chapter.
LONG = words(MAX_CHUNK_WORDS + 1)
EPUB = chapter("One two three.", "Four five.")
PDF = chapter("One two three.", "Four five.", pages=[4, 6])

RULES = [
    pytest.param(
        EPUB,
        (chunk(1, "One two three."), chunk(2, "Four five.")),
        [chunk(1, "One two three."), chunk(2, "Four five.")],
        "must be a tuple",
        id="chunks are a tuple",
    ),
    pytest.param(
        EPUB,
        (chunk(1, "One two three." + PARAGRAPH_SEPARATOR + "Four five."),),
        (),
        "no chunks",
        id="at least one chunk",
    ),
    pytest.param(
        EPUB,
        (chunk(1, "One two three."), chunk(2, "Four five.")),
        (chunk(2, "One two three."), chunk(3, "Four five.")),
        "positions must be 1..2",
        id="positions 1..n",
    ),
    pytest.param(
        EPUB,
        (chunk(1, "One two three."), chunk(2, "Four five.")),
        (chunk(1, "One two three."), chunk(2, "Four five."), chunk(3, "")),
        "has no words",
        id="every chunk has words",
    ),
    pytest.param(
        chapter(LONG),
        (chunk(1, words(MAX_CHUNK_WORDS)), chunk(2, f"word{MAX_CHUNK_WORDS}")),
        (chunk(1, LONG),),
        f"more than {MAX_CHUNK_WORDS}",
        id="at most 500 words",
    ),
    pytest.param(
        EPUB,
        (chunk(1, "One two three."), chunk(2, "Four five.")),
        (replace(chunk(1, "One two three."), word_count=2), chunk(2, "Four five.")),
        "word_count 2, counted 3",
        id="word_count",
    ),
    pytest.param(
        EPUB,
        (chunk(1, "One two three."), chunk(2, "Four five.")),
        (replace(chunk(1, "One two three."), token_count=3), chunk(2, "Four five.")),
        "token_count is not estimate_tokens",
        id="token_count",
    ),
    pytest.param(
        EPUB,
        (chunk(1, "One two three."), chunk(2, "Four five.")),
        (chunk(1, "One two three."),),
        "differ from the chapter",
        id="no word lost",
    ),
    pytest.param(
        EPUB,
        (chunk(1, "One two three."), chunk(2, "Four five.")),
        (chunk(1, "Chapter 3: One two three."), chunk(2, "Four five.")),
        "differ from the chapter",
        id="no text added",
    ),
    pytest.param(
        EPUB,
        (chunk(1, "One two three."), chunk(2, "Four five.")),
        (chunk(1, "One two"), chunk(2, "three."), chunk(3, "Four five.")),
        "cuts a paragraph",
        id="paragraphs stay whole",
    ),
    pytest.param(
        EPUB,
        (chunk(1, "One two three." + PARAGRAPH_SEPARATOR + "Four five."),),
        (chunk(1, "One two three.\nFour five."),),
        "cuts a paragraph",
        id="paragraphs joined with a blank line",
    ),
    pytest.param(
        EPUB,
        (chunk(1, "One two three."), chunk(2, "Four five.")),
        (chunk(1, "One two three.", page=1), chunk(2, "Four five.")),
        "None for EPUB",
        id="no pages on EPUB",
    ),
    pytest.param(
        PDF,
        (chunk(1, "One two three.", page=4), chunk(2, "Four five.", page=6)),
        (chunk(1, "One two three.", page=4), chunk(2, "Four five.", page=5)),
        "the page of a paragraph",
        id="PDF page is a paragraph's page",
    ),
    pytest.param(
        PDF,
        (chunk(1, "One two three.", page=4), chunk(2, "Four five.", page=6)),
        (chunk(1, "One two three.", page=6), chunk(2, "Four five.", page=4)),
        "never decrease",
        id="PDF pages never decrease",
    ),
]


@pytest.mark.parametrize(("source", "good", "bad", "problem"), RULES)
def test_validate_chunks_rule(
    source: Chapter, good: tuple[ChunkDraft, ...], bad: tuple[ChunkDraft, ...], problem: str
) -> None:
    validate_chunks(source, good)
    with pytest.raises(PipelineContractViolation) as caught:
        validate_chunks(source, bad)
    assert problem in str(caught.value)


def test_validate_chunks_lists_all_problems() -> None:
    bad = (replace(chunk(2, "One two three.", page=1), word_count=9),)
    with pytest.raises(PipelineContractViolation) as caught:
        validate_chunks(EPUB, bad)
    assert len(caught.value.problems) == 4  # positions, word_count, lost words, page on EPUB


def test_short_chunks_are_allowed() -> None:
    """Rule 5 (few chunks under 100 words) is a guideline, not checked."""
    source = chapter(*(f"Sentence {n}." for n in range(10)))
    validate_chunks(source, tuple(chunk(n + 1, f"Sentence {n}.") for n in range(10)))


# --------------------------------------------------------------------------- validate_chapter_notes


@pytest.mark.parametrize(
    ("good", "bad", "problem"),
    [
        pytest.param("Short notes.", "  ", "empty", id="not empty"),
        pytest.param(words(MAX_NOTES_WORDS), words(MAX_NOTES_WORDS + 1), "501 words", id="max"),
    ],
)
def test_validate_chapter_notes_rule(good: str, bad: str, problem: str) -> None:
    validate_chapter_notes(good)
    with pytest.raises(PipelineContractViolation) as caught:
        validate_chapter_notes(bad)
    assert problem in str(caught.value)


# --------------------------------------------------------------------------- fakes


@pytest.fixture(params=["epub", "pdf"])
def fake_book(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch) -> ParsedBook:
    monkeypatch.setenv("FAKE_PARSER_FORMAT", request.param)
    path = tmp_path / "book"
    path.write_bytes(b"not read by the fake parser")
    return fake_parse_book(path)


@pytest.fixture(scope="module", params=REAL_BOOKS)
def real_book(request: pytest.FixtureRequest) -> ParsedBook:
    return parse_book(BOOKS / request.param)


def for_notes(source: Chapter) -> ChapterForNotes:
    chunks = fake_chunk_chapter(source)
    texts = tuple(c.text for c in chunks)
    return ChapterForNotes(source.position, source.title, source.kind, texts)


async def check_fakes(book: ParsedBook) -> None:
    for source in book.chapters:
        validate_chunks(source, fake_chunk_chapter(source))
        if needs_notes(source.kind):
            notes = await fake_write_chapter_notes(
                for_notes(source),
                language=book.language,
                llm=None,  # type: ignore[arg-type]  # the fake makes no call
                model="fake-model",
                budget_tokens=DEFAULT_NOTES_BUDGET_TOKENS,
            )
            validate_chapter_notes(notes)
            assert source.title in notes


@pytest.mark.anyio
async def test_fakes_follow_the_contract_on_the_fake_book(fake_book: ParsedBook) -> None:
    await check_fakes(fake_book)


@pytest.mark.anyio
async def test_fakes_follow_the_contract_on_real_books(real_book: ParsedBook) -> None:
    await check_fakes(real_book)


def test_fake_chunker_splits_a_long_paragraph_and_keeps_the_page() -> None:
    source = chapter(words(1200), "After.", pages=[7, 9])
    chunks = fake_chunk_chapter(source)
    assert [c.word_count for c in chunks] == [500, 500, 200, 1]
    assert [c.page_start for c in chunks] == [7, 7, 7, 9]
    validate_chunks(source, chunks)


@pytest.mark.anyio
async def test_fake_notes_wait_when_asked(monkeypatch) -> None:
    monkeypatch.setenv("FAKE_NOTES_DELAY", "0.01")
    notes = await fake_write_chapter_notes(
        ChapterForNotes(1, "Preface", ChapterKind.FRONT_MATTER, ("Some text.",)),
        language=None,
        llm=None,  # type: ignore[arg-type]
        model="fake-model",
        budget_tokens=100,
    )
    validate_chapter_notes(notes)


# --------------------------------------------------------------------------- choosing


def test_get_chunk_chapter_selects_implementation(monkeypatch) -> None:
    from app.pipeline.chunking import chunk_chapter

    monkeypatch.setenv("BOOKCRUNCH_CHUNKER", "fake")
    assert get_chunk_chapter() is fake_chunk_chapter
    monkeypatch.setenv("BOOKCRUNCH_CHUNKER", " Real ")
    assert get_chunk_chapter() is chunk_chapter
    monkeypatch.delenv("BOOKCRUNCH_CHUNKER")
    assert get_chunk_chapter() is chunk_chapter  # default
    monkeypatch.setenv("BOOKCRUNCH_CHUNKER", "something-else")
    with pytest.raises(ValueError):
        get_chunk_chapter()


def test_get_write_chapter_notes_selects_implementation(monkeypatch) -> None:
    from app.pipeline.notes import write_chapter_notes

    monkeypatch.setenv("BOOKCRUNCH_NOTES", "fake")
    assert get_write_chapter_notes() is fake_write_chapter_notes
    monkeypatch.setenv("BOOKCRUNCH_NOTES", "real")
    assert get_write_chapter_notes() is write_chapter_notes
    monkeypatch.delenv("BOOKCRUNCH_NOTES")
    assert get_write_chapter_notes() is write_chapter_notes  # default
    monkeypatch.setenv("BOOKCRUNCH_NOTES", "something-else")
    with pytest.raises(ValueError):
        get_write_chapter_notes()


# --------------------------------------------------------------------------- validate_embeddings


def unit(index: int = 0) -> tuple[float, ...]:
    return tuple(1.0 if n == index else 0.0 for n in range(EMBEDDING_DIMENSIONS))


def test_embedding_dimensions_match_the_database() -> None:
    assert EMBEDDING_DIMENSIONS == models.EMBEDDING_DIMENSIONS


@pytest.mark.parametrize(
    ("bad", "problem"),
    [
        pytest.param((unit(),), "1 vectors for 2 texts", id="one vector per text"),
        pytest.param((unit(), unit()[:-1]), "1023 dimensions", id="1024 dimensions"),
        pytest.param((unit(), (math.nan,) + unit()[1:]), "finite", id="no NaN"),
        pytest.param((unit(), (math.inf,) + unit()[1:]), "finite", id="no infinity"),
        pytest.param((unit(), ("1",) + unit()[1:]), "finite", id="numbers"),
        pytest.param((unit(), (0.0,) * EMBEDDING_DIMENSIONS), "all zero", id="not zero"),
    ],
)
def test_validate_embeddings_rule(bad: tuple, problem: str) -> None:
    validate_embeddings((unit(0), unit(1)), 2)
    with pytest.raises(PipelineContractViolation) as caught:
        validate_embeddings(bad, 2)
    assert problem in str(caught.value)


def test_validate_embeddings_accepts_no_vectors_for_no_texts() -> None:
    validate_embeddings((), 0)


def test_validate_embeddings_lists_at_most_ten_problems() -> None:
    with pytest.raises(PipelineContractViolation) as caught:
        validate_embeddings([(0.0,)] * 25, 25)
    assert len(caught.value.problems) == 11
    assert caught.value.problems[-1] == "... and 15 more"


# --------------------------------------------------------------------------- validate_answer

ID_1 = UUID("00000000-0000-0000-0000-000000000001")
ID_2 = UUID("00000000-0000-0000-0000-000000000002")


def passage(number: int, chunk_id: UUID, text: str) -> Passage:
    return Passage(number, chunk_id, 1, "Chapter 1", number, text, None, 0.1 * number)


PASSAGES = (
    passage(
        1,
        ID_1,
        "It is a truth universally acknowledged, that a single man in possession"
        + PARAGRAPH_SEPARATOR
        + "of a good fortune, must be in want of a wife.",
    ),
    passage(2, ID_2, "Mr. Bennet was among the earliest of those who waited on Mr. Bingley."),
)
QUOTE_1 = "a single man in possession of a good fortune"  # crosses the paragraph break
QUOTE_2 = "among the earliest"
ANSWER = AnswerDraft(
    answer="A rich single man is thought to need a wife [1]. Mr. Bennet visited him early [2].",
    answerable=True,
    citations=(CitationDraft(1, ID_1, QUOTE_1), CitationDraft(2, ID_2, QUOTE_2)),
    warnings=(),
)
NOT_ANSWERABLE = AnswerDraft(NOT_ANSWERED["en"], False, (), ())


def cite(position: int, chunk_id: UUID, quote: str) -> CitationDraft:
    return CitationDraft(position, chunk_id, quote)


ANSWER_RULES = [
    pytest.param(
        replace(ANSWER, answer="A [1]. B [3].", citations=(cite(1, ID_1, "a"), cite(3, ID_2, "B"))),
        "positions must be 1..2",
        id="positions 1..n",
    ),
    pytest.param(
        replace(ANSWER, answer=ANSWER.answer + " Also [3]."),
        "markers without a citation: [3]",
        id="every marker has a citation",
    ),
    pytest.param(
        replace(ANSWER, answer="A rich single man is thought to need a wife [1]."),
        "citations without a marker in the answer: [2]",
        id="every citation has a marker",
    ),
    pytest.param(
        replace(ANSWER, citations=(ANSWER.citations[0], cite(2, uuid4(), QUOTE_2))),
        "is not one of the passages",
        id="cited chunk is a passage",
    ),
    pytest.param(
        replace(ANSWER, citations=(ANSWER.citations[0], cite(2, ID_1, QUOTE_2))),
        "not in the text of its chunk",
        id="quote is in its own chunk",
    ),
    pytest.param(
        replace(ANSWER, citations=(cite(1, ID_1, "a single woman"), ANSWER.citations[1])),
        "not in the text of its chunk",
        id="quote is verbatim",
    ),
    pytest.param(
        replace(ANSWER, citations=(cite(1, ID_1, " \n "), ANSWER.citations[1])),
        "the quote is empty",
        id="quote is not empty",
    ),
    pytest.param(
        replace(ANSWER, answer="A rich man needs a wife.", citations=()),
        "needs at least one citation",
        id="answerable has a citation",
    ),
    pytest.param(
        replace(ANSWER, answerable=False),
        "must have no citations",
        id="unanswerable has no citation",
    ),
    pytest.param(replace(NOT_ANSWERABLE, answer="  "), "the answer is empty", id="answer"),
    pytest.param(replace(ANSWER, citations=list(ANSWER.citations)), "must be a tuple", id="tuple"),
]


@pytest.mark.parametrize(("bad", "problem"), ANSWER_RULES)
def test_validate_answer_rule(bad: AnswerDraft, problem: str) -> None:
    validate_answer(ANSWER, PASSAGES)
    validate_answer(NOT_ANSWERABLE, PASSAGES)
    with pytest.raises(PipelineContractViolation) as caught:
        validate_answer(bad, PASSAGES)
    assert problem in str(caught.value)


def test_validate_answer_collapses_whitespace_but_keeps_case() -> None:
    spaced = replace(ANSWER, citations=(cite(1, ID_1, "a  single\nman"), ANSWER.citations[1]))
    validate_answer(spaced, PASSAGES)
    upper = replace(ANSWER, citations=(cite(1, ID_1, "A single man"), ANSWER.citations[1]))
    with pytest.raises(PipelineContractViolation):
        validate_answer(upper, PASSAGES)


def test_validate_answer_allows_a_marker_twice_and_two_citations_of_one_chunk() -> None:
    draft = AnswerDraft(
        answer="A [1][2]. B [1].",
        answerable=True,
        citations=(cite(1, ID_1, "a single man"), cite(2, ID_1, "in want of a wife")),
        warnings=("one statement removed",),
    )
    validate_answer(draft, PASSAGES)


# --------------------------------------------------------------------------- fake embeddings


def cosine(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))  # fake vectors have length 1


@pytest.mark.anyio
async def test_fake_embedder_gives_valid_unit_vectors() -> None:
    texts = ["Mr. Darcy danced with Elizabeth.", "", "!!!", "x " * 600]
    result = await FakeEmbedder().embed(step=UsageStep.EMBED, model="fake-embed", texts=texts)
    validate_embeddings(result.vectors, len(texts))
    assert all(math.isclose(math.sqrt(cosine(v, v)), 1.0) for v in result.vectors)
    assert result.model == "fake-embed"
    assert result.input_tokens == 5 + 0 + 1 + 600  # count_words(): "!!!" is a word
    assert result.cost_usd == Decimal(0)


def test_fake_vector_is_deterministic_and_ignores_case_and_punctuation() -> None:
    assert fake_vector("Mr. Darcy danced") == fake_vector("Mr. Darcy danced")
    assert fake_vector("Mr. Darcy danced") == fake_vector("mr darcy, DANCED!")


def test_fake_vector_puts_texts_with_the_same_words_closer() -> None:
    question = fake_vector("Whom did Mr. Darcy dance with?")
    same_words = fake_vector("Mr. Darcy did dance with Elizabeth at the ball.")
    other_words = fake_vector("The prince must be feared rather than loved.")
    assert cosine(question, same_words) > cosine(question, other_words)


class CountingEmbedder(FakeEmbedder):
    def __init__(self) -> None:
        self.calls: list[int] = []  # the number of texts of every call

    async def embed(self, *, step: UsageStep, model: str, texts):  # type: ignore[override]
        self.calls.append(len(texts))
        return await super().embed(step=step, model=model, texts=texts)


@pytest.mark.anyio
async def test_fake_embed_texts_embeds_one_batch_in_one_call() -> None:
    embedder = CountingEmbedder()
    texts = [f"Text number {n}." for n in range(EMBED_BATCH_SIZE)]
    vectors = await fake_embed_texts(texts, embedder=embedder, model="m", step=UsageStep.EMBED)
    assert vectors == tuple(fake_vector(text) for text in texts)
    assert embedder.calls == [EMBED_BATCH_SIZE]


@pytest.mark.anyio
@pytest.mark.parametrize("count", [0, EMBED_BATCH_SIZE + 1])
async def test_fake_embed_texts_rejects_a_batch_of_the_wrong_size(count: int) -> None:
    embedder = CountingEmbedder()
    with pytest.raises(ValueError, match=f"got {count}"):
        await fake_embed_texts(["x"] * count, embedder=embedder, model="m", step=UsageStep.QA)
    assert embedder.calls == []


# --------------------------------------------------------------------------- fake answers


async def fake_answer(passages: tuple[Passage, ...], language: str = "en") -> AnswerDraft:
    return await fake_answer_question(
        "What is this about?",
        passages,
        language=language,
        llm=None,  # type: ignore[arg-type]  # the fake makes no call
        model="fake-model",
    )


@pytest.mark.anyio
async def test_fake_answer_cites_the_first_sentence_of_passage_1() -> None:
    draft = await fake_answer((PASSAGES[0],))
    validate_answer(draft, PASSAGES)
    assert draft.answerable
    quote = "It is a truth universally acknowledged, that a single man in possession of a good "
    quote += "fortune, must be in want of a wife."
    assert draft.citations == (cite(1, ID_1, quote),)
    assert draft.answer == f"{quote} [1]"


@pytest.mark.anyio
@pytest.mark.parametrize("language", ["en", "cnr"])
async def test_fake_answer_without_passages_is_not_answerable(language: str) -> None:
    draft = await fake_answer((), language)
    validate_answer(draft, ())
    assert draft == AnswerDraft(NOT_ANSWERED[language], False, (), ())


@pytest.mark.anyio
async def test_fake_answer_follows_the_contract_on_real_books(real_book: ParsedBook) -> None:
    for source in real_book.chapters[:5]:
        chunks = fake_chunk_chapter(source)
        passages = tuple(
            Passage(n, uuid4(), source.position, source.title, c.position, c.text, c.page_start, 0)
            for n, c in enumerate(chunks[:8], start=1)
        )
        draft = await fake_answer(passages)
        validate_answer(draft, passages)
        assert len(draft.citations[0].quote.split()) <= 40


# --------------------------------------------------------------------------- choosing (1.1)


def test_get_embedder_override_and_embed_texts_select_implementation(monkeypatch) -> None:
    from app.pipeline.embedding import embed_texts

    monkeypatch.setenv("BOOKCRUNCH_EMBEDDINGS", "fake")
    assert isinstance(get_embedder_override(), FakeEmbedder)
    assert get_embed_texts() is fake_embed_texts
    monkeypatch.setenv("BOOKCRUNCH_EMBEDDINGS", " Real ")
    assert get_embedder_override() is None
    assert get_embed_texts() is embed_texts
    monkeypatch.delenv("BOOKCRUNCH_EMBEDDINGS")
    assert get_embedder_override() is None  # default
    assert get_embed_texts() is embed_texts
    monkeypatch.setenv("BOOKCRUNCH_EMBEDDINGS", "something-else")
    with pytest.raises(ValueError):
        get_embedder_override()
    with pytest.raises(ValueError):
        get_embed_texts()


def test_get_answer_question_selects_implementation(monkeypatch) -> None:
    from app.pipeline.qa import answer_question

    monkeypatch.setenv("BOOKCRUNCH_QA", "fake")
    assert get_answer_question() is fake_answer_question
    monkeypatch.setenv("BOOKCRUNCH_QA", "real")
    assert get_answer_question() is answer_question
    monkeypatch.delenv("BOOKCRUNCH_QA")
    assert get_answer_question() is answer_question  # default
    monkeypatch.setenv("BOOKCRUNCH_QA", "something-else")
    with pytest.raises(ValueError):
        get_answer_question()


def test_get_retrieve_passages_is_always_the_real_one() -> None:
    from app.pipeline.retrieval import retrieve_passages

    assert get_retrieve_passages() is retrieve_passages
