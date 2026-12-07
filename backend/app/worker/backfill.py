"""Embeddings for ready books whose chunks have no vectors (FR-010): books processed before the
embedding stage existed, and books whose vectors were removed after a change of EMBEDDING_MODEL.
Without them a question would find no passage (FR-011).

embed_ready_books() embeds those chunks itself, in the same batches as the embedding stage of
process_book (app.worker.tasks), and commits every batch. It does not run process_book again and
never changes the status of a book. The book stays ready while it is embedded, so its summaries
can still be requested, and it stays ready if the embedding fails (the model is down, or the book
has reached its cost limit). The questions API refuses a book with a chunk without a vector (409),
so nothing wrong is answered meanwhile; running the script again continues where it stopped.

Run by hand: scripts/embed_existing_books.py.
"""

import logging
import uuid
from dataclasses import dataclass, field

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.db.models import Book, BookStatus, Chunk, UsageStep
from app.llm.base import LLMError
from app.llm.factory import make_embedder
from app.pipeline import (
    EMBED_BATCH_SIZE,
    get_embed_texts,
    get_embedder_override,
    validate_embeddings,
)
from app.worker.tasks import chunks_without_embedding, embedding_batches, store_vectors

logger = logging.getLogger(__name__)


@dataclass
class BackfillResult:
    # (book id, title, number of chunks embedded)
    embedded: list[tuple[uuid.UUID, str, int]] = field(default_factory=list)
    # (book id, title, why): these books are still ready, with some chunks still without a vector
    failed: list[tuple[uuid.UUID, str, str]] = field(default_factory=list)


async def ready_books_without_embeddings(session: AsyncSession) -> list[tuple[uuid.UUID, str]]:
    """Ready books with a chunk without an embedding, oldest first. Books that are not ready are
    left alone: a failed one is retried by its owner, and one that is being processed gets its
    embeddings from the job that is running."""
    without_vector = exists().where(Chunk.book_id == Book.id, Chunk.embedding.is_(None))
    rows = await session.execute(
        select(Book.id, Book.title)
        .where(Book.status == BookStatus.READY, without_vector)
        .order_by(Book.created_at, Book.id)
    )
    return [(book_id, title) for book_id, title in rows]


async def embed_book(session_factory: async_sessionmaker[AsyncSession], book_id: uuid.UUID) -> int:
    """Embed every chunk of the book that has no vector yet; return how many. Each batch is
    committed as soon as it is stored, so after a failure the next run pays only for the rest.
    Raises LLMError, PipelineContractViolation or a database error; the book is never touched."""
    settings = get_settings()
    embed_texts = get_embed_texts()
    # Like the worker: the fake embedder with BOOKCRUNCH_EMBEDDINGS=fake, otherwise the real one,
    # which checks the book's cost limit and records the usage (step embed, without a job).
    embedder = get_embedder_override()
    if embedder is None:
        embedder = make_embedder(session_factory, book_id, None)

    async with session_factory() as session:
        todo = await chunks_without_embedding(session, book_id)
        await session.commit()  # ends the read, so no transaction is open during the calls
        for batch in embedding_batches(todo, EMBED_BATCH_SIZE, settings.embedding_batch_tokens):
            texts = [text for _chunk_id, text, _tokens in batch]
            vectors = await embed_texts(
                texts, embedder=embedder, model=settings.embedding_model, step=UsageStep.EMBED
            )
            validate_embeddings(vectors, len(texts))
            await store_vectors(session, batch, vectors)
            await session.commit()
    return len(todo)


async def embed_ready_books(session_factory: async_sessionmaker[AsyncSession]) -> BackfillResult:
    """Embed the missing chunks of every ready book, one book after another. A book that fails is
    reported and skipped; the others are still embedded."""
    async with session_factory() as session:
        books = await ready_books_without_embeddings(session)

    result = BackfillResult()
    for book_id, title in books:
        try:
            count = await embed_book(session_factory, book_id)
        except LLMError as error:
            logger.warning("Book %s not embedded: %s %s", book_id, error.code.value, error)
            result.failed.append((book_id, title, f"{error.code.value}: {error.message}"))
        except Exception as error:
            logger.exception("Book %s not embedded", book_id)
            result.failed.append((book_id, title, f"{type(error).__name__}: {error}"))
        else:
            logger.info("Book %s: %d chunks embedded", book_id, count)
            result.embedded.append((book_id, title, count))
    return result
