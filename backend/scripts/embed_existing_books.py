"""Give the books that were processed before the embedding stage existed their embeddings.

    docker compose exec worker python scripts/embed_existing_books.py

Every ready book that has a chunk without an embedding is handed to the worker again
(app.worker.backfill). The worker only embeds: nothing is parsed again and no chapter notes are
written again. Follow it in the worker's log or on the book's page.

Check the embedding model first (python scripts/llm_smoke.py embedding): a book whose embedding
fails becomes "failed" until it is retried. Run it again after a change of EMBEDDING_MODEL, with
the old vectors removed first (UPDATE chunks SET embedding = NULL), because vectors of different
models cannot be compared. Running it twice does no harm: embedded books are skipped.
"""

import asyncio
import sys

from app.db.session import SessionLocal
from app.worker.backfill import queue_books_without_embeddings
from app.worker.queue import create_redis_pool


async def main() -> int:
    queue = await create_redis_pool()
    try:
        async with SessionLocal() as session:
            books = await queue_books_without_embeddings(session, queue)
    finally:
        await queue.aclose()
    if not books:
        print("No ready book is without embeddings (or the queue took none; see the log).")
        return 0
    print(f"Queued {len(books)} book(s) for embedding:")
    for book in books:
        print(f"  {book.id}  {book.title}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
