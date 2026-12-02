"""Embeddings for books that became ready before the embedding stage existed (FR-010).

Their chunks have no vectors, so a question about them would find no passage (FR-011).
queue_books_without_embeddings() hands such books to process_book again. The worker continues
where a book stands (app.worker.tasks): nothing is parsed or chunked again and no notes are
written again, so it only embeds, and the book costs only its embeddings.

Run by hand, once after the stage is deployed and after a change of EMBEDDING_MODEL (with the old
vectors set to NULL first): scripts/embed_existing_books.py.
"""

import logging

from arq.connections import ArqRedis
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Book, BookStatus, Chunk, Job, JobStatus, JobType
from app.worker.queue import enqueue_job

logger = logging.getLogger(__name__)


async def queue_books_without_embeddings(session: AsyncSession, queue: ArqRedis) -> list[Book]:
    """Queue the process_book job of every ready book that has a chunk without an embedding, and
    return those books. Books that are not ready are left alone: a failed one is retried by its
    owner, and one that is being processed gets its embeddings from the job that is running.

    The book stays ready until the worker starts on it. If its embedding then fails, the book
    fails like any other (with the job's error code) and can be retried; nothing is lost.
    """
    without_vector = exists().where(Chunk.book_id == Book.id, Chunk.embedding.is_(None))
    books = await session.scalars(
        select(Book)
        .where(Book.status == BookStatus.READY, without_vector)
        .order_by(Book.created_at)
    )
    queued: list[Book] = []
    for book in list(books):
        job = await session.scalar(
            select(Job)
            .where(Job.book_id == book.id, Job.type == JobType.PROCESS_BOOK)
            .order_by(Job.created_at.desc())
            .limit(1)
        )
        if job is None or job.status != JobStatus.DONE:
            logger.warning("Book %s is ready but has no finished process_book job", book.id)
            continue

        # The job is queued again under its own ID, as a retry does (app.api.books): the worker
        # skips a job that is done, so it must say "queued", and that must be committed before
        # the worker can look for it.
        before = (job.status, job.stage, job.progress)
        job.status, job.stage, job.progress = JobStatus.QUEUED, None, 0
        await session.commit()
        try:
            accepted = await enqueue_job(queue, job)
        except Exception:
            logger.exception("Job %s could not be queued", job.id)
            accepted = False
        if accepted:
            queued.append(book)
        else:
            # Back to done: a job that says "queued" with nobody to run it would never end.
            job.status, job.stage, job.progress = before
            await session.commit()
    return queued
