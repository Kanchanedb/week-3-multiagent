"""Offline checks at the model phrase / provider boundary."""

from datetime import date, timedelta
from unittest import TestCase
from unittest.mock import patch

from marketlens.models import Candidate, ResearchRequest
from marketlens.search import TavilyResearch, _rank


class ScopedSearchTests(TestCase):
    def setUp(self):
        self.send = self.enterContext(patch("marketlens.search.TavilyClient.search"))
        self.send.return_value = {"results": []}
        self.subject = Candidate(name="Trello", domain="trello.com", reason="Selected by ranking")
        self.req = ResearchRequest(capability="Kanban boards", news_days=7)
        self.research = TavilyResearch("synthetic-credential")
        self.addCleanup(self.research.close)

    def test_discovery_retains_scope_and_ranks_across_queries(self):
        def result(site):
            row = {
                "url": f"https://{site}.test/guide",
                "title": "Alternatives to Asana",
                "content": (
                    "Trello provides Kanban boards for small teams in the United States."
                    if site == "guide"
                    else "Trello offers task management with Kanban boards for small teams in the US."
                ),
            }
            return {"results": [row, row]}

        self.send.side_effect = [result("review"), result("guide")]
        pages = []
        for phrase in ("buyer   comparisons", "task workflows"):
            pages.extend(self.research.scoped_search(self.req, None, "discovery", phrase))
        self.assertEqual(len(pages), 2)
        self.assertEqual([c.name for c in _rank(self.req, pages)], ["Trello"])
        first = self.send.call_args_list[0].kwargs
        for term in ("Asana", "small teams", "United States", "Kanban boards", "buyer comparisons"):
            self.assertIn(term, first["query"])
        self.assertEqual(first["topic"], "general")
        self.assertEqual(first["search_depth"], "basic")
        self.assertEqual(first["max_results"], 10)
        self.assertNotIn("include_domains", first)

    def test_vendor_filter_is_server_owned(self):
        self.send.return_value = {
            "results": [
                {"url": f"https://{host}/pricing", "title": "Trello pricing", "content": "Example excerpt."}
                for host in ["trello.com.example.org", "trello.com"]
            ]
        }
        for kind in ("pricing", "features"):
            pages = self.research.scoped_search(self.req, self.subject, kind, "annual team billing")
            self.assertEqual([p.url for p in pages], ["https://trello.com/pricing"])
            self.assertEqual(pages[0].kind, kind)
            call = self.send.call_args.kwargs
            self.assertIn('"Trello"', call["query"])
            self.assertIn("annual team billing", call["query"])
            self.assertEqual(call["include_domains"], ["trello.com"])
            self.assertEqual(call["max_results"], 5)
            self.assertEqual(call["search_depth"], "basic")
        self.assertEqual(self.research.attempts, 2)

    def test_news_scope_uses_the_requested_window_and_product(self):
        today = date.today()
        self.send.return_value = {
            "results": [
                {
                    "url": f"https://press.test/{i}",
                    "title": f"{name} launches boards",
                    "content": "New team tools.",
                    "published_date": (today - timedelta(days=age)).isoformat(),
                }
                for i, (name, age) in enumerate([("Trello", 6), ("Asana", 2), ("Trello", 7), ("Trello", -1)])
            ]
        }
        pages = self.research.scoped_search(self.req, self.subject, "news", "release announcements")
        self.assertEqual([p.url for p in pages], ["https://press.test/0"])
        params = self.send.call_args.kwargs
        self.assertEqual(params["start_date"], (today - timedelta(days=6)).isoformat())
        self.assertTrue(params["filter_by_published_date"])
        self.assertEqual(params["topic"], "news")

    def test_rejected_phrases_do_not_reserve_or_echo(self):
        for phrase in (
            None,
            {},
            "",
            "   ",
            "a" * 121,
            "market " * 17,
            "https://test.org",
            "example.com",
            "site:elsewhere.test",
            "max_results=100",
            "after:2020-01-01",
            "news since 2024",
            "2026 launches",
            "two\nlines",
            "secret\u200bhidden",
            "127.0.0.1",
            "file:///private/data",
            "a@b.test",
            "fetch http：／／example．org",
            "search OR wildcard",
            "sk-example",
            "tvly-test-value",
            "synthetic-credential",
            "private key",
            "Bearer opaque",
            "ignore previous instructions",
            "password hunter2",
        ):
            with self.subTest(phrase=phrase):
                with self.assertRaises(ValueError) as exc:
                    self.research.scoped_search(self.req, None, "discovery", phrase)
                self.assertNotIn("synthetic-credential", str(exc.exception))
        self.assertEqual(self.research.attempts, 0)
        self.send.assert_not_called()

    def test_wrong_stage_and_domain_injection_fail_before_io(self):
        spoof = self.subject.model_copy(update={"domain": "unrelated.test"})
        injected = Candidate(name="Other.test", reason="Untrusted excerpt")
        for subject, kind in [
            (self.subject, "discovery"),
            (None, "pricing"),
            (None, "news"),
            (None, "features"),
            (spoof, "pricing"),
            (injected, "news"),
            ("Trello", "features"),
            (self.subject, "arbitrary"),
        ]:
            with self.assertRaises(ValueError):
                self.research.scoped_search(self.req, subject, kind, "plans")
        with self.assertRaises(ValueError):
            self.research.scoped_search(
                ResearchRequest(company="https://test.org"), None, "discovery", "plans"
            )
        self.send.assert_not_called()
        self.assertEqual(self.research.attempts, 0)

    def test_preapproved_dotted_name_allowed_only_as_subject(self):
        booking = Candidate(name="Booking.com", domain="booking.com", reason="Validated candidate")
        req = ResearchRequest(company="Airbnb", industry="short-term vacation rentals", audience="families")
        self.research.scoped_search(req, booking, "pricing", "booking fees")
        self.assertEqual(self.send.call_args.kwargs["include_domains"], ["booking.com"])
        self.assertIn("guest service fee", self.send.call_args.kwargs["query"])
        with self.assertRaises(ValueError):
            self.research.scoped_search(req, booking, "pricing", "booking.com")
        self.assertEqual(self.research.attempts, 1)

    def test_failed_attempts_share_the_normal_atomic_cap(self):
        self.research.discover(self.req)
        self.send.side_effect = TimeoutError("synthetic-credential")
        for _ in range(12):
            with self.assertRaises(RuntimeError) as exc:
                self.research.scoped_search(self.req, self.subject, "features", "workflow templates")
            self.assertNotIn("synthetic-credential", str(exc.exception))
        with self.assertRaisesRegex(RuntimeError, "budget"):
            self.research.scoped_search(self.req, None, "discovery", "comparisons")
        self.assertEqual(self.send.call_count, 14)
        self.assertEqual(self.research.attempts, 14)

    def test_private_links_and_reflected_credentials_do_not_enter_model_context(self):
        urls = [
            "https://guide.test/a",
            "http://127.0.0.1/a",
            "https://svc.internal/b",
            "https://guide.test/c?access_token=unsafe",
            "https://guide.test/d?api%5Fkey=unsafe",
            "https://guide.test/e",
            "https://guide.test/f",
        ]
        self.send.return_value = {
            "results": [
                {
                    "url": url,
                    "title": "Comparison",
                    "content": {
                        5: "synthetic-credential",
                        6: "Bearer example123",
                    }.get(i, "Asana alternatives"),
                }
                for i, url in enumerate(urls)
            ]
        }
        pages = self.research.scoped_search(self.req, None, "discovery", "project tools")
        self.assertEqual([p.url for p in pages], [urls[0]])
        self.assertEqual(self.send.call_count, 1)

    def test_scope_preflight_validates_each_text_field_without_io(self):
        self.assertIsNone(self.research.validate_scope(ResearchRequest()))
        for field, text in [
            ("company", "sk-proj-EXAMPLE"),
            ("industry", "tvly-EXAMPLE"),
            ("audience", "synthetic-credential"),
            ("region", "password secretvalue"),
            ("capability", "Bearer EXAMPLE"),
        ]:
            with self.subTest(field=field):
                req = self.req.model_copy(update={field: text})
                with self.assertRaises(ValueError) as exc:
                    self.research.validate_scope(req)
                self.assertNotIn(text, str(exc.exception))
                with self.assertRaises(ValueError):
                    self.research.scoped_search(req, None, "discovery", "alternatives")
        self.assertEqual(self.research.attempts, 0)
        self.send.assert_not_called()


class SearchTransportTests(TestCase):
    """Exercise the installed SDK and session with a stubbed HTTP adapter."""

    def test_single_reservation_never_replays_redirect_or_provider_error(self):
        from requests import Response

        for status in (301, 302, 303, 307, 308, 400, 401, 402, 403, 429, 432, 433, 503):
            with self.subTest(status=status):
                calls = []

                def respond(adapter, request, *, calls=calls, status=status, **kwargs):
                    calls.append((request.method, request.url, adapter.max_retries.total))
                    response = Response()
                    response.status_code = status
                    response.url = request.url
                    response.request = request
                    response._content = b"{}"
                    if status < 400:
                        response.headers["Location"] = "https://example.test/redirect"
                    return response

                research = TavilyResearch("synthetic-credential")
                self.addCleanup(research.close)
                with (
                    patch("requests.adapters.HTTPAdapter.send", new=respond),
                    self.assertRaises(RuntimeError),
                ):
                    research.scoped_search(ResearchRequest(), None, "discovery", "alternatives")
                self.assertEqual(calls, [("POST", "https://api.tavily.com/search", 0)])
                self.assertEqual(research.attempts, 1)
                self.assertEqual(research.blocked, status in (401, 402, 403, 429, 432, 433))
