"""Offline provider tests. Gates establish overlap without timing thresholds."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier, Lock, get_ident
from unittest import TestCase
from unittest.mock import patch

from tavily import TavilyClient
from tavily.errors import ForbiddenError, InvalidAPIKeyError, UsageLimitExceededError

from marketlens.models import Candidate, ResearchRequest
from marketlens.search import TavilyResearch


def page(url="https://guide.test/compare", **data):
    return dict(
        {
            "title": "Asana vs Trello",
            "content": "Trello supports project management for small teams in the US.",
            "url": url,
        },
        **data,
    )


class ProviderTests(TestCase):
    def setUp(self):
        self.req = ResearchRequest()
        self.company = Candidate(name="Trello", domain="trello.com", reason="Comparison evidence")
        self.client = TavilyResearch("synthetic-credential")
        self.addCleanup(self.client.close)
        self.search = self.enterContext(patch("marketlens.search.TavilyClient.search", autospec=True))

    def test_discovery_overlaps_and_preserves_other_response_on_failure(self):
        gate = Barrier(2)

        def reply(client, query, **kwargs):
            gate.wait(timeout=5)
            if "vs competitors" in query:
                raise TimeoutError("private diagnostic")
            return {"results": [page()]}

        self.search.side_effect = reply
        ranked, pages = self.client.discover(self.req)
        self.assertEqual([c.name for c in ranked], ["Trello"])
        self.assertEqual(ranked[0].source_ids, [pages[0].id])
        self.assertEqual(self.client.attempts, 2)
        self.assertFalse(self.client.blocked)
        self.assertIn("discovery", " ".join(self.client.warnings))
        self.assertNotIn("private diagnostic", " ".join(self.client.warnings))

    def test_company_queries_overlap_but_return_in_stable_order(self):
        gate = Barrier(3)

        def reply(client, topic, **kwargs):
            gate.wait(timeout=5)
            if topic == "news":
                return {
                    "results": [
                        page(title="Trello launches a board", published_date=date.today().isoformat())
                    ]
                }
            return {"results": [page("https://trello.com/pricing", title="Trello plans")]}

        self.search.side_effect = reply
        sources = self.client.gather(self.req, self.company)
        self.assertEqual([s.kind for s in sources], ["pricing", "features", "news"])
        self.assertFalse(self.client.warnings)
        self.assertEqual(self.client.attempts, 3)

    def test_one_pool_bounds_concurrency_reuses_sessions_and_closes_them(self):
        gate = Barrier(4)
        sessions = {}
        lock = Lock()

        def reply(client, **kwargs):
            with lock:
                sessions.setdefault(get_ident(), set()).add(client)
            gate.wait(timeout=5)
            return {"results": []}

        self.search.side_effect = reply

        def task(i):
            return self.client.scoped_search(self.req, self.company, "features", f"workflow variant {i}")

        with patch.object(TavilyClient, "close", autospec=True, side_effect=TavilyClient.close) as close:
            with ThreadPoolExecutor(max_workers=12) as pool:
                self.assertEqual(list(pool.map(task, range(12))), [[]] * 12)
            self.assertEqual(len(sessions), 4)
            self.assertTrue(all(len(group) == 1 for group in sessions.values()))
            self.assertEqual(len(set.union(*sessions.values())), 4)
            self.assertEqual(self.client.attempts, 12)
            self.client.close()
            self.client.close()
            self.assertEqual(close.call_count, 4)

    def test_duplicate_requests_share_one_reservation_and_return_independent_copies(self):
        self.search.return_value = {"results": [page()]}
        gate = Barrier(8)

        def task(i):
            gate.wait(timeout=5)
            query = "buyer comparison" if i % 2 else "Buyer  comparison"
            return self.client.scoped_search(self.req, None, "discovery", query)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(task, range(8)))
        self.assertEqual(self.client.attempts, 1)
        self.search.assert_called_once()
        results[0][0].title = "Untrusted mutation"
        original = self.client.scoped_search(self.req, None, "discovery", "buyer comparison")
        self.assertEqual(original[0].title, "Asana vs Trello")
        self.assertEqual(self.client.attempts, 1)
        self.client.scoped_search(ResearchRequest(region="Canada"), None, "discovery", "buyer comparison")
        self.assertEqual(self.client.attempts, 2)
        another = TavilyResearch("synthetic-credential")
        self.addCleanup(another.close)
        another.scoped_search(self.req, None, "discovery", "buyer comparison")
        self.assertEqual(another.attempts, 1)
        self.assertEqual(self.search.call_count, 3)

    def test_quota_and_access_failures_stop_future_searches_without_credential_leaks(self):
        for error in (InvalidAPIKeyError, ForbiddenError, UsageLimitExceededError):
            with self.subTest(error=error):
                research = TavilyResearch("synthetic-credential")
                self.addCleanup(research.close)
                self.search.reset_mock()
                self.search.side_effect = error("private response synthetic-credential")
                with self.assertRaises(RuntimeError) as failure:
                    research.scoped_search(self.req, None, "discovery", "alternatives")
                self.assertTrue(research.blocked)
                self.assertNotIn("private response", str(failure.exception))
                self.assertNotIn("synthetic-credential", " ".join(research.warnings))
                with self.assertRaises(RuntimeError):
                    research.gather(self.req, self.company)
                with self.assertRaises(RuntimeError):
                    research.discover(self.req)
                self.search.assert_called_once()
                self.assertEqual(research.attempts, 1)

    def test_queued_searches_stop_after_in_flight_quota_errors(self):
        gate = Barrier(4)

        def fail(client, **kwargs):
            gate.wait(timeout=5)
            raise UsageLimitExceededError("private diagnostic")

        self.search.side_effect = fail

        def task(i):
            with self.assertRaisesRegex(RuntimeError, "quota"):
                self.client.scoped_search(self.req, self.company, "features", f"topic {i}")

        with ThreadPoolExecutor(max_workers=10) as pool:
            list(pool.map(task, range(10)))
        self.assertEqual(self.client.attempts, 4)
        self.assertEqual(self.search.call_count, 4)
        self.assertTrue(self.client.blocked)

    def test_malformed_provider_response_is_an_isolated_transient_failure(self):
        for i, shape in enumerate([None, {}, {"results": None}, {"results": "bad"}, {"results": {}}]):
            self.search.return_value = shape
            with self.subTest(shape=shape), self.assertRaisesRegex(RuntimeError, "request failed"):
                self.client.scoped_search(self.req, None, "discovery", f"market {i}")
        self.assertFalse(self.client.blocked)
        self.search.return_value = {"results": [page()]}
        self.assertEqual(len(self.client.scoped_search(self.req, None, "discovery", "market zero")), 1)
        self.assertEqual(self.client.attempts, 6)

    def test_fixed_path_rejects_private_links_and_reflected_secrets(self):
        self.search.return_value = {
            "results": [
                None,
                42,
                {"url": {}, "title": []},
                page("https://127.0.0.1/"),
                page("https://private.internal/"),
                page("https://site.test/p?token=credential"),
                page("https://site.test/a", title="synthetic-credential"),
                page("https://site.test/b", content="Bearer secretvalue"),
                page("https://site.test/c", content="tvly-fakesecret"),
                page("https://site.test/\npath"),
                page(published_date=123),
            ]
        }
        _, pages = self.client.discover(self.req)
        self.assertEqual([s.url for s in pages], ["https://guide.test/compare"])
        self.assertIsNone(pages[0].published)
        self.search.return_value = {
            "results": [
                page("https://trello.com/pricing", title="Trello plans", content="synthetic-credential")
            ]
        }
        self.assertFalse(self.client.gather(self.req, self.company))
        self.assertFalse(self.client.follow_up(self.req, self.company, "pricing"))

    def test_unverified_domains_skip_unverifiable_pricing_but_keep_other_research(self):
        self.search.return_value = {
            "results": [
                page(
                    "https://guide.test/product", title="WidgetCo", content="WidgetCo supports shared tasks."
                )
            ]
        }
        subject = Candidate(name="WidgetCo", reason="Direct comparison")
        pages = self.client.gather(self.req, subject)
        self.assertEqual([p.kind for p in pages], ["features"])
        self.assertFalse(self.client.scoped_search(self.req, subject, "pricing", "plans"))
        self.assertEqual(self.client.attempts, 2)
        self.assertIn("domain unverified", " ".join(self.client.warnings))

    def test_fixed_and_follow_up_calls_reject_credentials_and_domain_spoofing_before_io(self):
        req = ResearchRequest(capability="synthetic-credential")
        spoof = self.company.model_copy(update={"domain": "untrusted.test"})
        with self.assertRaises(ValueError):
            self.client.discover(req)
        with self.assertRaises(ValueError):
            self.client.gather(req, self.company)
        with self.assertRaises(ValueError):
            self.client.follow_up(req, self.company, "news")
        with self.assertRaises(ValueError):
            self.client.gather(self.req, spoof)
        self.assertEqual(self.client.attempts, 0)
        self.search.assert_not_called()
