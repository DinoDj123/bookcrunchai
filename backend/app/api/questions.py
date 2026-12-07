"""Questions about a book (FR-011): ask one and get an answer with cited passages, or read the
history of the questions asked.

POST follows pipeline contract 1.1, section 13 (docs/contracts/pipeline.md): the question is
embedded, the nearest chunks of the book are retrieved, the model answers only from them, and the
answer is checked with validate_answer() before the question and its citations are stored. The
pipeline functions come only through the getters of app.pipeline, so BOOKCRUNCH_EMBEDDINGS=fake and
BOOKCRUNCH_QA=fake work without any model.

The book comes through get_readable_book: the user's own book or a demo book. A question is the
user's own, also on a demo book: GET lists only the questions this user asked. Every accepted
question counts against the user's question limit (QUESTION_RATE_LIMIT per hour); questions are
outside the cost limit per book (contract 13.7), so that limit is what bounds their cost.
"""

import logging
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import CurrentUser, ReadableBook, SessionDep, SettingsDep
from app.api.rate_limit import CounterDep, limit_questions
from app.api.summaries import book_not_ready
from app.core.config import Settings
from app.core.errors import AppError
from app.db.models import (
    Book,
    BookStatus,
    Chapter,
    Chunk,
    Citation,
    Language,
    Question,
    UsageStep,
)
from app.db.session import SessionLocal
from app.llm.base import Embedder, LLMClient, LLMError
from app.llm.factory import make_embedder, make_llm_client
from app.pipeline import (
    AnswerDraft,
    Passage,
    get_answer_question,
    get_embed_texts,
    get_embedder_override,
    get_retrieve_passages,
    validate_answer,
    validate_embeddings,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/books", tags=["questions"])

QUESTION_MAX_CHARS = 500  # questions.question is VARCHAR(500) (specification 6.2)
# GET returns at most this many questions: the latest ones, oldest first.
HISTORY_LIMIT = 100


class QuestionRequest(BaseModel):
    # Trimmed first, then 1-500 characters (specification 6.3); stored trimmed.
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=QUESTION_MAX_CHARS)
    ]
    language: Language  # the language of the answer, not of the question


class CitationOut(BaseModel):
    position: int  # the marker [position] in the answer
    chunk_id: uuid.UUID  # the passage to highlight in the chapter reader
    chapter_position: int  # the chapter to open (GET /books/{id}/chapters/{position})
    chapter_title: str
    quote: str  # verbatim from the passage
    page_start: int | None  # PDF only


class AnswerOut(BaseModel):
    id: uuid.UUID
    question: str
    answer: str  # with markers [1], [2] ...; or why the book does not answer the question
    answerable: bool  # False: the book does not answer it, and there are no citations
    citations: list[CitationOut]  # by position


class QuestionOut(AnswerOut):
    language: str
    created_at: datetime


class QuestionHistory(BaseModel):
    questions: list[QuestionOut]  # oldest first, at most HISTORY_LIMIT (the latest ones)


class QuestionModels:
    """The embedder and the LLM client for the questions about one book. A dependency, so that
    tests can replace the models. The clients record every call in llm_usage (step qa, no job)
    through sessions of their own, so the cost of a question is kept even when it fails."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    def embedder(self, book_id: uuid.UUID) -> Embedder:
        # The same embedder and model as the chunks of the book (contract 13.2): with
        # BOOKCRUNCH_EMBEDDINGS=fake both are the FakeEmbedder.
        override = get_embedder_override()
        if override is not None:
            return override
        return make_embedder(self._session_factory, book_id, None)

    def llm(self, book_id: uuid.UUID) -> LLMClient:
        return make_llm_client(self._session_factory, book_id, None)


def get_question_models() -> QuestionModels:
    return QuestionModels(SessionLocal)


QuestionModelsDep = Annotated[QuestionModels, Depends(get_question_models)]


def not_indexed() -> AppError:
    """A ready book with a chunk that has no embedding: processed before the embedding stage
    existed, or not yet embedded again after a change of the embedding model. Retrieval would
    simply not see those chunks, and the answer could wrongly be "the book does not answer this",
    so the question is refused instead."""
    return AppError(
        409, "BOOK_NOT_READY", "The book is not ready for questions yet. Try again later."
    )


async def has_chunks_without_embedding(session: AsyncSession, book_id: uuid.UUID) -> bool:
    missing = await session.scalar(
        select(Chunk.id).where(Chunk.book_id == book_id, Chunk.embedding.is_(None)).limit(1)
    )
    return missing is not None


async def book_is_gone(session: AsyncSession, book_id: uuid.UUID) -> bool:
    # Asked from the database, not with session.get(): the session still holds the Book it loaded
    # at the start of the request.
    return await session.scalar(select(Book.id).where(Book.id == book_id)) is None


async def answer(
    session: AsyncSession,
    models: QuestionModels,
    settings: Settings,
    book_id: uuid.UUID,
    body: QuestionRequest,
) -> tuple[AnswerDraft, tuple[Passage, ...]]:
    """Embed, retrieve, answer (contract 13.2-13.5). Commits the session's read transaction after
    retrieval, so nothing is held open while the model writes the answer."""
    vectors = await get_embed_texts()(
        [body.question],
        embedder=models.embedder(book_id),
        model=settings.embedding_model,
        step=UsageStep.QA,  # the cost of the embedding belongs to the question
    )
    validate_embeddings(vectors, 1)

    # retrieve_passages() sets hnsw.iterative_scan with SET LOCAL, so it runs inside a
    # transaction (the session's automatic one), which is ended right after it.
    passages = await get_retrieve_passages()(session, book_id=book_id, query_vector=vectors[0])
    await session.commit()  # nothing was written; this only ends the transaction

    draft = await get_answer_question()(
        body.question,
        passages,
        language=body.language,
        llm=models.llm(book_id),
        model=settings.llm_model_strong,
        context_tokens=settings.llm_context_tokens,
    )
    validate_answer(draft, passages)
    return draft, passages


@router.post("/{book_id}/questions")
async def ask_question(
    body: QuestionRequest,
    book: ReadableBook,
    user: CurrentUser,
    session: SessionDep,
    settings: SettingsDep,
    counter: CounterDep,
    models: QuestionModelsDep,
) -> AnswerOut:
    """Ask a question about the book; the answer comes only from its passages and cites them.

    200 with the answer, also when the book does not answer the question (answerable false, no
    citations). 409 BOOK_NOT_READY until the book is processed and every passage has an
    embedding; 429 RATE_LIMITED after QUESTION_RATE_LIMIT questions in an hour; 502
    LLM_UNAVAILABLE when the model cannot be reached now (the user may ask again); 404
    BOOK_NOT_FOUND also when the book is deleted while the answer is written. Nothing is stored
    when the question fails.
    """
    user_id, book_id = user.id, book.id  # read now: the commits below end the transaction
    if book.status != BookStatus.READY:
        raise book_not_ready()
    if await has_chunks_without_embedding(session, book_id):
        raise not_indexed()
    # The checks above only read. Ended here, so no transaction is open during the network calls
    # that follow (Redis, then the models).
    await session.commit()
    await limit_questions(counter, settings, user_id)

    try:
        draft, passages = await answer(session, models, settings, book_id, body)
    except LLMError as error:
        # Decided by retryable, not by the code (contract 13.6).
        if error.retryable:
            logger.warning("Question about book %s: model unavailable: %s", book_id, error)
            raise AppError(
                502, "LLM_UNAVAILABLE", "The answer could not be written now. Try again."
            ) from error
        # Trying again will not help: a bad key, an unknown model, a request the model refuses.
        logger.error("Question about book %s: model request failed: %s", book_id, error)
        raise AppError(502, error.code.value, "The answer could not be written.") from error
    except Exception as error:
        # A model call writes its llm_usage row for this book, in a session of its own. When the
        # owner deletes the book while the model works, the database refuses that row
        # (llm_usage.book_id), and the book is simply not there any more.
        if isinstance(error, IntegrityError) and await book_is_gone(session, book_id):
            raise AppError(404, "BOOK_NOT_FOUND", "Book not found.") from error
        # PipelineContractViolation or anything else: a bug, most likely in the pipeline (Track
        # A). The text of the question is not logged (specification 4.2).
        logger.exception("Question about book %s failed", book_id)
        raise AppError(500, "INTERNAL_ERROR", "Something went wrong.") from error

    question_id = uuid.uuid4()
    for warning in draft.warnings:
        logger.info("Question %s: %s", question_id, warning)

    # The question and its citations in one transaction (contract 13.5). The question is flushed
    # first: the citations' foreign key needs its row.
    session.add(
        Question(
            id=question_id,
            book_id=book_id,
            user_id=user_id,
            question=body.question,
            answer=draft.answer,
            language=body.language,
            answerable=draft.answerable,
        )
    )
    try:
        await session.flush()
        session.add_all(
            Citation(
                book_id=book_id,
                question_id=question_id,
                chunk_id=citation.chunk_id,
                position=citation.position,
                quote=citation.quote,
            )
            for citation in draft.citations
        )
        await session.commit()
    except IntegrityError as error:
        # The book (and with it its chunks) was deleted while the model was answering.
        await session.rollback()
        raise AppError(404, "BOOK_NOT_FOUND", "Book not found.") from error

    by_chunk = {passage.chunk_id: passage for passage in passages}
    return AnswerOut(
        id=question_id,
        question=body.question,
        answer=draft.answer,
        answerable=draft.answerable,
        citations=[
            CitationOut(
                position=citation.position,
                chunk_id=citation.chunk_id,
                chapter_position=by_chunk[citation.chunk_id].chapter_position,
                chapter_title=by_chunk[citation.chunk_id].chapter_title,
                quote=citation.quote,
                page_start=by_chunk[citation.chunk_id].page_start,
            )
            for citation in sorted(draft.citations, key=lambda citation: citation.position)
        ],
    )


@router.get("/{book_id}/questions")
async def list_questions(
    book: ReadableBook, user: CurrentUser, session: SessionDep
) -> QuestionHistory:
    """The questions this user asked about the book, with their answers and citations: the latest
    HISTORY_LIMIT, oldest first, as a conversation is read. Questions of other users, also on a
    demo book, are not shown."""
    latest = await session.scalars(
        select(Question)
        .where(Question.book_id == book.id, Question.user_id == user.id)
        .order_by(Question.created_at.desc(), Question.id.desc())
        .limit(HISTORY_LIMIT)
    )
    questions = list(reversed(latest.all()))

    citations: dict[uuid.UUID, list[CitationOut]] = {question.id: [] for question in questions}
    if questions:
        rows = await session.execute(
            select(
                Citation.question_id,
                Citation.position,
                Citation.chunk_id,
                Chapter.position,
                Chapter.title,
                Citation.quote,
                Chunk.page_start,
            )
            .join(Chunk, Chunk.id == Citation.chunk_id)
            .join(Chapter, Chapter.id == Chunk.chapter_id)
            .where(Citation.question_id.in_(citations))
            .order_by(Citation.question_id, Citation.position)
        )
        for question_id, position, chunk_id, chapter_position, title, quote, page in rows:
            citations[question_id].append(
                CitationOut(
                    position=position,
                    chunk_id=chunk_id,
                    chapter_position=chapter_position,
                    chapter_title=title,
                    quote=quote,
                    page_start=page,
                )
            )

    return QuestionHistory(
        questions=[
            QuestionOut(
                id=question.id,
                question=question.question,
                answer=question.answer,
                answerable=question.answerable,
                language=question.language,
                created_at=question.created_at,
                citations=citations[question.id],
            )
            for question in questions
        ]
    )
