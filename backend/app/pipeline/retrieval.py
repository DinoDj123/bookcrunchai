"""retrieve_passages(): the chunks of a book nearest to a question, by cosine distance (FR-011).

A skeleton for pipeline contract 1.1; the implementation (one pgvector query) follows in its own
pull request.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING
from uuid import UUID

from .contract import RETRIEVAL_K

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from .contract import Passage


async def retrieve_passages(
    session: AsyncSession, *, book_id: UUID, query_vector: Sequence[float], k: int = RETRIEVAL_K
) -> tuple[Passage, ...]:
    raise NotImplementedError("retrieve_passages() is not implemented yet")
