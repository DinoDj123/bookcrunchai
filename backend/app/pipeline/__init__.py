"""Public entry point of the pipeline package (chunking, chapter notes, embeddings, questions).

The worker and the API import ONLY from here:

    from app.pipeline import get_chunk_chapter, get_write_chapter_notes, validate_chunks, ...

Which implementation is used is set by environment variables, like BOOKCRUNCH_PARSER:
    BOOKCRUNCH_CHUNKER     fake -> app.pipeline.fake.fake_chunk_chapter
                           real -> app.pipeline.chunking.chunk_chapter            (default)
    BOOKCRUNCH_NOTES       fake -> app.pipeline.fake.fake_write_chapter_notes
                           real -> app.pipeline.notes.write_chapter_notes         (default)
    BOOKCRUNCH_EMBEDDINGS  fake -> app.pipeline.fake.fake_embed_texts, and get_embedder_override()
                                   gives a FakeEmbedder
                           real -> app.pipeline.embedding.embed_texts, and
                                   get_embedder_override() gives None: use your own Embedder
                                                                                  (default)
    BOOKCRUNCH_QA          fake -> app.pipeline.fake.fake_answer_question
                           real -> app.pipeline.qa.answer_question                (default)
retrieve_passages() has no fake: it is one query on PostgreSQL with pgvector.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from .contract import (
    CITATION_MARKER,
    CONTRACT_VERSION,
    DEFAULT_CONTEXT_TOKENS,
    DEFAULT_NOTES_BUDGET_TOKENS,
    EMBED_BATCH_SIZE,
    EMBEDDING_DIMENSIONS,
    MAX_CHUNK_WORDS,
    MAX_NOTES_WORDS,
    NOTES_KINDS,
    PARAGRAPH_SEPARATOR,
    RETRIEVAL_K,
    TARGET_CHUNK_WORDS,
    AnswerDraft,
    AnswerQuestionFn,
    ChapterForNotes,
    ChunkChapterFn,
    ChunkDraft,
    CitationDraft,
    EmbedTextsFn,
    Passage,
    PipelineContractViolation,
    RetrievePassagesFn,
    WriteChapterNotesFn,
    estimate_tokens,
    needs_notes,
    validate_answer,
    validate_chapter_notes,
    validate_chunks,
    validate_embeddings,
)

if TYPE_CHECKING:
    from app.llm.base import Embedder  # Daris's pull request


def _implementation(variable: str) -> str:
    impl = os.getenv(variable, "real").strip().lower()
    if impl not in ("fake", "real"):
        raise ValueError(f"{variable} must be 'fake' or 'real', got {impl!r}")
    return impl


def get_chunk_chapter() -> ChunkChapterFn:
    if _implementation("BOOKCRUNCH_CHUNKER") == "fake":
        from .fake import fake_chunk_chapter

        return fake_chunk_chapter
    from .chunking import chunk_chapter

    return chunk_chapter


def get_write_chapter_notes() -> WriteChapterNotesFn:
    if _implementation("BOOKCRUNCH_NOTES") == "fake":
        from .fake import fake_write_chapter_notes

        return fake_write_chapter_notes
    from .notes import write_chapter_notes

    return write_chapter_notes


def get_embedder_override() -> Embedder | None:
    """A FakeEmbedder with BOOKCRUNCH_EMBEDDINGS=fake; None with real: then the caller uses its
    own Embedder (app.llm)."""
    if _implementation("BOOKCRUNCH_EMBEDDINGS") == "fake":
        from .fake import FakeEmbedder

        return FakeEmbedder()
    return None


def get_embed_texts() -> EmbedTextsFn:
    if _implementation("BOOKCRUNCH_EMBEDDINGS") == "fake":
        from .fake import fake_embed_texts

        return fake_embed_texts
    from .embedding import embed_texts

    return embed_texts


def get_retrieve_passages() -> RetrievePassagesFn:
    from .retrieval import retrieve_passages

    return retrieve_passages


def get_answer_question() -> AnswerQuestionFn:
    if _implementation("BOOKCRUNCH_QA") == "fake":
        from .fake import fake_answer_question

        return fake_answer_question
    from .qa import answer_question

    return answer_question


__all__ = [
    "CITATION_MARKER",
    "CONTRACT_VERSION",
    "DEFAULT_CONTEXT_TOKENS",
    "DEFAULT_NOTES_BUDGET_TOKENS",
    "EMBED_BATCH_SIZE",
    "EMBEDDING_DIMENSIONS",
    "MAX_CHUNK_WORDS",
    "MAX_NOTES_WORDS",
    "NOTES_KINDS",
    "PARAGRAPH_SEPARATOR",
    "RETRIEVAL_K",
    "TARGET_CHUNK_WORDS",
    "AnswerDraft",
    "AnswerQuestionFn",
    "ChapterForNotes",
    "ChunkChapterFn",
    "ChunkDraft",
    "CitationDraft",
    "EmbedTextsFn",
    "Passage",
    "PipelineContractViolation",
    "RetrievePassagesFn",
    "WriteChapterNotesFn",
    "estimate_tokens",
    "get_answer_question",
    "get_chunk_chapter",
    "get_embed_texts",
    "get_embedder_override",
    "get_retrieve_passages",
    "get_write_chapter_notes",
    "needs_notes",
    "validate_answer",
    "validate_chapter_notes",
    "validate_chunks",
    "validate_embeddings",
]
