"""Context.dev Search and single-page Markdown transport."""

import re
from collections.abc import Callable
from types import TracebackType
from typing import Self
from urllib.parse import unquote, urlsplit

import httpx

from .models import Source

SEARCH_URL = "https://api.context.dev/v1/search"
SCRAPE_URL = "https://api.context.dev/v1/web/scrape"

_PRIVATE = re.compile(
    r"(?:^|\.)(?:test|invalid|localdomain|corp|private|intranet|onion|nip\.io|sslip\.io|localtest\.me|lvh\.me)$"
)
_SENSITIVE_PATH = re.compile(
    r"(?:^|/)(?:signed|signature|token|secret|password|authorization|access[-_]?token|api[-_]?key|"
    r"x-amz-[\w-]+)(?:$|[/._-])|(?:^|/)(?:sk-|tvly-|bearer[-_])[a-z0-9_-]{8,}|"
    r"(?:^|/)eyJ[\w-]+\.[\w-]+\.[\w-]+",
    re.I,
)


def safe_scrape_url(url: str) -> bool:
    """Apply stricter rules than a reader link before sending a public URL for scraping."""
    if not isinstance(url, str) or "?" in url or "#" in url:
        return False
    try:
        parts = urlsplit(Source.public_link(url))
        path = unquote(parts.path, errors="strict")
    except ValueError:
        return False
    host = parts.hostname or ""
    return (
        parts.scheme == "https"
        and parts.netloc.lower() in (host, f"{host}:443")
        and len(host) <= 253
        and not host.endswith(".")
        and not _PRIVATE.search(host)
        and path.isprintable()
        and not re.search(r"%2f", parts.path, re.I)
        and not re.search(r"[\\%?#@:=;]|//|(?:^|/)\.{1,2}(?:$|/)", path)
        and not _SENSITIVE_PATH.search(path)
    )


def page_passage(page: Source, markdown: str) -> str:
    """Find one continuous, citable passage near the original search terms."""
    size = 2200
    if len(markdown) <= size:
        return markdown

    def words(text: str) -> set[str]:
        return set(re.findall(r"\b\w{3,}\b", text.casefold()))

    title, snippet = words(page.title), words(page.excerpt)

    def rank(passage: str) -> int:
        tokens = words(passage)
        return 2 * len(title & tokens) + len(snippet & tokens)

    # Prefer the first passage on a tie. Keep adjacent sentences together and
    # limit local work even for a very long page. No model receives the full body.
    body = markdown[:65536]
    starts = [0]
    for offset in range(size // 2, len(body), size // 2):
        boundary = body.rfind("\n", starts[-1], offset)
        if boundary >= starts[-1]:
            starts.append(boundary + 1)
    return max((body[start : start + size] for start in starts), key=rank)


def _same_page(requested: str, returned: str) -> bool:
    if not safe_scrape_url(returned):
        return False
    original, final = urlsplit(requested), urlsplit(returned)
    return original.hostname == final.hostname and original.path.rstrip("/") == final.path.rstrip("/")


def _usage(body: dict, response: httpx.Response) -> dict[str, int] | None:
    """Only report charges measured by the provider, including explicit zeros."""
    metadata = body.get("key_metadata")
    credits = metadata.get("credits_consumed") if isinstance(metadata, dict) else None
    if type(credits) is int and credits >= 0:
        return {"credits": credits}
    header = response.headers.get("X-Credits-Used", "").strip()
    return {"credits": int(header)} if re.fullmatch(r"[0-9]{1,10}", header) else None


class ContextClient:
    """Only the two fixed provider endpoints receive the bearer credential."""

    def __init__(self, api_key: str, *, on_receipt: Callable[[dict[str, int], bool], None] | None = None):
        self._on_receipt = on_receipt
        key = api_key.strip()
        if not re.fullmatch(r"[!-~]+", key):
            raise ValueError("Set CONTEXT_DEV_API_KEY before running live research.")
        self._http = httpx.Client(
            headers={"Authorization": f"Bearer {key}"}, follow_redirects=False, trust_env=False
        )

    def __enter__(self) -> Self:
        self._http.__enter__()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self._http.__exit__(exc_type, exc, tb)

    def _post(self, endpoint: str, payload: dict, timeout: float) -> tuple[dict, dict[str, int] | None]:
        if endpoint not in (SEARCH_URL, SCRAPE_URL):
            raise ValueError("Unknown Context.dev endpoint.")
        response = self._http.post(endpoint, json=payload, timeout=timeout)
        try:
            body = response.json()
        except (ValueError, RecursionError):
            body = None
        usage = _usage(body if isinstance(body, dict) else {}, response)
        # A failed or malformed result can still have a billable receipt. Give it
        # to the shared ledger before parsing, or return it to a standalone client.
        if usage and self._on_receipt:
            self._on_receipt(usage, endpoint == SCRAPE_URL)
            usage = None
        if not response.is_success:
            # Never echo a provider error body or redirect location.
            raise httpx.HTTPStatusError(
                f"Context.dev returned HTTP {response.status_code}.",
                request=response.request,
                response=response,
            )
        if not isinstance(body, dict):
            raise ValueError("Invalid Context.dev response.")
        return body, usage

    def search(
        self,
        *,
        query: str,
        max_results: int,
        timeout: float,
        topic: str = "general",
        include_domains: list[str] | None = None,
        start_date: str | None = None,
        max_age_hours: int | None = None,
    ) -> dict:
        # Search supports a publication window, not a fetch-age setting.
        if not query.strip() or len(query) > 500 or max_results < 1:
            raise ValueError("Invalid Context.dev search request.")
        news = topic == "news"
        index: dict[str, object] = {
            "id": "news" if news else "web",
            "highlights": {"maxCharacters": 2200},
        }
        if include_domains:
            if len(include_domains) > (3 if news else 100):
                raise ValueError("Too many domains for this Context.dev index.")
            index["includeDomains"] = include_domains
        if start_date:
            index["date"] = {"from": start_date}
        limit = min(max_results, 10)
        body, usage = self._post(SEARCH_URL, {"query": query, "index": index, "limit": limit}, timeout)
        if not isinstance(body.get("results"), list):
            raise ValueError("Invalid Context.dev search response.")
        results = []
        for row in body["results"][:limit]:
            if not isinstance(row, dict) or not isinstance(row.get("url"), str):
                continue
            highlights = row.get("highlights")
            content: str | None = ""
            if isinstance(highlights, list):
                content = "\n".join(h.strip() for h in highlights if isinstance(h, str) and h.strip())
            content = content or row.get("description")
            if not isinstance(content, str) or not content.strip():
                continue
            results.append(
                {
                    "url": row["url"],
                    "title": row.get("title"),
                    "content": content.strip(),
                    "published_date": row.get("published_at"),
                }
            )
        return {"results": results, "usage": usage}

    def scrape(self, *, url: str, timeout: float) -> dict:
        if not safe_scrape_url(url):
            raise ValueError("Expected a public HTTPS page without credentials or query parameters.")
        payload = {
            "url": url,
            "formats": {"markdown": True},
            "sharedParams": {"mainContentOnly": True, "dismissCookies": False, "includeFrames": False},
            "markdownParams": {"includeLinks": False},
        }
        body, usage = self._post(SCRAPE_URL, payload, timeout)
        markdown = body.get("markdown")
        metadata = body.get("metadata", {})
        if (
            not _same_page(url, body.get("url", ""))
            or not isinstance(metadata, dict)
            or ("canonicalUrl" in metadata and not _same_page(url, metadata["canonicalUrl"]))
            or not isinstance(markdown, dict)
            or markdown.get("success") is not True
            or not isinstance(markdown.get("data"), str)
            or not markdown["data"].strip()
        ):
            return {"results": [], "usage": usage}
        result = {
            "url": url,
            "title": metadata.get("title"),
            "content": markdown["data"],
            "published_date": None,
        }
        return {"results": [result], "usage": usage}
