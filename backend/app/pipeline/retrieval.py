"""retrieve_passages(): the chunks of a book nearest to a question, by cosine distance (FR-011).

Rules: docs/contracts/pipeline.md, section 12. One query, read only.

Why the iterative scan: chunks of every book share one HNSW index (ix_chunks_embedding). Without
it, pgvector takes the hnsw.ef_search (40) nearest chunks of all books from the index and only then
drops the ones of other books, so a book among many others gets fewer than k passages, or none.
With hnsw.iterative_scan = strict_order (pgvector 0.8+) the index keeps scanning until k chunks of
the book are found, still in exact order of distance. For a small book the planner may skip the
HNSW index and sort the book's chunks itself (exact as well); the setting then changes nothing.

Ties in distance are ordered by chapter position and chunk position, so the order is always the
same. PostgreSQL 17 still uses the HNSW index for that (an incremental sort over its order).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.db.models import Chapter, Chunk

from .contract import RETRIEVAL_K, Passage, PipelineContractViolation, validate_embeddings
from .embedding import unit_vector

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

ITERATIVE_SCAN = "SET LOCAL hnsw.iterative_scan = strict_order"
# SQLSTATE of a parameter the server does not know: 42602 for a name under a prefix that an
# extension reserved (hnsw.* of pgvector < 0.8), 42704 for any other unknown name.
UNKNOWN_PARAMETER = {"42602", "42704"}
DISTANCE_DECIMALS = 4

logger = logging.getLogger(__name__)


async def retrieve_passages(
    session: AsyncSession, *, book_id: UUID, query_vector: Sequence[float], k: int = RETRIEVAL_K
) -> tuple[Passage, ...]:
    """At most k chunks of book_id that have an embedding, the nearest to query_vector first,
    numbered 1..m. Raises ValueError for k < 1 or a query vector that breaks the contract
    (EMBEDDING_DIMENSIONS finite numbers, not all zero); database errors are passed on."""
    if k < 1:
        raise ValueError(f"k must be at least 1, got {k}")
    vector = _query_vector(query_vector)
    await _use_iterative_scan(session)

    distance = Chunk.embedding.cosine_distance(vector)
    query = (
        select(
            Chunk.id,
            Chapter.position,
            Chapter.title,
            Chunk.position,
            Chunk.text,
            Chunk.page_start,
            distance,
        )
        .join(Chapter, Chapter.id == Chunk.chapter_id)
        .where(Chunk.book_id == book_id, Chunk.embedding.is_not(None))
        .order_by(distance, Chapter.position, Chunk.position)
        .limit(k)
    )
    rows = (await session.execute(query)).all()
    return tuple(
        Passage(
            number=number,
            chunk_id=row[0],
            chapter_position=row[1],
            chapter_title=row[2],
            chunk_position=row[3],
            text=row[4],
            page_start=row[5],
            distance=round(float(row[6]), DISTANCE_DECIMALS),
        )
        for number, row in enumerate(rows, start=1)
    )


def _query_vector(values: Sequence[float]) -> list[float]:
    try:
        validate_embeddings([values], 1)
    except PipelineContractViolation as violation:
        raise ValueError("query_vector: " + "; ".join(violation.problems)) from None
    return list(unit_vector(values))


async def _use_iterative_scan(session: AsyncSession) -> None:
    """SET LOCAL in a savepoint: if the server does not know the parameter, the error would abort
    the caller's whole transaction; rolling back to the savepoint keeps it usable. A savepoint
    that is released keeps the setting until the caller's transaction ends."""
    try:
        async with session.begin_nested():
            await session.execute(text(ITERATIVE_SCAN))
    except DBAPIError as error:
        if getattr(error.orig, "sqlstate", None) not in UNKNOWN_PARAMETER:
            raise
        logger.warning(
            "pgvector does not support hnsw.iterative_scan (0.8+ is needed); a book among many "
            "others may get fewer than k passages: %s",
            error.orig,
        )
