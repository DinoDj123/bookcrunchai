"""Application settings, read from environment variables (see .env.example in the repo root)."""

from decimal import Decimal
from functools import lru_cache
from typing import Self

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_JWT_SECRET_LENGTH = 32
DEFAULT_LLM_BASE_URL = "http://localhost:11434/v1"  # Ollama on this machine


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "local"  # local | production
    # What the proxy serves (proxy/Caddyfile): ":80" locally. On Railway the backend service sets
    # ENVIRONMENT=production instead (docs/deploy.md).
    site_address: str = ":80"

    # postgresql+asyncpg://user:password@host:5432/dbname. A plain postgresql:// URL, as Railway
    # gives it, is accepted too and gets the asyncpg driver.
    database_url: str = "postgresql+asyncpg://bookcrunch:bookcrunch@localhost:5432/bookcrunch"
    redis_url: str = "redis://localhost:6379/0"

    @field_validator("database_url")
    @classmethod
    def use_the_asyncpg_driver(cls, value: str) -> str:
        for plain in ("postgresql://", "postgres://"):
            if value.startswith(plain):
                return "postgresql+asyncpg://" + value.removeprefix(plain)
        return value

    # Uploaded book files (FR-002). A Docker volume in Compose.
    storage_dir: str = "./storage"
    # Largest accepted book file (FR-002). The proxy has the same limit (proxy/Caddyfile).
    max_upload_bytes: int = 50 * 1024 * 1024

    # Open-weight models behind an OpenAI-compatible API (app.llm, specification 5.3): Ollama
    # locally (the default), a hosted provider on the demo host. The key is only needed by
    # hosted providers.
    llm_base_url: str = DEFAULT_LLM_BASE_URL
    llm_api_key: str | None = None
    # A smaller, faster model for chapter notes, a stronger one for the book summary and questions
    # (specification 9). Names as the server knows them. Every model used needs a price in
    # config/prices.json (0 for a model that costs nothing).
    llm_model_fast: str = "gemma3:4b"
    llm_model_strong: str = "gemma3:12b"
    # No new LLM call for a book that has already cost this much (FR-017): a fuse against a loop
    # or a wrongly priced model, not a price. Set from the first measurements (30.11.2026, Gemma 4
    # through OpenRouter): a book of 47,600 words cost about 0.013 USD with one summary, and the
    # largest test book with all four summaries is estimated at 0.10 USD (specification Appendix D).
    # The sum covers what processing the book cost (notes, embeddings, summaries); questions (step
    # qa) are outside it and limited by QUESTION_RATE_LIMIT instead (pipeline contract 13.7).
    book_cost_limit_usd: Decimal = Decimal("0.35")
    # Parallel LLM requests in one worker process, over all its jobs.
    llm_max_concurrency: int = 5
    # One attempt of one LLM request; a call is tried up to 3 times.
    llm_timeout_seconds: float = 180
    # Input of one chapter notes request in estimated tokens (FR-007, pipeline contract 6.3); a
    # longer chapter is split into sections. The default (DEFAULT_NOTES_BUDGET_TOKENS of the
    # contract) leaves room for the prompt and the answer in a model context of 8,192 tokens.
    notes_budget_tokens: int = 6000
    # Context of the models in tokens. A book summary request (FR-008) is sized so that its input
    # (at most NOTES_BUDGET_TOKENS) and the longest answer it may get both fit into it.
    llm_context_tokens: int = 8192

    # The embedding model (FR-010), served by the same server and key as the LLM. The default is
    # the name Ollama knows BAAI bge-m3 by; through OpenRouter it is baai/bge-m3. It needs a price
    # in config/prices.json too. Vectors of different models cannot be compared: after changing
    # the model, the books embedded before must be embedded again.
    embedding_model: str = "bge-m3"
    # OpenRouter only: the one provider that serves the embedding model (for example DeepInfra),
    # so the chunks of a book and the questions about it get their vectors from the same server
    # (app.llm.embedder). Empty: the server decides; Ollama has no providers.
    embedding_provider: str | None = None
    # The texts of one embeddings request together, in estimated tokens (chunks.token_count). The
    # worker sends at most 32 chunks per request (pipeline contract), which can be 16,000 tokens;
    # OpenRouter's DeepInfra endpoint refuses a request over the model's context of 8,192 tokens
    # with 404 "No endpoints found" (measured 02.12.2026: 7,943 tokens pass, 9,873 do not). 6,000
    # leaves room for the error of the estimate, which is larger for Montenegrin text.
    embedding_batch_tokens: int = 6000

    # Rate limits (section 4.2, app.api.rate_limit): login attempts per client address per minute,
    # uploads per user per hour.
    login_rate_limit: int = 10
    register_rate_limit: int = 5  # registrations per client address per minute
    upload_rate_limit: int = 20
    summary_rate_limit: int = 20  # summary jobs started per user per hour
    # Questions per user per hour (FR-011). Questions are outside the cost limit per book, so this
    # is their cost limit: one costs at most about 0.004 USD with google/gemma-4-31b-it (about
    # 7,000 input and 900 output tokens), so 30 an hour are at most about 0.12 USD per user.
    question_rate_limit: int = 30

    # Signs the session JWT (section 7.3). Must be overridden outside local development.
    jwt_secret: str = "change-me-local-only"

    @field_validator("llm_base_url", mode="before")
    @classmethod
    def empty_llm_base_url_means_the_default(cls, value: object) -> object:
        """.env.example leaves LLM_BASE_URL empty: then Ollama on this machine is used."""
        return value or DEFAULT_LLM_BASE_URL

    @field_validator("embedding_provider", mode="before")
    @classmethod
    def empty_embedding_provider_means_none(cls, value: object) -> object:
        """.env.example leaves EMBEDDING_PROVIDER empty."""
        return value or None

    @property
    def is_local(self) -> bool:
        """Local development: plain HTTP on this machine. ENVIRONMENT alone is not trusted,
        because a host set up from .env.example still says "local"; a site address with a domain
        name means the application is reachable by others."""
        address = self.site_address.removeprefix("https://").removeprefix("http://")
        host = address.split(":")[0]
        return self.environment == "local" and host in ("", "localhost", "127.0.0.1")

    @model_validator(mode="after")
    def deployed_application_needs_a_real_secret(self) -> Self:
        """Anyone who knows the secret can sign a session for any user, so outside local
        development the application must not start with the default or a guessable one."""
        weak = len(self.jwt_secret) < MIN_JWT_SECRET_LENGTH or self.jwt_secret.startswith(
            "change-me"
        )
        if weak and not self.is_local:
            raise ValueError(
                f"JWT_SECRET must be a random string of at least {MIN_JWT_SECRET_LENGTH} "
                "characters outside local development (see .env.example)"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
