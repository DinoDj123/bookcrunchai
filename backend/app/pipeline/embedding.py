"""embed_texts(): the embeddings of one batch of chunks or of a question (FR-010).

Rules: docs/contracts/pipeline.md, section 12. One call of the embedder per batch; the worker makes
the batches (at most EMBED_BATCH_SIZE texts) and commits after each, so a failure in the middle of
a book loses one batch, not the book's work so far.

The vectors are checked with validate_embeddings() and scaled to length 1. Cosine distance does not
depend on the length, so this changes no result, but every stored vector then looks the same
whatever the provider returns (bge-m3 behind Ollama is already normalised, other servers may not
be), and a broken answer of the model is caught here as LLMError instead of in the database.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import TYPE_CHECKING

from app.llm.base import LLMError, LLMErrorCode

from .contract import EMBED_BATCH_SIZE, PipelineContractViolation, validate_embeddings

if TYPE_CHECKING:
    from app.db.models import UsageStep
    from app.llm.base import Embedder  # Daris's pull request


async def embed_texts(
    texts: Sequence[str], *, embedder: Embedder, model: str, step: UsageStep
) -> tuple[tuple[float, ...], ...]:
    """One vector of length 1 per text, in the order of the texts.

    Raises ValueError for an empty batch or one over EMBED_BATCH_SIZE (a bug of the caller), and
    LLMError(LLM_REQUEST_FAILED, retryable=True) when the embedder's vectors break the contract.
    LLMError from the embedder is passed on unchanged."""
    if isinstance(texts, str):  # a str is a Sequence[str]: it would be embedded letter by letter
        raise ValueError("embed_texts() takes a sequence of texts, not one str")
    if not 1 <= len(texts) <= EMBED_BATCH_SIZE:
        raise ValueError(f"embed_texts() takes 1..{EMBED_BATCH_SIZE} texts, got {len(texts)}")

    result = await embedder.embed(step=step, model=model, texts=list(texts))
    try:
        validate_embeddings(result.vectors, len(texts))
    except PipelineContractViolation as violation:
        raise LLMError(
            LLMErrorCode.LLM_REQUEST_FAILED,
            f"invalid embeddings from {model}: " + "; ".join(violation.problems),
            retryable=True,
        ) from None
    return tuple(unit_vector(vector) for vector in result.vectors)


def unit_vector(values: Sequence[float]) -> tuple[float, ...]:
    """values scaled to length 1. The caller has checked that they are finite and not all zero.
    math.hypot() scales internally, so very large or very small values do not overflow."""
    length = math.hypot(*values)
    return tuple(float(value) / length for value in values)
