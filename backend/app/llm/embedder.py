"""The real embedder: bge-m3 behind the embeddings endpoint of an OpenAI-compatible API (FR-010).

The same server, key and SDK as the LLM client (app.llm.client), and the same three steps around
every call: the cost limit, the retries and the llm_usage row. Locally the server is Ollama
(ollama pull bge-m3), on the demo host OpenRouter (specification 5.5).

OpenRouter serves one model from several providers, and their vectors for the same text are not
guaranteed to be the same (other precision, other settings of the server). The chunks of a book
and the questions about it must be embedded by the same one, so the provider can be fixed
(EMBEDDING_PROVIDER). It is then the only one tried: if it is down the call fails, rather than
quietly taking vectors from another provider.
"""

import logging
from collections.abc import Sequence
from typing import Any

from app.db.models import UsageStep
from app.llm.base import EmbeddingResult
from app.llm.client import OpenAICompatibleClient
from app.llm.pricing import cost_usd

logger = logging.getLogger(__name__)


class OpenAICompatibleEmbedder(OpenAICompatibleClient):
    def __init__(self, *, provider: str | None = None, **shared: Any) -> None:
        """shared: the arguments of OpenAICompatibleClient."""
        super().__init__(**shared)
        self._provider = provider

    async def embed(self, *, step: UsageStep, model: str, texts: Sequence[str]) -> EmbeddingResult:
        price = self._price(model)
        request: dict[str, Any] = {
            "model": model,
            "input": list(texts),
            # Asked for explicitly: left out, the SDK asks for base64, which not every
            # OpenAI-compatible server knows.
            "encoding_format": "float",
        }
        if self._provider:
            # OpenRouter's routing field. Sent only when a provider is set: other servers
            # (Ollama) do not know it.
            request["extra_body"] = {
                "provider": {"order": [self._provider], "allow_fallbacks": False}
            }

        async def send() -> Any:  # openai.types.CreateEmbeddingResponse
            return await self._sdk.embeddings.create(**request)

        async with self._semaphore:
            await self._check_cost_limit(step)
            response = await self._call_with_retries(send, _has_no_vectors)

        # Some servers leave out the usage; the call is then recorded with zero tokens.
        input_tokens = response.usage.prompt_tokens if response.usage else 0
        if response.usage is None:
            logger.warning("The embedding server returned no token usage for model %s", model)
        cost = cost_usd(price, input_tokens, 0)
        await self._record_usage(step, model, input_tokens, 0, cost)

        # Every vector says which text it belongs to; the order of the answer is not relied on.
        data = sorted(response.data, key=lambda item: item.index)
        return EmbeddingResult(
            vectors=tuple(tuple(item.embedding) for item in data),
            model=model,
            input_tokens=input_tokens,
            cost_usd=cost,
        )


def _has_no_vectors(response: Any) -> bool:
    """A router may answer 200 with an error in the body when its provider failed; the SDK then
    returns an answer without data. Asked for again, like a 5xx."""
    return not response.data
