"""embed_texts() (FR-010) with FakeEmbedder: no network, no database."""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import Decimal

import pytest

from app.db.models import UsageStep
from app.llm.base import EmbeddingResult, LLMError, LLMErrorCode
from app.pipeline.contract import EMBED_BATCH_SIZE, EMBEDDING_DIMENSIONS
from app.pipeline.embedding import embed_texts, unit_vector
from app.pipeline.fake import FakeEmbedder, fake_vector

pytestmark = pytest.mark.anyio

MODEL = "baai/bge-m3"


class RecordingEmbedder(FakeEmbedder):
    """FakeEmbedder that keeps every call as (step, model, texts)."""

    def __init__(self) -> None:
        self.calls: list[tuple[UsageStep, str, list[str]]] = []

    async def embed(self, *, step: UsageStep, model: str, texts: Sequence[str]) -> EmbeddingResult:
        self.calls.append((step, model, list(texts)))
        return await super().embed(step=step, model=model, texts=texts)


class FixedEmbedder:
    """Returns the given vectors whatever it is asked, or raises the given error."""

    def __init__(self, vectors: Sequence[Sequence[float]] = (), error: Exception | None = None):
        self.vectors = tuple(tuple(vector) for vector in vectors)
        self.error = error
        self.calls = 0

    async def embed(self, *, step: UsageStep, model: str, texts: Sequence[str]) -> EmbeddingResult:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return EmbeddingResult(self.vectors, model, len(texts), Decimal(0))


def scaled(vector: Sequence[float], factor: float) -> tuple[float, ...]:
    return tuple(value * factor for value in vector)


async def test_a_full_batch_is_one_call_with_vectors_in_the_order_of_the_texts() -> None:
    texts = [f"text number {index} about princes and states" for index in range(EMBED_BATCH_SIZE)]
    embedder = RecordingEmbedder()

    vectors = await embed_texts(texts, embedder=embedder, model=MODEL, step=UsageStep.EMBED)

    assert len(embedder.calls) == 1
    assert embedder.calls[0][2] == texts
    assert len(vectors) == EMBED_BATCH_SIZE
    for vector, text in zip(vectors, texts, strict=True):  # scaling again rounds a little
        assert vector == pytest.approx(fake_vector(text))


@pytest.mark.parametrize("count", [0, EMBED_BATCH_SIZE + 1])
async def test_a_batch_of_the_wrong_size_raises_value_error_before_any_call(count: int) -> None:
    embedder = RecordingEmbedder()
    with pytest.raises(ValueError, match=f"1..{EMBED_BATCH_SIZE} texts, got {count}"):
        await embed_texts(["text"] * count, embedder=embedder, model=MODEL, step=UsageStep.EMBED)
    assert embedder.calls == []


async def test_one_str_is_not_a_batch() -> None:
    embedder = RecordingEmbedder()
    with pytest.raises(ValueError, match="not one str"):
        await embed_texts("a question", embedder=embedder, model=MODEL, step=UsageStep.QA)
    assert embedder.calls == []


async def test_step_and_model_are_passed_on() -> None:
    embedder = RecordingEmbedder()
    await embed_texts(["a question"], embedder=embedder, model="bge-m3", step=UsageStep.QA)
    assert embedder.calls == [(UsageStep.QA, "bge-m3", ["a question"])]


async def test_vectors_are_scaled_to_length_one_without_changing_direction() -> None:
    raw = [scaled(fake_vector("prince"), 7.5), [3] + [4] + [0] * (EMBEDDING_DIMENSIONS - 2)]
    embedder = FixedEmbedder(raw)

    vectors = await embed_texts(["a", "b"], embedder=embedder, model=MODEL, step=UsageStep.EMBED)

    for vector in vectors:
        assert math.isclose(math.hypot(*vector), 1.0)
        assert all(isinstance(value, float) for value in vector)
    assert vectors[0] == pytest.approx(fake_vector("prince"))
    assert vectors[1][:3] == pytest.approx((0.6, 0.8, 0.0))


def test_unit_vector_handles_very_large_and_very_small_values() -> None:
    assert unit_vector([1e300, 1e300]) == pytest.approx((math.sqrt(0.5), math.sqrt(0.5)))
    assert unit_vector([3e-310, 4e-310]) == pytest.approx((0.6, 0.8))


GOOD = fake_vector("good")


@pytest.mark.parametrize(
    ("vectors", "problem"),
    [
        ([GOOD], "1 vectors for 2 texts"),
        ([GOOD, GOOD, GOOD], "3 vectors for 2 texts"),
        ([GOOD, GOOD[:-1]], f"vector 2: {EMBEDDING_DIMENSIONS - 1} dimensions"),
        ([GOOD, (math.nan,) + GOOD[1:]], "vector 2: not all values are finite numbers"),
        ([(math.inf,) + GOOD[1:], GOOD], "vector 1: not all values are finite numbers"),
        ([GOOD, (0.0,) * EMBEDDING_DIMENSIONS], "vector 2: all zero"),
    ],
    ids=["too few", "too many", "dimensions", "nan", "infinity", "zero"],
)
async def test_vectors_that_break_the_contract_raise_a_retryable_llm_error(
    vectors: list[tuple[float, ...]], problem: str
) -> None:
    embedder = FixedEmbedder(vectors)

    with pytest.raises(LLMError) as raised:
        await embed_texts(["a", "b"], embedder=embedder, model=MODEL, step=UsageStep.EMBED)

    assert raised.value.code == LLMErrorCode.LLM_REQUEST_FAILED
    assert raised.value.retryable is True
    assert problem in raised.value.message
    assert MODEL in raised.value.message
    assert embedder.calls == 1  # no second try: retrying is the caller's decision


@pytest.mark.parametrize(
    "error",
    [
        LLMError(LLMErrorCode.LLM_UNAVAILABLE, "server down", retryable=True),
        LLMError(LLMErrorCode.COST_LIMIT_EXCEEDED, "limit reached", retryable=False),
    ],
    ids=["unavailable", "cost limit"],
)
async def test_llm_error_from_the_embedder_is_passed_on_unchanged(error: LLMError) -> None:
    with pytest.raises(LLMError) as raised:
        await embed_texts(
            ["a"], embedder=FixedEmbedder(error=error), model=MODEL, step=UsageStep.EMBED
        )
    assert raised.value is error
