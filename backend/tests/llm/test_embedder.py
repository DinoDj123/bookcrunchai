"""OpenAICompatibleEmbedder with the SDK replaced by a stand-in: the vectors, the usage and cost
records (FR-010, FR-013), the fixed provider, the cost limit (FR-017) and retries (4.5)."""

import asyncio
import uuid
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import Book, Job, LlmUsage, UsageStep
from app.llm import EmbeddingResult, LLMError, LLMErrorCode
from app.llm.embedder import OpenAICompatibleEmbedder
from app.llm.pricing import ModelPrice
from tests.llm.conftest import FakeSdk, embeddings, status_error, timeout_error

pytestmark = pytest.mark.anyio

MODEL = "test-embedding-model"
PRICES = {MODEL: ModelPrice(Decimal("2.00"), Decimal("0"))}
# 1,000 input tokens (the default of embeddings()) at the price above.
COST_OF_DEFAULT_CALL = Decimal("0.002000")
TEXTS = ["first chunk", "second chunk"]
VECTORS = [[0.1, 0.2], [0.3, 0.4]]


class Sleeps:
    """Replaces asyncio.sleep: remembers how long the embedder wanted to wait, without waiting."""

    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


def make_embedder(
    sdk: FakeSdk,
    session_factory: async_sessionmaker[AsyncSession],
    book: Book,
    *,
    job_id: uuid.UUID | None = None,
    cost_limit: str = "2.00",
    provider: str | None = None,
    sleep: Sleeps | None = None,
) -> OpenAICompatibleEmbedder:
    return OpenAICompatibleEmbedder(
        sdk=sdk,  # type: ignore[arg-type]
        session_factory=session_factory,
        book_id=book.id,
        job_id=job_id,
        prices=PRICES,
        cost_limit_usd=Decimal(cost_limit),
        semaphore=asyncio.Semaphore(5),
        provider=provider,
        sleep=sleep or Sleeps(),
    )


async def embed(embedder: OpenAICompatibleEmbedder, **overrides: Any) -> EmbeddingResult:
    arguments: dict[str, Any] = {"step": UsageStep.EMBED, "model": MODEL, "texts": TEXTS}
    return await embedder.embed(**{**arguments, **overrides})


async def usage_rows(session: AsyncSession, book: Book) -> list[LlmUsage]:
    rows = await session.scalars(select(LlmUsage).where(LlmUsage.book_id == book.id))
    return list(rows)


def spent(book: Book, step: str, cost: str) -> LlmUsage:
    """A usage row of an earlier call for the book."""
    return LlmUsage(
        book_id=book.id,
        job_id=None,
        step=step,
        model=MODEL,
        input_tokens=1,
        output_tokens=0,
        cost_usd=Decimal(cost),
    )


# --- Vectors, usage and cost ---


async def test_returns_one_vector_per_text_and_records_one_usage_row(
    session: AsyncSession, session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    job = Job(id=uuid.uuid4(), book_id=book.id, type="process_book", status="running")
    session.add(job)
    await session.flush()
    sdk = FakeSdk([embeddings(VECTORS, input_tokens=12_000)])

    result = await embed(make_embedder(sdk, session_factory, book, job_id=job.id))

    assert result == EmbeddingResult(
        vectors=((0.1, 0.2), (0.3, 0.4)),
        model=MODEL,
        input_tokens=12_000,
        cost_usd=Decimal("0.024000"),
    )
    [row] = await usage_rows(session, book)
    assert (row.job_id, row.step, row.model) == (job.id, "embed", MODEL)
    assert (row.input_tokens, row.output_tokens) == (12_000, 0)
    assert row.cost_usd == Decimal("0.024000")


async def test_vectors_follow_the_order_of_the_texts_not_of_the_answer(
    session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    """Every vector of the answer says which text it belongs to (index); a server may send them
    in another order."""
    answer = embeddings(VECTORS)
    answer.data.reverse()
    sdk = FakeSdk([answer])

    result = await embed(make_embedder(sdk, session_factory, book))

    assert result.vectors == ((0.1, 0.2), (0.3, 0.4))


async def test_request_carries_the_model_and_the_texts_and_asks_for_plain_numbers(
    session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    sdk = FakeSdk([embeddings(VECTORS)])

    await embed(make_embedder(sdk, session_factory, book))

    assert sdk.requests == [{"model": MODEL, "input": TEXTS, "encoding_format": "float"}]


async def test_a_fixed_provider_is_named_in_the_request_without_fallbacks(
    session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    """OpenRouter serves one model from several providers; the chunks of a book and the questions
    about it must get their vectors from the same one."""
    sdk = FakeSdk([embeddings(VECTORS)])

    await embed(make_embedder(sdk, session_factory, book, provider="DeepInfra"))

    [request] = sdk.requests
    assert request["extra_body"] == {"provider": {"order": ["DeepInfra"], "allow_fallbacks": False}}


async def test_the_step_of_the_call_is_recorded(
    session: AsyncSession, session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    """The embedding of a question belongs to the cost of the question (step qa)."""
    sdk = FakeSdk([embeddings([[0.5, 0.5]])])

    await embed(make_embedder(sdk, session_factory, book), step=UsageStep.QA, texts=["Why?"])

    [row] = await usage_rows(session, book)
    assert (row.step, row.job_id) == ("qa", None)


async def test_missing_usage_is_recorded_as_zero_tokens(
    session: AsyncSession, session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    sdk = FakeSdk([embeddings(VECTORS, with_usage=False)])

    result = await embed(make_embedder(sdk, session_factory, book))

    assert (result.input_tokens, result.cost_usd) == (0, Decimal(0))
    [row] = await usage_rows(session, book)
    assert (row.input_tokens, row.output_tokens) == (0, 0)


async def test_model_without_a_price_is_refused_before_any_call(
    session: AsyncSession, session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    sdk = FakeSdk([embeddings(VECTORS)])

    with pytest.raises(LLMError) as raised:
        await embed(make_embedder(sdk, session_factory, book), model="unknown-model")

    assert raised.value.code == LLMErrorCode.LLM_REQUEST_FAILED
    assert raised.value.retryable is False
    assert sdk.requests == []
    assert await usage_rows(session, book) == []


# --- Cost limit ---


async def test_chunks_are_not_embedded_when_the_book_has_reached_its_cost_limit(
    session: AsyncSession, session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    session.add(spent(book, "map", "2.50"))
    await session.flush()
    sdk = FakeSdk([embeddings(VECTORS)])

    with pytest.raises(LLMError) as raised:
        await embed(make_embedder(sdk, session_factory, book, cost_limit="2.00"))

    assert raised.value.code == LLMErrorCode.COST_LIMIT_EXCEEDED
    assert raised.value.retryable is False
    assert sdk.requests == []


async def test_a_question_is_embedded_although_the_book_has_reached_its_cost_limit(
    session: AsyncSession, session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    """Step qa is outside the cost limit per book (pipeline contract 13.7): a question must not
    fail because the book was expensive to process."""
    session.add(spent(book, "map", "2.50"))
    await session.flush()
    sdk = FakeSdk([embeddings([[0.5, 0.5]])])

    result = await embed(
        make_embedder(sdk, session_factory, book, cost_limit="2.00"),
        step=UsageStep.QA,
        texts=["Why?"],
    )

    assert result.vectors == ((0.5, 0.5),)


# --- Retries ---


@pytest.mark.parametrize(
    "failure", [status_error(429), status_error(500), status_error(529), timeout_error()]
)
async def test_temporary_failure_is_retried_and_the_call_succeeds(
    session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    book: Book,
    failure: Exception,
) -> None:
    sdk = FakeSdk([failure, failure, embeddings(VECTORS)])
    sleeps = Sleeps()

    result = await embed(make_embedder(sdk, session_factory, book, sleep=sleeps))

    assert len(result.vectors) == 2
    assert len(sdk.requests) == 3
    assert sleeps.delays == [2, 4]  # exponential back-off
    assert len(await usage_rows(session, book)) == 1


async def test_gives_up_after_three_attempts_with_a_retryable_error(
    session: AsyncSession, session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    sdk = FakeSdk([status_error(500), timeout_error(), status_error(429), embeddings(VECTORS)])

    with pytest.raises(LLMError) as raised:
        await embed(make_embedder(sdk, session_factory, book))

    assert raised.value.code == LLMErrorCode.LLM_UNAVAILABLE
    assert raised.value.retryable is True
    assert len(sdk.requests) == 3
    assert await usage_rows(session, book) == []


async def test_an_answer_without_vectors_is_asked_for_again(
    session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    """A router may answer 200 with an error in the body when its provider failed; the SDK then
    returns an answer without data."""
    empty = SimpleNamespace(data=None, usage=None)
    sdk = FakeSdk([empty, embeddings(VECTORS)])
    sleeps = Sleeps()

    result = await embed(make_embedder(sdk, session_factory, book, sleep=sleeps))

    assert len(result.vectors) == 2
    assert sleeps.delays == [2]


# OpenRouter's answer when its routing leaves no provider (measured 04.12.2026), as the SDK keeps
# it: the "error" object of the JSON.
NO_ENDPOINTS_BODY = {
    "message": "No endpoints found for baai/bge-m3.",
    "code": 404,
    "metadata": {"routing_funnel": [{"step": "Initial Endpoints", "endpoint_count": 2}]},
}


async def test_no_endpoints_from_the_router_is_retried(
    session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    """The fixed provider may be down for a moment; that must not fail a book at once."""
    sdk = FakeSdk([status_error(404, body=NO_ENDPOINTS_BODY), embeddings(VECTORS)])
    sleeps = Sleeps()

    result = await embed(make_embedder(sdk, session_factory, book, sleep=sleeps))

    assert len(result.vectors) == 2
    assert sleeps.delays == [2]


async def test_no_endpoints_every_time_ends_as_unavailable_not_as_rejected(
    session_factory: async_sessionmaker[AsyncSession], book: Book
) -> None:
    sdk = FakeSdk([status_error(404, body=NO_ENDPOINTS_BODY)] * 3)

    with pytest.raises(LLMError) as raised:
        await embed(make_embedder(sdk, session_factory, book))

    assert raised.value.code == LLMErrorCode.LLM_UNAVAILABLE
    assert raised.value.retryable is True
    assert len(sdk.requests) == 3


@pytest.mark.parametrize(
    "body", [None, {"message": "Model baai/bge-m4 not found", "code": 404}, "No endpoints found"]
)
async def test_any_other_404_is_not_retried(
    session_factory: async_sessionmaker[AsyncSession], book: Book, body: object
) -> None:
    sdk = FakeSdk([status_error(404, body=body), embeddings(VECTORS)])

    with pytest.raises(LLMError) as raised:
        await embed(make_embedder(sdk, session_factory, book))

    assert (raised.value.code, raised.value.retryable) == (LLMErrorCode.LLM_REQUEST_FAILED, False)
    assert len(sdk.requests) == 1


@pytest.mark.parametrize("status", [400, 401, 404])
async def test_rejected_request_is_not_retried(
    session_factory: async_sessionmaker[AsyncSession], book: Book, status: int
) -> None:
    sdk = FakeSdk([status_error(status), embeddings(VECTORS)])

    with pytest.raises(LLMError) as raised:
        await embed(make_embedder(sdk, session_factory, book))

    assert raised.value.code == LLMErrorCode.LLM_REQUEST_FAILED
    assert raised.value.retryable is False
    assert len(sdk.requests) == 1
