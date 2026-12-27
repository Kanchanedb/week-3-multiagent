"""Run one small live request per selected provider. Never print credentials."""

import argparse
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import openai
from dotenv import dotenv_values
from tavily import TavilyClient, errors

from marketlens.context_dev import ContextClient
from marketlens.exa import ExaClient
from marketlens.providers import (
    DEFAULT_DIRECT,
    ROUTER,
    SEARCH_KEYS,
    SEARCH_LABELS,
    ModelRoute,
    configured,
    configured_search,
)
from marketlens.search import screened_source

ENV_FILE = Path(__file__).resolve().with_name(".env")
DEFAULT_MODEL = DEFAULT_DIRECT
LABELS: dict[str, str] = dict(SEARCH_LABELS.items(), openai="OpenAI", openrouter="OpenRouter")
KEYS: dict[str, str] = dict(SEARCH_KEYS.items(), openai="OPENAI_API_KEY", openrouter="OPENROUTER_API_KEY")
QUERY = "Asana project management software alternatives for small teams"
CONTEXT_PAGE = "https://asana.com/pricing"


class UnexpectedReply(Exception):
    """A safe description of a response that failed validation."""


def check_openai(key: str, model: str, *, auth_only: bool = False) -> str:
    # Use the official endpoint even if a local proxy URL is configured elsewhere.
    with (
        httpx.Client(timeout=20, follow_redirects=False) as transport,
        openai.OpenAI(
            http_client=transport,
            api_key=key,
            base_url="https://api.openai.com/v1",
            timeout=20,
            max_retries=0,
        ) as client,
    ):
        if auth_only:
            if client.models.retrieve(model).id != model:
                raise UnexpectedReply("The model lookup returned a different model ID.")
            return "Authenticated model lookup succeeded. No text generated."
        response = client.responses.create(
            model=model,
            input="Reply with only the word OK.",
            max_output_tokens=32,
            store=False,
        )
    if response.status != "completed" or response.output_text.strip().upper() != "OK":
        raise UnexpectedReply("The model responded but did not return the expected OK.")
    return "The model replied OK."


def check_router(key: str, route: ModelRoute, *, auth_only: bool) -> str:
    """The key endpoint is separate from text generation. Never log the reply."""
    with httpx.Client(
        headers={"Authorization": f"Bearer {key}"}, timeout=20, follow_redirects=False, trust_env=False
    ) as client:
        if auth_only:
            response = client.get(ROUTER + "/key")
            response.raise_for_status()
            if not isinstance(response.json().get("data"), dict):
                raise UnexpectedReply("Invalid key metadata response.")
            return "Key authenticated. No text generated or search made."
        response = client.post(
            route.endpoint,
            json={
                "model": route.model,
                "messages": [{"role": "user", "content": "Reply with only the word OK."}],
                "max_completion_tokens": 32,
                **route.parameters(),
            },
        )
        response.raise_for_status()
        message = response.json()["choices"][0]["message"]
        if message["content"].strip().upper() != "OK":
            raise UnexpectedReply("The model did not return the expected OK.")
    return "The model replied OK."


def _search_hosts(response: dict, key: str) -> list[str]:
    hits = []
    for item in response.get("results") or []:
        if source := screened_source(item, "discovery", key):
            hits.append(urlsplit(source.url).hostname or "")
    if not hits:
        raise UnexpectedReply("The search returned no usable links with excerpts.")
    return hits


def check_exa(key: str) -> str:
    with ExaClient(api_key=key) as client:
        response = client.search(query=QUERY, max_results=1, topic="general", timeout=10)
    _search_hosts(response, key)
    return "Asana search returned a usable link with an excerpt."


def check_context(key: str, *, scrape: bool = False) -> str:
    """Each explicit probe makes one call. A search never follows a result link."""
    with ContextClient(api_key=key) as client:
        if scrape:
            response = client.scrape(url=CONTEXT_PAGE, timeout=20)
            rows = response.get("results") or []
            page = screened_source(rows[0], "pricing", key) if len(rows) == 1 else None
            if not page or page.url != CONTEXT_PAGE:
                raise UnexpectedReply("The scrape returned no usable text for the requested page.")
            return "Asana pricing page returned usable text."
        response = client.search(query=QUERY, max_results=1, topic="general", timeout=10)
    _search_hosts(response, key)
    return "Asana search returned a usable link with an excerpt."


def check_tavily(key: str) -> str:
    # Passing an empty string explicitly selects the SDK's keyless mode.
    with TavilyClient(api_key=key) as client:
        client.session.max_redirects = 0
        response = client.search(
            query=QUERY, search_depth="basic", max_results=3, include_answer=False, timeout=20
        )
    hits = _search_hosts(response, key)
    return f"Asana search returned {len(hits)} usable links from {', '.join(hits)}."


def explain_error(exc: Exception, provider: str = "") -> str:
    # Provider errors can contain part of a submitted key. Never echo their text.
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if provider in ("context", "exa"):
            label = LABELS[provider]
            return {
                401: f"{label} rejected the key. Check {KEYS[provider]}.",
                402: f"Check {label} credits and spending limits.",
                403: f"Check {label} key permissions.",
                429: f"{label} rate limit reached. Try later.",
            }.get(status, f"{label} returned HTTP {status}. Check the service and account settings.")
        return {
            401: "OpenRouter rejected the key. Check OPENROUTER_API_KEY.",
            402: "Check OpenRouter credits and the key spending limit.",
            403: "OpenRouter access blocked. Check permissions and budget settings.",
            429: "OpenRouter rate limit reached. Try later.",
        }.get(status, f"OpenRouter returned HTTP {status}. Check model availability and rate ceilings.")
    if isinstance(exc, UnexpectedReply):
        return str(exc)
    if isinstance(exc, (openai.AuthenticationError, errors.InvalidAPIKeyError)):
        return "Key rejected. Check the matching entry in .env."
    if isinstance(exc, (openai.NotFoundError, openai.PermissionDeniedError)):
        return "Check model access, project permissions and OPENAI_MODEL."
    if isinstance(exc, errors.TavilyKeylessLimitError):
        return "Keyless limit reached. Use a Tavily key or try later."
    if isinstance(exc, errors.ForbiddenError):
        return "Check Tavily account permissions and usage limits."
    if isinstance(exc, openai.RateLimitError):
        if exc.code in {
            "organization_spend_limit_exceeded",
            "project_spend_limit_exceeded",
            "api_key_spend_limit_exceeded",
            "organization_usage_limit_exceeded",
            "credit_balance_exhausted",
        }:
            return f"HTTP 429 ({exc.code}). Check the corresponding API balance or limit."
        if exc.code == "rate_limit_exceeded":
            return "HTTP 429 (rate_limit_exceeded). Wait before retrying."
        if exc.code == "insufficient_quota" or exc.type == "insufficient_quota":
            return "HTTP 429 (insufficient_quota). Check API billing and usage limits."
        return "HTTP 429. Check API usage limits and credits."
    if isinstance(exc, errors.UsageLimitExceededError):
        return "Check Tavily credits and rate limits before retrying."
    if isinstance(exc, (openai.APIConnectionError, httpx.RequestError, OSError, errors.TimeoutError)):
        return "Connection failed. Check internet access and try again."
    return f"{type(exc).__name__}. Check the provider configuration and service status."


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "service",
        nargs="?",
        default="all",
        choices=(
            "all",
            "config",
            "openrouter",
            "openrouter-auth",
            "openai",
            "openai-auth",
            "context",
            "context-scrape",
            "exa",
            "tavily",
            "tavily-keyless",
        ),
        help="config checks local settings offline. Default generates text and runs a keyed search "
        "with the configured providers. context and exa each run one search. "
        "Only context-scrape reads the Asana pricing page. These requests may incur charges. "
        "openrouter-auth checks the key only. openai-auth only looks up "
        "a model. tavily-keyless only tests public search.",
    )
    service = parser.parse_args(argv).service
    config = dotenv_values(ENV_FILE, interpolate=False)

    def setting(name):
        return (os.getenv(name) or config.get(name) or "").strip()

    success = True
    if service in {"all", "config"}:
        try:
            route = configured(config)
        except ValueError:
            print("[FAIL] Check LLM_PROVIDER and the selected model name.")
            return 1
        try:
            search = configured_search(config)
        except ValueError:
            print("[FAIL] Set SEARCH_PROVIDER to exa, tavily or context.")
            return 1
        if service == "config":
            print(
                f"Selected {route.label} · {route.model} · {SEARCH_LABELS[search]} · "
                "local configuration only, no requests."
            )
            for variable in (route.key_name, SEARCH_KEYS[search]):
                present = bool(setting(variable))
                print(f"{variable} is {'set' if present else 'missing'}.")
                success &= present
            return int(not success)
    services = (route.provider, search) if service == "all" else (service,)
    for name in services:
        keyless = name == "tavily-keyless"
        provider = name.split("-")[0]
        label = LABELS[provider]
        if keyless:
            label += " (keyless)"
        variable = KEYS[provider]
        key = "" if keyless else setting(variable)
        if not keyless and not key:
            print(f"[MISSING] {label} — set {variable} in .env.")
            success = False
            continue
        try:
            if provider == "openrouter":
                summary = check_router(key, configured(config, provider), auth_only=name == "openrouter-auth")
            elif provider == "openai":
                model = setting("OPENAI_MODEL") or DEFAULT_MODEL
                summary = check_openai(key, model, auth_only=name == "openai-auth")
            elif provider == "context":
                scrape = name == "context-scrape"
                action = f"scrape of {CONTEXT_PAGE}" if scrape else "search for Asana alternatives"
                print(f"Running one {label} {action}. This request may incur charges.", flush=True)
                summary = check_context(key, scrape=scrape)
            elif provider == "exa":
                print(
                    "Running one Exa search for Asana alternatives. This request may incur charges.",
                    flush=True,
                )
                summary = check_exa(key)
            else:
                summary = check_tavily(key)
        except Exception as exc:
            print(f"[FAIL] {label} — {explain_error(exc, provider)}")
            success = False
        else:
            print(f"[PASS] {label} — {summary}")
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
