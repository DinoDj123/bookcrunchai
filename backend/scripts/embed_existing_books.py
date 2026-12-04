"""Give the ready books whose chunks have no embeddings their embeddings.

    docker compose exec worker python scripts/embed_existing_books.py

For books processed before the embedding stage existed, and after a change of EMBEDDING_MODEL
with the old vectors removed first (UPDATE chunks SET embedding = NULL), because vectors of
different models cannot be compared.

The script embeds the chunks itself (app.worker.backfill); the worker is not involved and no book
changes its status. A book whose embedding fails stays ready, with its summaries; questions about
it are refused until it has every vector. Run the script again to continue: embedded chunks are
skipped. Check the embedding model first: python scripts/llm_smoke.py embedding.
"""

import asyncio
import sys

from app.db.session import SessionLocal
from app.worker.backfill import embed_ready_books


async def main() -> int:
    result = await embed_ready_books(SessionLocal)
    if not result.embedded and not result.failed:
        print("No ready book is without embeddings.")
        return 0
    if result.embedded:
        print(f"Embedded {len(result.embedded)} book(s):")
        for book_id, title, count in result.embedded:
            print(f"  {book_id}  {title}  ({count} chunks)")
    if result.failed:
        print(f"Not embedded, still ready, run the script again later ({len(result.failed)}):")
        for book_id, title, reason in result.failed:
            print(f"  {book_id}  {title}  {reason}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
