"""LLM access for the pipeline and the API. Import from here:

from app.llm import LLMClient, LLMError, LLMErrorCode, LLMResult, make_llm_client
from app.llm import Embedder, EmbeddingResult, make_embedder
"""

from app.llm.base import Embedder, EmbeddingResult, LLMClient, LLMError, LLMErrorCode, LLMResult
from app.llm.factory import make_embedder, make_llm_client
from app.llm.fake import FakeLLMCall, FakeLLMClient

__all__ = [
    "Embedder",
    "EmbeddingResult",
    "FakeLLMCall",
    "FakeLLMClient",
    "LLMClient",
    "LLMError",
    "LLMErrorCode",
    "LLMResult",
    "make_embedder",
    "make_llm_client",
]
