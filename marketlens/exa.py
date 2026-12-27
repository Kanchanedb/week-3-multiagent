"""Exa Search transport. Only source passages can enter the evidence pipeline."""

from types import TracebackType
from typing import Self

import httpx

SEARCH_URL = "https://api.exa.ai/search"


class ExaClient:
    """One synchronous connection pool per worker, with no ambient credentials or redirects."""

    def __init__(self, api_key: str):
        if not api_key.strip():
            raise ValueError("Set EXA_API_KEY before running live research.")
        self._http = httpx.Client(
            headers={"x-api-key": api_key.strip()}, follow_redirects=False, trust_env=False
        )

    def __enter__(self) -> Self:
        self._http.__enter__()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self._http.__exit__(exc_type, exc, tb)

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
        page_text: bool = False,
    ) -> dict:
        # A missing price after a highlights search warrants a contiguous
        # excerpt of the plan table. Request just one content view per lookup.
        view = "text" if page_text else "highlights"
        contents: dict[str, object] = {view: {"maxCharacters": 2200}}
        if max_age_hours is not None:
            contents["maxAgeHours"] = max_age_hours
        # Exa recommends describing the type of page in the query instead of the legacy category.
        news_query = f"{query} news coverage"
        payload: dict[str, object] = {
            "query": news_query if topic == "news" and len(news_query) <= 400 else query,
            "type": "auto",
            "numResults": max_results,
            "contents": contents,
        }
        if include_domains:
            payload["includeDomains"] = include_domains
        if start_date:
            payload["startPublishedDate"] = start_date + "T00:00:00Z"
        response = self._http.post(SEARCH_URL, json=payload, timeout=timeout)
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict) or not isinstance(body.get("results"), list):
            raise ValueError("Invalid Exa search response.")
        results = []
        for row in body["results"]:
            if not isinstance(row, dict):
                continue
            highlights = row.get("highlights")
            excerpt = ""
            if not page_text and isinstance(highlights, list):
                excerpt = "\n".join(h.strip() for h in highlights if isinstance(h, str) and h.strip())
            results.append(
                {
                    "url": row.get("url"),
                    "title": row.get("title"),
                    "content": excerpt or row.get("text"),
                    "published_date": row.get("publishedDate"),
                }
            )
        return {"results": results, "usage": body.get("costDollars")}
