"""Mark `ready` books that were never chunked or have chapters without notes as failed (issue #32).

Until 28.11.2026 process_book only parsed a book and then marked it `ready`. Such a book has no
chunks and no chapter notes, so every summary of it fails with NO_CHAPTER_NOTES, and it could not
be processed again: POST /books/{id}/retry takes only a failed book, and uploading the same file
again returns the existing book.

No table changes, only rows: the book becomes `failed` and its latest process_book job gets the
message that GET /books/{id} shows. The owner then presses Retry, and process_book does what is
missing (it parses and chunks a book without chunks, and writes only the notes that are missing).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CODE = "BOOK_NEEDS_REPROCESSING"
MESSAGE = (
    "This book was processed by an earlier version of bookcrunch and has no chapter notes. "
    "Press Retry to process it again."
)

# What `ready` means today: the book has chunks, and every chapter that gets notes has them. The
# kinds are written out (NOTES_KINDS of the pipeline contract on 06.12.2026): a migration must
# keep doing the same thing when the application code changes later.
MARK_BOOKS = """
    UPDATE books
    SET status = 'failed', error_code = :code
    WHERE status = 'ready'
      AND (
        NOT EXISTS (SELECT 1 FROM chunks WHERE chunks.book_id = books.id)
        OR EXISTS (
          SELECT 1 FROM chapters
          WHERE chapters.book_id = books.id
            AND chapters.kind IN ('chapter', 'front_matter')
            AND chapters.notes IS NULL
        )
      )
"""

# The latest process_book job of each of those books: Retry queues that job again, and its message
# is the one shown for a failed book. Only this migration sets this code, so the code finds them.
MARK_JOBS = """
    UPDATE jobs
    SET status = 'failed',
        error_code = :code,
        error_message = :message,
        finished_at = COALESCE(finished_at, now())
    WHERE id IN (
      SELECT DISTINCT ON (jobs.book_id) jobs.id
      FROM jobs
      JOIN books ON books.id = jobs.book_id
      WHERE books.status = 'failed'
        AND books.error_code = :code
        AND jobs.type = 'process_book'
      ORDER BY jobs.book_id, jobs.created_at DESC
    )
"""


def upgrade() -> None:
    op.execute(sa.text(MARK_BOOKS).bindparams(code=CODE))
    op.execute(sa.text(MARK_JOBS).bindparams(code=CODE, message=MESSAGE))


def downgrade() -> None:
    # Nothing to undo: there are no table changes, and a book marked here is not made `ready`
    # again, because it still cannot get a summary. It stays failed until it is retried.
    pass
