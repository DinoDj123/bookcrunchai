"""answer_question(): an answer from the retrieved passages, with verified citations (FR-011).

A skeleton for pipeline contract 1.1; the implementation follows in its own pull request. Until
then the API uses BOOKCRUNCH_QA=fake.

Size of the request (docs/contracts/pipeline.md, section 12): the input budget is context_tokens
minus MAX_ANSWER_TOKENS minus CONTEXT_MARGIN_TOKENS, counted with estimate_tokens().
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .contract import DEFAULT_CONTEXT_TOKENS

if TYPE_CHECKING:
    from app.llm.base import LLMClient

    from .contract import AnswerDraft, Passage

MAX_ANSWER_TOKENS = 900  # max_tokens of the answer
CONTEXT_MARGIN_TOKENS = 300  # for the error of estimate_tokens()


async def answer_question(
    question: str,
    passages: tuple[Passage, ...],
    *,
    language: str,
    llm: LLMClient,
    model: str,
    context_tokens: int = DEFAULT_CONTEXT_TOKENS,
) -> AnswerDraft:
    raise NotImplementedError("answer_question() is not implemented yet: use BOOKCRUNCH_QA=fake")
