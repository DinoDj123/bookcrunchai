"""Questions through the API (FR-011, TC-014, TC-015; pipeline contract 1.1, section 13): ask a
question and read the history. With BOOKCRUNCH_EMBEDDINGS=fake and BOOKCRUNCH_QA=fake, so no model
is called; retrieval is the real one, on PostgreSQL with pgvector. Needs TEST_DATABASE_URL."""

import asyncio
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.api.questions as questions_api
from app.api.questions import QuestionModels, get_question_models
from app.core.config import Settings
from app.db.models import Book, Chapter, Chunk, Citation, LlmUsage, Question, UsageStep
from app.llm.base import LLMClient, LLMError, LLMErrorCode
from app.llm.client import OpenAICompatibleLLMClient
from app.llm.fake import FakeLLMClient
from app.llm.pricing import ModelPrice
from app.main import app
from app.pipeline import AnswerDraft, CitationDraft, Passage, get_retrieve_passages
from app.pipeline.fake import fake_answer_question, fake_vector
from tests.api.conftest import FakeCounter
from tests.api.test_library import add_book, add_user
from tests.llm.conftest import FakeSdk, completion

pytestmark = pytest.mark.anyio

BOOKS = "/api/v1/books"

# The fake answer is the first sentence of passage 1. No sentence starts with a number in square
# brackets, which the fake would take for a citation marker.
HARBOUR = [
    "The keeper rang the lighthouse bell at dawn. Ships answered from the bay.",
    "Fishermen mended their nets on the quay while gulls circled overhead.",
]
STORM = ["A storm broke over the harbour and the lamp went dark. Nobody slept that night."]
BELL = "Who rang the lighthouse bell at dawn?"


class FakeModels(QuestionModels):
    """The real embedder choice (BOOKCRUNCH_EMBEDDINGS=fake gives the FakeEmbedder), and an LLM
    client without network, so no test can reach a real model."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(session_factory)
        self.fake_llm = FakeLLMClient()

    def llm(self, book_id: uuid.UUID) -> LLMClient:
        return self.fake_llm


@pytest.fixture(autouse=True)
def fake_models(
    monkeypatch: pytest.MonkeyPatch, session_factory: async_sessionmaker[AsyncSession]
) -> Iterator[FakeModels]:
    monkeypatch.setenv("BOOKCRUNCH_EMBEDDINGS", "fake")
    monkeypatch.setenv("BOOKCRUNCH_QA", "fake")
    models = FakeModels(session_factory)
    app.dependency_overrides[get_question_models] = lambda: models
    yield models
    app.dependency_overrides.pop(get_question_models, None)


def questions_path(book: Book | uuid.UUID) -> str:
    book_id = book.id if isinstance(book, Book) else book
    return f"{BOOKS}/{book_id}/questions"


def ask(text: str = BELL, language: str = "en") -> dict[str, str]:
    return {"question": text, "language": language}


async def add_chapter(
    session: AsyncSession,
    book: Book,
    position: int,
    title: str,
    texts: list[str],
    *,
    embedded: bool = True,
    page: int | None = None,
) -> list[Chunk]:
    """A chapter with one chunk per text, embedded with the FakeEmbedder's vectors (as the worker's
    embedding stage would with BOOKCRUNCH_EMBEDDINGS=fake)."""
    chapter = Chapter(
        id=uuid.uuid4(),
        book_id=book.id,
        position=position,
        title=title,
        kind="chapter",
        word_count=100,
    )
    session.add(chapter)
    await session.flush()
    chunks = [
        Chunk(
            id=uuid.uuid4(),
            book_id=book.id,
            chapter_id=chapter.id,
            position=index,
            text=text,
            token_count=len(text) // 4,
            page_start=page,
            embedding=list(fake_vector(text)) if embedded else None,
        )
        for index, text in enumerate(texts, start=1)
    ]
    session.add_all(chunks)
    await session.flush()
    return chunks


async def add_indexed_book(session: AsyncSession, owner_id: str | uuid.UUID, **fields: Any) -> Book:
    """A ready book of two chapters whose chunks all have an embedding."""
    book = await add_book(session, owner_id, **fields)
    await add_chapter(session, book, 1, "The Harbour", HARBOUR, page=3)
    await add_chapter(session, book, 2, "The Storm", STORM, page=9)
    return book


async def count(session: AsyncSession, model: type[Any]) -> int:
    return await session.scalar(select(func.count()).select_from(model)) or 0


async def chunk_by_id(session: AsyncSession, chunk_id: str) -> Chunk:
    chunk = await session.get(Chunk, uuid.UUID(chunk_id))
    assert chunk is not None
    return chunk


def asked(counter: FakeCounter, user_id: str) -> int:
    """The user's questions in the current window of the rate limit."""
    return counter.counts.get(f"rate:question:{user_id}", 0)


def collapsed(text: str) -> str:
    return " ".join(text.split())


def answer_with(draft: AnswerDraft) -> Any:
    async def answer_question(
        question: str, passages: tuple[Passage, ...], **_: Any
    ) -> AnswerDraft:
        return draft

    return answer_question


def failing_with(error: Exception) -> Any:
    async def answer_question(
        question: str, passages: tuple[Passage, ...], **_: Any
    ) -> AnswerDraft:
        raise error

    return answer_question


# --------------------------------------------------------------------------- POST: answers


async def test_a_question_the_book_answers_gets_cited_passages(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    """TC-014: an answer with at least one citation; every quote is found in its chunk."""
    book = await add_indexed_book(session, registered)

    response = await client.post(questions_path(book), json=ask())

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["question"] == BELL
    assert body["answerable"] is True
    assert body["answer"] == "The keeper rang the lighthouse bell at dawn. [1]"
    assert len(body["citations"]) >= 1
    for citation in body["citations"]:
        chunk = await chunk_by_id(session, citation["chunk_id"])
        assert collapsed(citation["quote"]) in collapsed(chunk.text)
        assert f"[{citation['position']}]" in body["answer"]
    assert body["citations"] == [
        {
            "position": 1,
            "chunk_id": body["citations"][0]["chunk_id"],
            "chapter_position": 1,
            "chapter_title": "The Harbour",
            "quote": "The keeper rang the lighthouse bell at dawn.",
            "page_start": 3,
        }
    ]
    assert set(body) == {"id", "question", "answer", "answerable", "citations"}


async def test_the_question_and_its_citations_are_stored(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    book = await add_indexed_book(session, registered)

    body = (await client.post(questions_path(book), json=ask(language="cnr"))).json()

    question = await session.get(Question, uuid.UUID(body["id"]))
    assert question is not None
    assert (question.book_id, str(question.user_id)) == (book.id, registered)
    assert (question.question, question.answer, question.language, question.answerable) == (
        BELL,
        body["answer"],
        "cnr",
        True,
    )
    citations = (await session.scalars(select(Citation))).all()
    assert [
        (c.question_id, c.book_id, str(c.chunk_id), c.position, c.quote) for c in citations
    ] == [
        (question.id, book.id, body["citations"][0]["chunk_id"], 1, body["citations"][0]["quote"])
    ]


async def test_a_question_the_book_cannot_answer_has_no_citations(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    """TC-015: answerable is false, nothing is invented and nothing is cited. A ready book without
    passages gives the fake nothing to answer from."""
    book = await add_book(session, registered)

    response = await client.post(questions_path(book), json=ask(language="cnr"))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answerable"] is False
    assert body["citations"] == []
    assert body["answer"] == "Čini se da knjiga ne odgovara na ovo pitanje."
    assert await count(session, Question) == 1
    assert await count(session, Citation) == 0


async def test_an_answer_saying_the_passages_do_not_answer_is_stored_without_citations(
    client: AsyncClient, registered: str, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """TC-015 when there are passages, but the model finds no answer in them."""
    book = await add_indexed_book(session, registered)
    draft = AnswerDraft(
        answer="The book does not appear to answer this question.",
        answerable=False,
        citations=(),
        warnings=("the passages do not answer the question",),
    )
    monkeypatch.setattr(questions_api, "get_answer_question", lambda: answer_with(draft))

    body = (
        await client.post(questions_path(book), json=ask("What is the capital of Peru?"))
    ).json()

    assert (body["answerable"], body["citations"]) == (False, [])
    assert await count(session, Citation) == 0
    assert await count(session, Question) == 1


async def test_the_pipeline_gets_what_the_contract_says(
    client: AsyncClient,
    registered: str,
    session: AsyncSession,
    settings: Settings,
    fake_models: FakeModels,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Embedding with step qa and the embedding model; the strong model and the context for the
    answer; and no transaction open on the request's session while the model answers (the
    retrieval's transaction is ended first)."""
    settings.embedding_model = "embedding-model"
    settings.llm_model_strong = "strong-model"
    settings.llm_context_tokens = 32768
    book = await add_indexed_book(session, registered)
    seen: dict[str, Any] = {}

    async def embed_texts(texts: Any, *, embedder: Any, model: str, step: UsageStep) -> Any:
        seen["embed"] = (list(texts), model, step)
        return (fake_vector(texts[0]),)

    real_retrieve = get_retrieve_passages()

    async def retrieve_passages(db_session: AsyncSession, **kwargs: Any) -> Any:
        seen["session"] = db_session
        seen["retrieve"] = kwargs
        passages = await real_retrieve(db_session, **kwargs)
        # The session's automatic transaction, still open for the SET LOCAL it ran.
        seen["retrieve_in_transaction"] = db_session.in_transaction()
        return passages

    async def answer_question(question: str, passages: Any, **kwargs: Any) -> AnswerDraft:
        seen["answer"] = (question, len(passages), kwargs)
        seen["answer_in_transaction"] = seen["session"].in_transaction()
        return await fake_answer_question(question, passages, **kwargs)

    monkeypatch.setattr(questions_api, "get_embed_texts", lambda: embed_texts)
    monkeypatch.setattr(questions_api, "get_retrieve_passages", lambda: retrieve_passages)
    monkeypatch.setattr(questions_api, "get_answer_question", lambda: answer_question)

    response = await client.post(questions_path(book), json=ask("  " + BELL + "\n", "cnr"))

    assert response.status_code == 200, response.text
    assert seen["embed"] == ([BELL], "embedding-model", UsageStep.QA)
    assert seen["retrieve"]["book_id"] == book.id
    assert "k" not in seen["retrieve"]  # the contract's default, RETRIEVAL_K
    assert seen["retrieve_in_transaction"] is True  # SET LOCAL needs one
    question, passage_count, kwargs = seen["answer"]
    assert (question, passage_count) == (BELL, 3)
    assert kwargs == {
        "language": "cnr",
        "llm": fake_models.fake_llm,
        "model": "strong-model",
        "context_tokens": 32768,
    }
    assert seen["answer_in_transaction"] is False


async def test_the_passage_with_the_questions_words_is_cited(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    """Real retrieval on the fake vectors: the storm question finds the storm chapter."""
    book = await add_indexed_book(session, registered)

    body = (await client.post(questions_path(book), json=ask("When did the lamp go dark?"))).json()

    assert body["citations"][0]["chapter_title"] == "The Storm"
    assert body["citations"][0]["page_start"] == 9


async def test_no_model_call_is_recorded_with_the_fakes(
    client: AsyncClient, registered: str, session: AsyncSession, fake_models: FakeModels
) -> None:
    book = await add_indexed_book(session, registered)

    assert (await client.post(questions_path(book), json=ask())).status_code == 200

    assert fake_models.fake_llm.calls == []
    assert await count(session, LlmUsage) == 0


# --------------------------------------------------------------------------- POST: who and when


async def test_another_users_book_is_not_found(
    client: AsyncClient, registered: str, session: AsyncSession, counter: FakeCounter
) -> None:
    book = await add_indexed_book(session, await add_user(session))

    response = await client.post(questions_path(book), json=ask())

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "BOOK_NOT_FOUND"
    assert await count(session, Question) == 0
    assert asked(counter, registered) == 0


async def test_a_book_that_does_not_exist_is_not_found(
    client: AsyncClient, registered: str
) -> None:
    response = await client.post(questions_path(uuid.uuid4()), json=ask())

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "BOOK_NOT_FOUND"


async def test_questions_about_a_demo_book_work(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    book = await add_indexed_book(session, await add_user(session), is_demo=True)

    response = await client.post(questions_path(book), json=ask())

    assert response.status_code == 200, response.text
    question = await session.get(Question, uuid.UUID(response.json()["id"]))
    assert question is not None and str(question.user_id) == registered


@pytest.mark.parametrize("status", ["uploaded", "processing", "failed"])
async def test_a_book_that_is_not_ready_is_refused(
    client: AsyncClient,
    registered: str,
    session: AsyncSession,
    counter: FakeCounter,
    status: str,
) -> None:
    book = await add_book(session, registered, status=status)

    response = await client.post(questions_path(book), json=ask())

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "BOOK_NOT_READY"
    assert await count(session, Question) == 0
    assert asked(counter, registered) == 0  # a refused question costs the user nothing


async def test_a_ready_book_with_a_chunk_without_embedding_is_refused(
    client: AsyncClient,
    registered: str,
    session: AsyncSession,
    counter: FakeCounter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Retrieval would not see that chunk, and the answer could wrongly be "the book does not
    answer this" (for example a book processed before the embedding stage existed)."""
    book = await add_book(session, registered)
    await add_chapter(session, book, 1, "The Harbour", HARBOUR)
    await add_chapter(session, book, 2, "The Storm", STORM, embedded=False)
    monkeypatch.setattr(questions_api, "get_embed_texts", lambda: pytest.fail("no embedding"))

    response = await client.post(questions_path(book), json=ask())

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "BOOK_NOT_READY"
    assert await count(session, Question) == 0
    assert asked(counter, registered) == 0


async def test_questions_need_a_session(client: AsyncClient, session: AsyncSession) -> None:
    book = await add_indexed_book(session, await add_user(session), is_demo=True)

    assert (await client.post(questions_path(book), json=ask())).status_code == 401
    assert (await client.get(questions_path(book))).status_code == 401


# --------------------------------------------------------------------------- POST: validation


@pytest.mark.parametrize(
    "body",
    [
        {"question": "", "language": "en"},
        {"question": "   \n\t ", "language": "en"},
        {"question": "x" * 501, "language": "en"},
        {"question": BELL, "language": "de"},
        {"question": BELL, "language": "EN"},
        {"question": BELL},
        {"language": "en"},
        {"question": 42, "language": "en"},
    ],
    ids=[
        "empty",
        "only-spaces",
        "501-chars",
        "unknown-language",
        "upper-case",
        "no-language",
        "no-question",
        "not-a-string",
    ],
)
async def test_an_invalid_question_is_refused(
    client: AsyncClient,
    registered: str,
    session: AsyncSession,
    counter: FakeCounter,
    body: dict[str, Any],
) -> None:
    book = await add_indexed_book(session, registered)

    response = await client.post(questions_path(book), json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert await count(session, Question) == 0
    assert asked(counter, registered) == 0


async def test_a_question_of_500_characters_after_trimming_is_accepted(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    text = "lamp " * 99 + "dark?"  # 500 characters
    assert len(text) == 500

    book = await add_indexed_book(session, registered)
    response = await client.post(questions_path(book), json=ask("   " + text + "   "))

    assert response.status_code == 200, response.text
    assert response.json()["question"] == text


# --------------------------------------------------------------------------- POST: rate limit


async def test_questions_are_limited_per_user(
    client: AsyncClient,
    registered: str,
    session: AsyncSession,
    settings: Settings,
    counter: FakeCounter,
) -> None:
    settings.question_rate_limit = 2
    book = await add_indexed_book(session, registered)

    first = await client.post(questions_path(book), json=ask())
    second = await client.post(questions_path(book), json=ask())
    third = await client.post(questions_path(book), json=ask())

    assert (first.status_code, second.status_code) == (200, 200)
    assert third.status_code == 429
    error = third.json()["error"]
    assert error["code"] == "RATE_LIMITED"
    assert error["details"] == {"retry_after_seconds": FakeCounter.WINDOW_LEFT}
    assert third.headers["Retry-After"] == str(FakeCounter.WINDOW_LEFT)
    assert await count(session, Question) == 2
    assert asked(counter, registered) == 3


async def test_the_limit_is_per_user_and_covers_demo_books(
    client: AsyncClient,
    registered: str,
    session: AsyncSession,
    settings: Settings,
    counter: FakeCounter,
) -> None:
    settings.question_rate_limit = 1
    mine = await add_indexed_book(session, registered)
    demo = await add_indexed_book(session, await add_user(session), is_demo=True)
    counter.counts["rate:question:someone-else"] = 99

    assert (await client.post(questions_path(mine), json=ask())).status_code == 200
    assert (await client.post(questions_path(demo), json=ask())).status_code == 429


async def test_a_failed_question_still_counts(
    client: AsyncClient,
    registered: str,
    session: AsyncSession,
    counter: FakeCounter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It may already have cost something (the question's embedding)."""
    book = await add_indexed_book(session, registered)
    error = LLMError(LLMErrorCode.LLM_UNAVAILABLE, "timeout", retryable=True)
    monkeypatch.setattr(questions_api, "get_answer_question", lambda: failing_with(error))

    assert (await client.post(questions_path(book), json=ask())).status_code == 502
    assert asked(counter, registered) == 1


async def test_questions_work_while_redis_is_down(
    client: AsyncClient, registered: str, session: AsyncSession, counter: FakeCounter
) -> None:
    counter.fail = True
    book = await add_indexed_book(session, registered)

    assert (await client.post(questions_path(book), json=ask())).status_code == 200


# --------------------------------------------------------------------------- POST: errors


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (LLMError(LLMErrorCode.LLM_UNAVAILABLE, "timeout", retryable=True), "LLM_UNAVAILABLE"),
        # Two invalid answers of the model (contract 12, answer_question rule 6): retryable.
        (LLMError(LLMErrorCode.LLM_REQUEST_FAILED, "bad JSON", retryable=True), "LLM_UNAVAILABLE"),
        (
            LLMError(LLMErrorCode.LLM_REQUEST_FAILED, "bad key", retryable=False),
            "LLM_REQUEST_FAILED",
        ),
    ],
    ids=["unavailable", "invalid-answers", "request-failed"],
)
async def test_model_errors_are_mapped_and_nothing_is_stored(
    client: AsyncClient,
    registered: str,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    error: LLMError,
    code: str,
) -> None:
    book = await add_indexed_book(session, registered)
    monkeypatch.setattr(questions_api, "get_answer_question", lambda: failing_with(error))

    response = await client.post(questions_path(book), json=ask())

    assert response.status_code == 502
    assert response.json()["error"]["code"] == code
    assert await count(session, Question) == 0
    assert await count(session, Citation) == 0


async def test_an_embedding_error_is_mapped_like_a_model_error(
    client: AsyncClient, registered: str, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = await add_indexed_book(session, registered)

    async def embed_texts(texts: Any, **_: Any) -> Any:
        raise LLMError(LLMErrorCode.LLM_UNAVAILABLE, "embedding server down", retryable=True)

    monkeypatch.setattr(questions_api, "get_embed_texts", lambda: embed_texts)

    response = await client.post(questions_path(book), json=ask())

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "LLM_UNAVAILABLE"
    assert await count(session, Question) == 0


async def test_an_answer_that_breaks_the_contract_is_an_internal_error(
    client: AsyncClient, registered: str, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """validate_answer() refuses a quote that is not in its passage: a bug of answer_question(),
    so 500, and the unverified citation is never stored."""
    book = await add_indexed_book(session, registered)
    chunk_id = (await session.scalars(select(Chunk.id).where(Chunk.book_id == book.id))).first()
    assert chunk_id is not None
    draft = AnswerDraft(
        answer="The keeper slept all day. [1]",
        answerable=True,
        citations=(
            CitationDraft(position=1, chunk_id=chunk_id, quote="The keeper slept all day."),
        ),
        warnings=(),
    )
    monkeypatch.setattr(questions_api, "get_answer_question", lambda: answer_with(draft))

    response = await client.post(questions_path(book), json=ask())

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert await count(session, Question) == 0
    assert await count(session, Citation) == 0


async def test_any_other_exception_is_an_internal_error(
    client: AsyncClient, registered: str, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = await add_indexed_book(session, registered)
    error = RuntimeError("a bug")
    monkeypatch.setattr(questions_api, "get_answer_question", lambda: failing_with(error))

    response = await client.post(questions_path(book), json=ask())

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert await count(session, Question) == 0


async def test_a_book_deleted_while_the_model_answers_is_not_found(
    client: AsyncClient,
    registered: str,
    session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    fake_models: FakeModels,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The owner deletes the book in another tab while the model writes the answer. The real
    client then cannot write the llm_usage row of its call (llm_usage.book_id), and that is where
    the request notices: 404, as for any book that is not there, not 500."""
    book = await add_indexed_book(session, registered)
    llm = OpenAICompatibleLLMClient(
        sdk=FakeSdk([completion("an answer")]),  # type: ignore[arg-type]
        session_factory=session_factory,
        book_id=book.id,
        job_id=None,
        prices={settings.llm_model_strong: ModelPrice(Decimal(0), Decimal(0))},
        cost_limit_usd=Decimal("2.00"),
        semaphore=asyncio.Semaphore(1),
    )
    monkeypatch.setattr(fake_models, "llm", lambda book_id: llm)

    async def answer_question(question: str, passages: Any, **kwargs: Any) -> AnswerDraft:
        await session.execute(delete(Book).where(Book.id == book.id))  # the other request
        await kwargs["llm"].complete(
            step=UsageStep.QA, model=kwargs["model"], system="", user=question, max_tokens=900
        )
        raise AssertionError("the usage row of a deleted book cannot be written")

    monkeypatch.setattr(questions_api, "get_answer_question", lambda: answer_question)

    response = await client.post(questions_path(book), json=ask())

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "BOOK_NOT_FOUND"


async def test_a_failed_write_for_a_book_that_is_still_there_is_an_internal_error(
    client: AsyncClient, registered: str, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only a deleted book is "not found". Any other row the database refuses while the question
    is answered is a bug, and must not be hidden behind a 404."""
    book = await add_indexed_book(session, registered)
    error = IntegrityError("INSERT INTO llm_usage ...", {}, Exception("check constraint"))
    monkeypatch.setattr(questions_api, "get_answer_question", lambda: failing_with(error))

    response = await client.post(questions_path(book), json=ask())

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert await count(session, Question) == 0


# --------------------------------------------------------------------------- GET


async def add_question(
    session: AsyncSession,
    book: Book,
    user_id: str | uuid.UUID,
    text: str,
    created_at: datetime,
    citations: tuple[tuple[Chunk, str], ...] = (),
) -> Question:
    question = Question(
        id=uuid.uuid4(),
        book_id=book.id,
        user_id=uuid.UUID(str(user_id)),
        question=text,
        answer=" ".join(f"Statement [{n}]." for n in range(1, len(citations) + 1)) or "No answer.",
        language="en",
        answerable=bool(citations),
        created_at=created_at,
    )
    session.add(question)
    await session.flush()
    for position, (chunk, quote) in enumerate(citations, start=1):
        session.add(
            Citation(
                book_id=book.id,
                question_id=question.id,
                chunk_id=chunk.id,
                position=position,
                quote=quote,
            )
        )
    await session.flush()
    return question


async def test_history_lists_the_users_questions_oldest_first_with_citations(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    book = await add_book(session, registered)
    harbour = await add_chapter(session, book, 1, "The Harbour", HARBOUR, page=3)
    storm = await add_chapter(session, book, 2, "The Storm", STORM)
    start = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    later = await add_question(
        session,
        book,
        registered,
        "What happened in the storm?",
        start + timedelta(minutes=5),
        ((storm[0], "the lamp went dark"), (harbour[1], "gulls circled overhead")),
    )
    earlier = await add_question(session, book, registered, "Who is Peru?", start)

    response = await client.get(questions_path(book))

    assert response.status_code == 200, response.text
    assert response.json() == {
        "questions": [
            {
                "id": str(earlier.id),
                "question": "Who is Peru?",
                "answer": "No answer.",
                "answerable": False,
                "language": "en",
                "created_at": "2026-12-01T10:00:00Z",
                "citations": [],
            },
            {
                "id": str(later.id),
                "question": "What happened in the storm?",
                "answer": "Statement [1]. Statement [2].",
                "answerable": True,
                "language": "en",
                "created_at": "2026-12-01T10:05:00Z",
                "citations": [
                    {
                        "position": 1,
                        "chunk_id": str(storm[0].id),
                        "chapter_position": 2,
                        "chapter_title": "The Storm",
                        "quote": "the lamp went dark",
                        "page_start": None,
                    },
                    {
                        "position": 2,
                        "chunk_id": str(harbour[1].id),
                        "chapter_position": 1,
                        "chapter_title": "The Harbour",
                        "quote": "gulls circled overhead",
                        "page_start": 3,
                    },
                ],
            },
        ]
    }


async def test_history_of_a_demo_book_shows_only_the_users_own_questions(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    other = await add_user(session)
    demo = await add_indexed_book(session, other, is_demo=True)
    now = datetime.now(UTC)
    await add_question(session, demo, other, "Someone else's question", now)
    mine = await add_question(session, demo, registered, "My question", now)

    body = (await client.get(questions_path(demo))).json()

    assert [question["id"] for question in body["questions"]] == [str(mine.id)]


async def test_history_is_empty_before_the_first_question(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    book = await add_indexed_book(session, registered, status="processing")

    response = await client.get(questions_path(book))

    assert response.status_code == 200
    assert response.json() == {"questions": []}


async def test_history_of_another_users_book_is_not_found(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    other = await add_user(session)
    book = await add_indexed_book(session, other)
    await add_question(session, book, other, "Private question", datetime.now(UTC))

    response = await client.get(questions_path(book))

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "BOOK_NOT_FOUND"


async def test_history_returns_the_latest_questions_oldest_first(
    client: AsyncClient, registered: str, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(questions_api, "HISTORY_LIMIT", 2)
    book = await add_indexed_book(session, registered)
    start = datetime(2026, 12, 1, tzinfo=UTC)
    for minute in range(3):
        await add_question(
            session, book, registered, f"Q{minute}", start + timedelta(minutes=minute)
        )

    body = (await client.get(questions_path(book))).json()

    assert [question["question"] for question in body["questions"]] == ["Q1", "Q2"]


async def test_an_asked_question_appears_in_the_history(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    book = await add_indexed_book(session, registered)
    asked = (await client.post(questions_path(book), json=ask())).json()

    body = (await client.get(questions_path(book))).json()

    assert len(body["questions"]) == 1
    listed = body["questions"][0]
    assert {key: listed[key] for key in asked} == asked
    assert listed["language"] == "en"
