"""Run one small live request per selected provider. Never print credentials."""

import argparse
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import openai
from dotenv import dotenv_values
from tavily import TavilyClient, errors

ENV_FILE = Path(__file__).resolve().with_name(".env")
DEFAULT_MODEL = "gpt-5.4-mini"
QUERY = "Asana project management software alternatives for small teams"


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


def check_tavily(key: str) -> str:
    # Passing an empty string explicitly selects the SDK's keyless mode.
    with TavilyClient(api_key=key) as client:
        client.session.max_redirects = 0
        response = client.search(
            query=QUERY, search_depth="basic", max_results=3, include_answer=False, timeout=20
        )
    hits = []
    for item in response.get("results") or []:
        url = urlsplit(item.get("url") or "")
        excerpt = (item.get("content") or "").strip()
        if url.scheme in ("http", "https") and url.hostname and excerpt:
            hits.append(url.hostname)
    if not hits:
        raise UnexpectedReply("The search returned no usable links with excerpts.")
    return f"Asana search returned {len(hits)} usable links from {', '.join(hits)}."


def explain_error(exc: Exception) -> str:
    # Provider errors can contain part of a submitted key. Never echo their text.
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
    if isinstance(exc, (openai.APIConnectionError, OSError, errors.TimeoutError)):
        return "Connection failed. Check internet access and try again."
    return f"{type(exc).__name__}. Check the provider configuration and service status."


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "service",
        nargs="?",
        default="all",
        choices=("all", "openai", "openai-auth", "tavily", "tavily-keyless"),
        help="Default: generate text and run a keyed search. openai-auth only looks up "
        "a model. tavily-keyless only tests public search.",
    )
    service = parser.parse_args(argv).service
    config = dotenv_values(ENV_FILE, interpolate=False)

    def setting(name):
        return (os.getenv(name) or config.get(name) or "").strip()

    success = True
    services = ("openai", "tavily") if service == "all" else (service,)
    for name in services:
        keyless = name == "tavily-keyless"
        provider = name.split("-")[0]
        label = "OpenAI" if provider == "openai" else "Tavily"
        if keyless:
            label += " (keyless)"
        variable = f"{provider.upper()}_API_KEY"
        key = "" if keyless else setting(variable)
        if not keyless and not key:
            print(f"[MISSING] {label} — set {variable} in .env.")
            success = False
            continue
        try:
            if provider == "openai":
                model = setting("OPENAI_MODEL") or DEFAULT_MODEL
                summary = check_openai(key, model, auth_only=name == "openai-auth")
            else:
                summary = check_tavily(key)
        except Exception as exc:
            print(f"[FAIL] {label} — {explain_error(exc)}")
            success = False
        else:
            print(f"[PASS] {label} — {summary}")
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
