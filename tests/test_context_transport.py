"""Context.dev wire fixtures only. No provider or result URL is contacted."""

import json
from unittest import TestCase
from unittest.mock import patch

import httpx

from marketlens.context_dev import ContextClient, safe_scrape_url

PAGE = "https://docs.example.com/products/overview"
KEY = "synthetic-context-credential"


class ContextTransportTests(TestCase):
    def setUp(self):
        self.send = self.enterContext(patch.object(httpx.HTTPTransport, "handle_request"))
        self.client = self.enterContext(ContextClient("  " + KEY + "  "))

    def payload(self, endpoint):
        self.send.assert_called_once()
        request = self.send.call_args.args[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(str(request.url), "https://api.context.dev/v1/" + endpoint)
        self.assertEqual(request.headers["authorization"], "Bearer " + KEY)
        self.assertNotIn(KEY.encode(), request.content)
        self.assertEqual(request.extensions["timeout"]["read"], 3.5)
        return json.loads(request.content)

    def test_web_highlights_and_reported_usage(self):
        self.send.return_value = httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": PAGE,
                        "title": "Overview",
                        "highlights": [" First. ", None, "Second."],
                        "description": "Unused",
                        "published_at": None,
                    },
                    None,
                    {"url": PAGE, "description": "Page description", "highlights": []},
                    {"url": PAGE, "summary": "Unrequested text"},
                ],
                "key_metadata": {"credits_consumed": 2, "credits_remaining": 998},
                "request_id": "not-a-citation",
            },
        )
        response = self.client.search(
            query="market analysis",
            max_results=30,
            include_domains=["docs.example.com"],
            max_age_hours=24,
            timeout=3.5,
        )
        self.assertEqual(
            self.payload("search"),
            {
                "query": "market analysis",
                "limit": 10,
                "index": {
                    "id": "web",
                    "includeDomains": ["docs.example.com"],
                    "highlights": {"maxCharacters": 2200},
                },
            },
        )
        self.assertEqual(response["usage"], {"credits": 2})
        self.assertEqual([r["content"] for r in response["results"]], ["First.\nSecond.", "Page description"])

    def test_news_uses_the_dated_index_and_never_follows_a_cursor(self):
        published = "2026-12-04T17:03:00Z"
        self.send.return_value = httpx.Response(
            200,
            headers={"X-Credits-Used": "4"},
            json={
                "results": [
                    {"url": PAGE, "title": "Launch", "highlights": ["Update"], "published_at": published}
                ],
                "next_cursor": "unused",
            },
        )
        response = self.client.search(
            query="Acme product launch", max_results=3, topic="news", start_date="2026-12-01", timeout=3.5
        )
        self.assertEqual(
            self.payload("search"),
            {
                "query": "Acme product launch",
                "limit": 3,
                "index": {
                    "id": "news",
                    "date": {"from": "2026-12-01"},
                    "highlights": {"maxCharacters": 2200},
                },
            },
        )
        self.assertEqual(response["usage"], {"credits": 4})
        self.assertEqual(
            response["results"],
            [{"url": PAGE, "title": "Launch", "content": "Update", "published_date": published}],
        )

    def test_unknown_or_malformed_charges_are_distinct_from_explicit_zero(self):
        for metadata, header, usage in (
            ({}, "", None),
            ({"credits_consumed": False}, "N/A", None),
            ({"credits_consumed": -1}, "-1", None),
            ({"credits_consumed": 0}, "", {"credits": 0}),
            (None, "0", {"credits": 0}),
        ):
            with self.subTest(metadata=metadata):
                self.send.return_value = httpx.Response(
                    200,
                    json={"results": [], "key_metadata": metadata},
                    headers={"x-credits-used": header},
                )
                self.assertEqual(
                    self.client.search(query="market", max_results=2, timeout=1),
                    {"results": [], "usage": usage},
                )

    def test_scrape_requests_only_page_markdown(self):
        text = "# Products\n\nOur **inventory control** platform."
        self.send.return_value = httpx.Response(
            200,
            json={
                "url": PAGE + "/",
                "metadata": {"title": "Products", "canonicalUrl": PAGE},
                "markdown": {"requested": True, "success": True, "data": text},
                "html": {"data": "Ignored"},
                "key_metadata": {"credits_consumed": 1},
            },
        )
        response = self.client.scrape(url=PAGE, timeout=3.5)
        self.assertEqual(
            self.payload("web/scrape"),
            {
                "url": PAGE,
                "formats": {"markdown": True},
                "sharedParams": {"mainContentOnly": True, "dismissCookies": False, "includeFrames": False},
                "markdownParams": {"includeLinks": False},
            },
        )
        self.assertEqual(
            response,
            {
                "results": [{"url": PAGE, "title": "Products", "content": text, "published_date": None}],
                "usage": {"credits": 1},
            },
        )

    def test_rejected_landing_page_or_failed_markdown_still_counts_credits(self):
        for change in (
            {"url": None},
            {"url": "https://elsewhere.example.com/products/overview"},
            {"url": PAGE + "/subpage"},
            {"url": PAGE + "?next=/"},
            {"url": PAGE.replace("https:", "http:")},
            {"metadata": {"canonicalUrl": "https://example.com/"}},
            {"markdown": {"success": False, "data": "Failed output"}},
            {"markdown": {"success": True, "data": "  "}},
            {"markdown": {"data": "Unconfirmed"}},
        ):
            with self.subTest(change=change):
                self.send.return_value = httpx.Response(
                    200,
                    json={"url": PAGE, "markdown": {"success": True, "data": "Text"}} | change,
                    headers={"X-Credits-Used": "1"},
                )
                self.assertEqual(
                    self.client.scrape(url=PAGE, timeout=1), {"results": [], "usage": {"credits": 1}}
                )

    def test_unsafe_scrape_inputs_fail_before_dispatch(self):
        for url in (
            "http://docs.example.com/",
            "https://docs.example.com:8443/",
            "https://user:password@docs.example.com/",
            "https://127.0.0.1/",
            "https://[::1]/",
            "https://localhost/",
            "https://service.local/",
            "https://service.internal/",
            "https://127.0.0.1.nip.io/",
            PAGE + "?",
            PAGE + "?X-Amz-Signature=secret",
            PAGE + "#fragment",
            PAGE + "/signed/object",
            PAGE + "/token/sensitive",
            PAGE + "/%0d%0a",
            PAGE + "/%2500",
            PAGE + "/%5C",
            PAGE + "/%2e%2e/secret",
            PAGE + "/%3Ftoken%3Dsecret",
        ):
            with self.subTest(url=url):
                self.assertFalse(safe_scrape_url(url))
                with self.assertRaises(ValueError):
                    self.client.scrape(url=url, timeout=1)
        self.assertTrue(safe_scrape_url("https://example.com:443/"))
        self.send.assert_not_called()

    def test_no_anonymous_search_or_arbitrary_auth_destination(self):
        with self.assertRaisesRegex(ValueError, "CONTEXT_DEV_API_KEY"):
            ContextClient("  ")
        with self.assertRaises(ValueError):
            self.client._post(PAGE, {}, timeout=1)
        with self.assertRaises(ValueError):
            self.client.search(
                query="market", topic="news", max_results=4, include_domains=["a"] * 4, timeout=1
            )
        self.send.assert_not_called()

    def test_no_redirect_retry_or_echoed_error_details(self):
        for status in (302, 401, 402, 403, 429, 500, 200):
            with self.subTest(status=status):
                self.send.reset_mock()
                self.send.return_value = httpx.Response(
                    status, json={"error": KEY}, headers={"Location": f"https://example.com/{KEY}"}
                )
                error = ValueError if status == 200 else httpx.HTTPStatusError
                with self.assertRaises(error) as failure:
                    self.client.search(query="market", max_results=3, timeout=1)
                self.assertNotIn(KEY, str(failure.exception))
                self.send.assert_called_once()
