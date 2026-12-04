"""retrieve_passages() (FR-011) on a real PostgreSQL database with pgvector 0.8+.

Needs TEST_DATABASE_URL (see tests/conftest.py); every test runs in a transaction that is rolled
back. The vectors come from FakeEmbedder (a bag of words), so a question with the words of a chunk
is near that chunk.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Book, Chapter, Chunk, UsageStep, User
from app.parsing.parser import parse_book
from app.pipeline import retrieval
from app.pipeline.chunking import chunk_chapter
from app.pipeline.contract import EMBED_BATCH_SIZE, EMBEDDING_DIMENSIONS, RETRIEVAL_K
from app.pipeline.embedding import embed_texts
from app.pipeline.fake import FakeEmbedder, fake_vector
from app.pipeline.retrieval import retrieve_passages

pytestmark = pytest.mark.anyio

BOOKS = Path(__file__).resolve().parents[1] / "fixtures" / "books"

QUESTION = "how should a prince keep faith with his allies"
ANIMALS = [
    "the fox recognises traps and the lion frightens wolves",
    "a merchant counts his ships in the harbour at dawn",
    "rivers flood the valley every spring after the snow melts",
    "the painter mixes colours for a portrait of the duke",
    "soldiers march through the mountains in heavy rain",
]


# --------------------------------------------------------------------------- rows


async def save_user(session: AsyncSession) -> User:
    user = User(id=uuid.uuid4(), email=f"{uuid.uuid4().hex}@example.com", password_hash="hash")
    session.add(user)
    await session.flush()
    return user


async def save_book(
    session: AsyncSession,
    chapters: Sequence[Sequence[str]],
    *,
    owner: User | None = None,
    embedded: bool = True,
) -> list[list[Chunk]]:
    """A book whose chapter i (1, 2 ...) has the chunks of chapters[i - 1], with the vector of
    FakeEmbedder or, when embedded is False, without one. Returns the chunks by chapter."""
    owner = owner or await save_user(session)
    book_id = uuid.uuid4()
    session.add(
        Book(
            id=book_id,
            owner_id=owner.id,
            title="book",
            file_format="pdf",
            file_sha256=sha256(book_id.bytes).hexdigest(),
            file_path=f"{book_id}.pdf",
            file_size_bytes=1,
            status="ready",
        )
    )
    await session.flush()
    saved: list[list[Chunk]] = []
    for position, texts in enumerate(chapters, start=1):
        chapter = Chapter(
            id=uuid.uuid4(),
            book_id=book_id,
            position=position,
            title=f"Chapter {position}",
            kind="chapter",
            word_count=1,
        )
        session.add(chapter)
        await session.flush()
        chunks = [
            Chunk(
                id=uuid.uuid4(),
                book_id=book_id,
                chapter_id=chapter.id,
                position=index,
                text=chunk_text,
                token_count=1,
                page_start=10 * position + index,
                embedding=list(fake_vector(chunk_text)) if embedded else None,
            )
            for index, chunk_text in enumerate(texts, start=1)
        ]
        session.add_all(chunks)
        await session.flush()
        saved.append(chunks)
    return saved


def book_id_of(chunks: list[list[Chunk]]) -> uuid.UUID:
    return chunks[0][0].book_id


@pytest.fixture
def logged_warnings(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What retrieval logs as warnings. Recorded here and not with caplog: the migrations of the
    test database configure logging from alembic.ini, which switches the loggers that already
    exist off."""
    logged: list[str] = []
    monkeypatch.setattr(
        retrieval.logger, "warning", lambda message, *args: logged.append(message % args)
    )
    return logged


# --------------------------------------------------------------------------- tests


async def test_a_question_with_the_words_of_a_chunk_returns_that_chunk_first(
    session: AsyncSession,
) -> None:
    chunks = await save_book(session, [ANIMALS[:3], [ANIMALS[3], QUESTION, ANIMALS[4]]])

    passages = await retrieve_passages(
        session, book_id=book_id_of(chunks), query_vector=fake_vector("keep faith with allies")
    )

    first = passages[0]
    target = chunks[1][1]
    assert (first.number, first.chunk_id) == (1, target.id)
    assert (first.chapter_position, first.chapter_title) == (2, "Chapter 2")
    assert (first.chunk_position, first.text, first.page_start) == (2, QUESTION, 22)
    assert [passage.number for passage in passages] == [1, 2, 3, 4, 5, 6]
    distances = [passage.distance for passage in passages]
    assert distances == sorted(distances)
    assert distances[0] < distances[1]


async def test_the_distance_is_the_cosine_distance_rounded_to_four_decimals(
    session: AsyncSession,
) -> None:
    chunks = await save_book(session, [[QUESTION, ANIMALS[0]]])

    passages = await retrieve_passages(
        session, book_id=book_id_of(chunks), query_vector=fake_vector(QUESTION)
    )

    assert passages[0].distance == 0.0
    pairs = zip(fake_vector(QUESTION), fake_vector(ANIMALS[0]), strict=True)
    expected = 1 - sum(a * b for a, b in pairs)
    assert passages[1].distance == round(expected, 4)


async def test_only_chunks_of_the_book_are_returned(session: AsyncSession) -> None:
    owner = await save_user(session)
    other = await save_book(session, [[QUESTION, *ANIMALS]], owner=owner)
    chunks = await save_book(session, [ANIMALS[:2]], owner=owner)

    passages = await retrieve_passages(
        session, book_id=book_id_of(chunks), query_vector=fake_vector(QUESTION)
    )

    assert {passage.chunk_id for passage in passages} == {chunk.id for chunk in chunks[0]}
    assert not {passage.chunk_id for passage in passages} & {chunk.id for chunk in other[0]}


async def test_chunks_without_an_embedding_are_not_returned(session: AsyncSession) -> None:
    chunks = await save_book(session, [[QUESTION, *ANIMALS[:3]]])
    without = chunks[0][0]
    without.embedding = None
    await session.flush()

    passages = await retrieve_passages(
        session, book_id=book_id_of(chunks), query_vector=fake_vector(QUESTION)
    )

    assert len(passages) == 3
    assert without.id not in {passage.chunk_id for passage in passages}


async def test_a_book_without_embeddings_has_no_passages(session: AsyncSession) -> None:
    chunks = await save_book(session, [ANIMALS], embedded=False)
    passages = await retrieve_passages(
        session, book_id=book_id_of(chunks), query_vector=fake_vector(QUESTION)
    )
    assert passages == ()


async def test_k_limits_the_number_of_passages(session: AsyncSession) -> None:
    texts = [f"{QUESTION} {word}" for word in ("one", "two", "three", "four", "five")]
    chunks = await save_book(session, [texts, [f"{animal} {QUESTION}" for animal in ANIMALS]])
    book_id = book_id_of(chunks)

    three = await retrieve_passages(
        session, book_id=book_id, query_vector=fake_vector(QUESTION), k=3
    )
    default = await retrieve_passages(session, book_id=book_id, query_vector=fake_vector(QUESTION))

    assert [passage.number for passage in three] == [1, 2, 3]
    assert len(default) == RETRIEVAL_K
    assert default[:3] == three


async def test_the_same_question_gives_the_same_order_and_ties_follow_the_book(
    session: AsyncSession,
) -> None:
    # The same text three times: the same vector, so the same distance. Ties are ordered by
    # chapter position, then chunk position.
    chunks = await save_book(
        session, [[ANIMALS[0], QUESTION], [QUESTION, ANIMALS[1]], [QUESTION, ANIMALS[2]]]
    )
    book_id = book_id_of(chunks)

    first = await retrieve_passages(session, book_id=book_id, query_vector=fake_vector(QUESTION))
    second = await retrieve_passages(session, book_id=book_id, query_vector=fake_vector(QUESTION))

    assert first == second
    assert [passage.chunk_id for passage in first[:3]] == [
        chunks[0][1].id,
        chunks[1][0].id,
        chunks[2][0].id,
    ]


async def test_the_query_vector_does_not_need_length_one(session: AsyncSession) -> None:
    chunks = await save_book(session, [[QUESTION, *ANIMALS]])
    book_id = book_id_of(chunks)
    unit = await retrieve_passages(session, book_id=book_id, query_vector=fake_vector(QUESTION))
    longer = [value * 40 for value in fake_vector(QUESTION)]

    assert await retrieve_passages(session, book_id=book_id, query_vector=longer) == unit


async def test_a_book_among_many_others_still_gets_k_passages(
    session: AsyncSession, logged_warnings: list[str]
) -> None:
    """The case for hnsw.iterative_scan: 200 chunks of another book are nearer to the question
    than any chunk of the book asked about."""
    owner = await save_user(session)
    await save_book(session, [[f"{QUESTION} variant {index}" for index in range(200)]], owner=owner)
    target = await save_book(
        session, [[f"{animal} {index}" for animal in ANIMALS for index in range(2)]], owner=owner
    )
    # Small tables are sorted without the HNSW index, which is always exact. This makes the
    # planner use the index, as it would with the chunks of many books.
    await session.execute(text("SET LOCAL enable_sort = off"))

    passages = await retrieve_passages(
        session, book_id=book_id_of(target), query_vector=fake_vector(QUESTION)
    )

    assert len(passages) == RETRIEVAL_K
    assert {passage.chunk_id for passage in passages} <= {chunk.id for chunk in target[0]}
    assert await session.scalar(text("SHOW hnsw.iterative_scan")) == "strict_order"
    assert logged_warnings == []


async def test_without_the_iterative_scan_it_logs_a_warning_and_still_answers(
    session: AsyncSession, logged_warnings: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A server that does not know the parameter (pgvector < 0.8), simulated with an unknown name
    under the reserved hnsw prefix: the savepoint keeps the transaction usable. The same data as
    above then gets fewer passages, which shows that the test above really uses the index."""
    owner = await save_user(session)
    await save_book(session, [[f"{QUESTION} variant {index}" for index in range(200)]], owner=owner)
    target = await save_book(
        session, [[f"{animal} {index}" for animal in ANIMALS for index in range(2)]], owner=owner
    )
    await session.execute(text("SET LOCAL enable_sort = off"))
    monkeypatch.setattr(
        retrieval, "ITERATIVE_SCAN", "SET LOCAL hnsw.no_such_parameter = strict_order"
    )

    passages = await retrieve_passages(
        session, book_id=book_id_of(target), query_vector=fake_vector(QUESTION)
    )

    assert len(passages) < RETRIEVAL_K
    assert len(logged_warnings) == 1
    assert "hnsw.iterative_scan" in logged_warnings[0]
    assert "hnsw.no_such_parameter" in logged_warnings[0]  # the server's own message


async def test_other_database_errors_are_passed_on(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    chunks = await save_book(session, [[QUESTION]])
    monkeypatch.setattr(retrieval, "ITERATIVE_SCAN", "SET LOCAL hnsw.iterative_scan = bogus")
    with pytest.raises(DBAPIError, match="invalid value for parameter"):
        await retrieve_passages(
            session, book_id=book_id_of(chunks), query_vector=fake_vector(QUESTION)
        )


async def test_nothing_is_written(session: AsyncSession) -> None:
    chunks = await save_book(session, [[QUESTION, *ANIMALS]])
    await retrieve_passages(session, book_id=book_id_of(chunks), query_vector=fake_vector(QUESTION))
    assert not session.new and not session.dirty and not session.deleted


ZERO = [0.0] * EMBEDDING_DIMENSIONS


@pytest.mark.parametrize(
    ("query_vector", "k", "message"),
    [
        (ZERO[:-1] + [1.0] + [1.0], RETRIEVAL_K, f"{EMBEDDING_DIMENSIONS + 1} dimensions"),
        ([1.0] * 3, RETRIEVAL_K, "3 dimensions"),
        ([math.nan] + ZERO[1:], RETRIEVAL_K, "not all values are finite numbers"),
        ([math.inf] + ZERO[1:], RETRIEVAL_K, "not all values are finite numbers"),
        (ZERO, RETRIEVAL_K, "all zero"),
        (list(fake_vector(QUESTION)), 0, "k must be at least 1"),
    ],
    ids=["too long", "too short", "nan", "infinity", "zero", "k zero"],
)
async def test_a_bad_query_raises_value_error_before_the_database(
    session: AsyncSession, query_vector: list[float], k: int, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        await retrieve_passages(session, book_id=uuid.uuid4(), query_vector=query_vector, k=k)


# --------------------------------------------------------------------------- a real book


async def test_the_prince_questions_about_chapter_xviii_find_it(session: AsyncSession) -> None:
    """The real parser and chunker on The Prince, FakeEmbedder in batches of EMBED_BATCH_SIZE.

    Chapter XVIII is "Concerning the way in which princes should keep faith". FakeEmbedder is a
    bag of words without weights, so a word that is everywhere in the book counts as much as a rare
    one: for "keep faith" the chapter is only 34th ("keep" is common), for "faith" alone, from the
    same title, it is first and second. What a real model finds is shown by
    scripts/pipeline_embed_try.py.
    """
    book = parse_book(BOOKS / "the-prince.pdf")
    chapters = [(chapter, chunk_chapter(chapter)) for chapter in book.chapters]
    texts = [draft.text for _, drafts in chapters for draft in drafts]
    embedder = FakeEmbedder()
    vectors: list[tuple[float, ...]] = []
    for start in range(0, len(texts), EMBED_BATCH_SIZE):
        batch = texts[start : start + EMBED_BATCH_SIZE]
        vectors += await embed_texts(batch, embedder=embedder, model="fake", step=UsageStep.EMBED)

    owner = await save_user(session)
    book_id = uuid.uuid4()
    session.add(
        Book(
            id=book_id,
            owner_id=owner.id,
            title=book.title,
            file_format="pdf",
            file_sha256=sha256(book_id.bytes).hexdigest(),
            file_path="the-prince.pdf",
            file_size_bytes=1,
            status="ready",
        )
    )
    await session.flush()
    rows: list[Chapter | Chunk] = []
    next_vector = iter(vectors)
    for chapter, drafts in chapters:
        chapter_id = uuid.uuid4()
        rows.append(
            Chapter(
                id=chapter_id,
                book_id=book_id,
                position=chapter.position,
                title=chapter.title,
                kind=chapter.kind,
                word_count=chapter.word_count,
            )
        )
        rows += [
            Chunk(
                book_id=book_id,
                chapter_id=chapter_id,
                position=draft.position,
                text=draft.text,
                token_count=draft.token_count,
                page_start=draft.page_start,
                embedding=list(next(next_vector)),
            )
            for draft in drafts
        ]
    session.add_all([row for row in rows if isinstance(row, Chapter)])
    await session.flush()
    session.add_all([row for row in rows if isinstance(row, Chunk)])
    await session.flush()

    async def nearest(question: str) -> tuple[str, ...]:
        (vector,) = await embed_texts(
            [question], embedder=embedder, model="fake", step=UsageStep.QA
        )
        passages = await retrieve_passages(session, book_id=book_id, query_vector=vector)
        assert len(passages) == RETRIEVAL_K
        assert all(passage.page_start is not None for passage in passages)
        return tuple(passage.chapter_title for passage in passages)

    xviii = "CHAPTER XVIII. CONCERNING THE WAY IN WHICH PRINCES SHOULD KEEP FAITH"
    assert xviii in (await nearest("faith"))[:3]
    assert (await nearest("a prince must know how to be a fox and a lion"))[0] == xviii
