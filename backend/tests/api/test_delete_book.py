"""Deleting a book (FR-015, TC-020): DELETE /api/v1/books/{id}. An own book goes with everything
made from it and its file; another user's book does not exist; a demo book or a book whose job is
running is refused and stays as it was."""

import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.models import Book, Chapter, Job, LlmUsage, Summary
from app.worker.tasks import process_book
from tests.api.test_library import add_book, add_usage, add_user

pytestmark = pytest.mark.anyio

BOOKS = "/api/v1/books"
EPUB = b"PK\x03\x04" + b"the rest of an epub file"


async def upload(client: AsyncClient) -> dict[str, Any]:
    response = await client.post(BOOKS, files={"file": ("book.epub", EPUB, "application/epub+zip")})
    assert response.status_code == 202, response.text
    body: dict[str, Any] = response.json()
    return body


async def count(session: AsyncSession, model: type) -> int:
    return await session.scalar(select(func.count()).select_from(model)) or 0


async def book_exists(session: AsyncSession, book_id: uuid.UUID | str) -> bool:
    return (
        await session.scalar(select(Book.id).where(Book.id == uuid.UUID(str(book_id)))) is not None
    )


@pytest.fixture
def storage(settings: Settings) -> Path:
    path = Path(settings.storage_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


async def test_own_book_is_deleted_with_everything_made_from_it(
    client: AsyncClient, registered: str, session: AsyncSession, storage: Path
) -> None:
    book = await add_book(session, registered, file_path="mine.epub")
    (storage / "mine.epub").write_bytes(EPUB)
    session.add(Chapter(book_id=book.id, position=1, title="One", kind="chapter", word_count=5))
    session.add(Summary(book_id=book.id, length="5min", language="en", status="ready"))
    session.add(Job(id=uuid.uuid4(), book_id=book.id, type="process_book", status="done"))
    add_usage(session, book, "map", (10, 5), "0.001")
    await session.flush()

    response = await client.delete(f"{BOOKS}/{book.id}")

    assert response.status_code == 204
    assert response.content == b""
    assert not await book_exists(session, book.id)
    for model in (Chapter, Summary, Job, LlmUsage):
        assert await count(session, model) == 0, model.__name__
    assert not (storage / "mine.epub").exists()
    assert (await client.get(f"{BOOKS}/{book.id}")).status_code == 404
    assert (await client.delete(f"{BOOKS}/{book.id}")).status_code == 404


async def test_another_users_book_does_not_exist(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    book = await add_book(session, await add_user(session))

    response = await client.delete(f"{BOOKS}/{book.id}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "BOOK_NOT_FOUND"
    assert await book_exists(session, book.id)


async def test_demo_book_cannot_be_deleted(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    demo = await add_book(session, await add_user(session), is_demo=True)

    response = await client.delete(f"{BOOKS}/{demo.id}")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DEMO_BOOK"
    assert await book_exists(session, demo.id)


@pytest.mark.parametrize("job_type", ["process_book", "generate_summary"])
async def test_book_with_a_running_job_is_not_deleted(
    client: AsyncClient, registered: str, session: AsyncSession, job_type: str
) -> None:
    book = await add_book(session, registered, status="ready")
    session.add(Job(id=uuid.uuid4(), book_id=book.id, type=job_type, status="running"))
    await session.flush()

    response = await client.delete(f"{BOOKS}/{book.id}")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "BOOK_BUSY"
    assert await book_exists(session, book.id)
    assert await count(session, Job) == 1


async def test_book_waiting_in_the_queue_is_deleted_and_the_worker_skips_its_job(
    client: AsyncClient,
    registered: str,
    session: AsyncSession,
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BOOKCRUNCH_PARSER", "fake")
    uploaded = await upload(client)
    assert uploaded["job"]["status"] == "queued"

    response = await client.delete(f"{BOOKS}/{uploaded['book']['id']}")

    assert response.status_code == 204
    assert await count(session, Book) == 0
    assert await count(session, Job) == 0
    assert list(Path(settings.storage_dir).iterdir()) == []
    # The queue still delivers the job; the worker finds nothing and does nothing.
    ctx = {"session_factory": session_factory, "storage_dir": settings.storage_dir, "job_try": 1}
    await process_book(ctx, uploaded["job"]["id"])
    assert await count(session, Book) == 0


async def test_book_whose_file_is_already_gone_is_deleted(
    client: AsyncClient, registered: str, session: AsyncSession
) -> None:
    book = await add_book(session, registered, file_path="never-stored.epub")

    response = await client.delete(f"{BOOKS}/{book.id}")

    assert response.status_code == 204
    assert not await book_exists(session, book.id)


async def test_the_same_file_can_be_uploaded_again_after_deleting_it(
    client: AsyncClient, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BOOKCRUNCH_PARSER", "fake")
    first = await upload(client)
    assert (await client.delete(f"{BOOKS}/{first['book']['id']}")).status_code == 204

    second = await upload(client)  # 202: a new book, not the deleted one

    assert second["book"]["id"] != first["book"]["id"]


async def test_unknown_book_is_not_found(client: AsyncClient, registered: str) -> None:
    response = await client.delete(f"{BOOKS}/{uuid.uuid4()}")
    assert response.status_code == 404


async def test_deleting_needs_a_session(client: AsyncClient, session: AsyncSession) -> None:
    book = await add_book(session, await add_user(session))

    response = await client.delete(f"{BOOKS}/{book.id}")

    assert response.status_code == 401
    assert await book_exists(session, book.id)
