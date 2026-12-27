"""Non-secret provider configuration and fixed LangChain transports."""

import os
import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Literal, NamedTuple, Self

import httpx
from pydantic import BaseModel, ConfigDict, SecretStr, model_validator

DIRECT = "https://api.openai.com/v1"
ROUTER = "https://openrouter.ai/api/v1"
DEFAULT_DIRECT = "gpt-5.4-mini"
DEFAULT_ROUTER = "openai/gpt-4.1-mini"
# Use an upper bound for both 1M-context models when reserving input cost.
ROUTER_CONTEXT = 1_050_000


SearchProvider = Literal["tavily", "exa", "context"]
SEARCH_LABELS: dict[SearchProvider, str] = {"tavily": "Tavily", "exa": "Exa", "context": "Context.dev"}
SEARCH_KEYS: dict[SearchProvider, str] = {
    "tavily": "TAVILY_API_KEY",
    "exa": "EXA_API_KEY",
    "context": "CONTEXT_DEV_API_KEY",
}


def configured_search(config: Mapping[str, str | None]) -> SearchProvider:
    """A newly added provider should not silently change existing billing accounts."""
    name = (os.getenv("SEARCH_PROVIDER") or config.get("SEARCH_PROVIDER") or "").strip().lower()
    if not name:
        priority: tuple[SearchProvider, ...] = ("exa", "tavily", "context")
        for provider in priority:
            variable = SEARCH_KEYS[provider]
            if (os.getenv(variable) or config.get(variable) or "").strip():
                return provider
        return "tavily"
    if name in ("context", "context.dev", "context_dev"):
        return "context"
    if name == "exa":
        return "exa"
    if name == "tavily":
        return "tavily"
    raise ValueError("Set SEARCH_PROVIDER to exa, tavily or context.")


class Rates(NamedTuple):
    prompt: Decimal
    completion: Decimal


# Explicit per-million ceilings, not a live quote or an invoice.
ROUTER_RATES = {
    DEFAULT_ROUTER: Rates(Decimal("0.40"), Decimal("1.60")),
    "openai/gpt-4.1-nano": Rates(Decimal("0.10"), Decimal("0.40")),
}


class ModelRoute(BaseModel):
    """Safe to include in a policy or export. Never include keys or arbitrary URLs."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    provider: Literal["openai", "openrouter"] = "openai"
    model: str = DEFAULT_DIRECT

    @model_validator(mode="after")
    def check_model(self) -> Self:
        if self.router:
            if self.model not in ROUTER_RATES:
                raise ValueError("Unsupported OPENROUTER_MODEL.")
        elif not re.fullmatch(r"(?!sk-)[a-zA-Z0-9][a-zA-Z0-9._:-]{0,119}", self.model):
            raise ValueError("Invalid OPENAI_MODEL.")
        return self

    @property
    def router(self) -> bool:
        return self.provider == "openrouter"

    @property
    def label(self) -> str:
        return "OpenRouter" if self.router else "OpenAI"

    @property
    def key_name(self) -> str:
        return self.provider.upper() + "_API_KEY"

    @property
    def endpoint(self) -> str:
        return ROUTER + "/chat/completions" if self.router else DIRECT + "/responses"

    def parameters(self) -> dict:
        if not self.router:
            return {}
        rates = ROUTER_RATES[self.model]
        return {
            "provider": {
                "require_parameters": True,
                "allow_fallbacks": False,
                "max_price": {
                    "prompt": float(rates.prompt),
                    "completion": float(rates.completion),
                    "request": 0,
                },
            }
        }


def configured(config: Mapping[str, str | None], provider: str = "") -> ModelRoute:
    def setting(key: str, default: str) -> str:
        return (os.getenv(key) or config.get(key) or default).strip()

    name = provider or setting("LLM_PROVIDER", "openai").lower()
    if name == "openrouter":
        return ModelRoute(provider="openrouter", model=setting("OPENROUTER_MODEL", DEFAULT_ROUTER))
    if name == "openai":
        return ModelRoute(model=setting("OPENAI_MODEL", DEFAULT_DIRECT))
    raise ValueError("Set LLM_PROVIDER to openai or openrouter.")


def chat_model(route: ModelRoute, key: str, http: httpx.Client | None, *, timeout: int, output: int):
    """Use the existing synchronous, metered LangChain adapter for both protocols."""
    from langchain_openai import ChatOpenAI

    options: dict = {"http_client": http} if http is not None else {}
    if route.router:
        options["extra_body"] = route.parameters()
    else:
        options["store"] = False
    return ChatOpenAI(
        model=route.model,
        api_key=SecretStr(key),
        base_url=ROUTER if route.router else DIRECT,
        use_responses_api=not route.router,
        max_completion_tokens=output,
        max_retries=0,
        timeout=timeout,
        streaming=False,
        cache=False,
        **options,
    )
