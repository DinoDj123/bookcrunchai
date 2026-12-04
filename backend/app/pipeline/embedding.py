"""embed_texts(): the embeddings of one batch of chunks or of a question (FR-010).

A skeleton for pipeline contract 1.1; the implementation follows in its own pull request. Until
then the worker and the API use BOOKCRUNCH_EMBEDDINGS=fake.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.db.models import UsageStep
    from app.llm.base import Embedder  # Daris's pull request


async def embed_texts(
    texts: Sequence[str], *, embedder: Embedder, model: str, step: UsageStep
) -> tuple[tuple[float, ...], ...]:
    raise NotImplementedError(
        "embed_texts() is not implemented yet: use BOOKCRUNCH_EMBEDDINGS=fake"
    )
