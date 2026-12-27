"""Synthetic Exa transport regressions for the Asana alternatives follow-ups."""

import json
from unittest import TestCase
from unittest.mock import patch

import httpx

from benchmarks.retrieval import DAY, SCOPE, SUBJECT, page
from marketlens.analysis import extract, verify
from marketlens.models import Candidate
from marketlens.retrieval_plan import Need
from marketlens.routing import price_conflict_ids
from marketlens.search import ExaResearch
from marketlens.workflow import _gap

SHEET = Candidate(name="Smartsheet", domain="smartsheet.com", reason="Synthetic comparison")
PRICE = Need("pricing", "price", "unverified")


class FollowUpEfficiency(TestCase):
    def setUp(self):
        self.web = ExaResearch("test-credential", follow_up=True)
        self.addCleanup(self.web.close)
        self.send = self.enterContext(patch.object(httpx.HTTPTransport, "handle_request"))
        self.send.return_value = httpx.Response(200, json={"results": []})

    def payload(self):
        return json.loads(self.send.call_args.args[0].content)

    def test_initial_plan_hint_adds_no_evidence_or_duplicate_topic(self):
        self.assertEqual(self.web.scoped_search(SCOPE, SHEET, "pricing", "pricing"), [])
        body = self.payload()
        self.assertIn("smartsheet.com/pricing", body["query"])
        self.assertEqual(body["query"].split().count("pricing"), 1)
        self.assertEqual(body["includeDomains"], [SHEET.domain])
        self.assertEqual(body["contents"]["maxAgeHours"], 24)

    def test_amountless_plan_drives_one_member_rate_search_and_same_url_can_resolve(self):
        def response(**content):
            row = {
                "url": "https://www.smartsheet.com/pricing?campaign=NEVER_SHARE",
                "title": "Smartsheet pricing",
                **content,
            }
            return httpx.Response(200, json={"results": [row]})

        self.send.side_effect = [
            response(highlights=["Billed yearly 1-10 Members, unlimited Contributors. NEVER_ECHO"]),
            response(text="Example USD 17 per member per month billed yearly."),
        ]
        first = self.web.scoped_search(SCOPE, SHEET, "pricing", "pricing")
        need = _gap(SHEET, first, SCOPE, DAY)
        self.assertEqual(need.field, "price")
        more = self.web.scoped_search(SCOPE, SHEET, "pricing", "subscription cost", need=need, prior=first)
        query = self.payload()["query"]
        self.assertIn("USD per member per month", query)
        self.assertIn("10 seats", query)
        self.assertEqual(query.count("subscription cost"), 1)
        self.assertNotIn("NEVER_", str(self.payload()))
        self.assertNotIn("FAQ", query)
        self.assertEqual(more[0].url, first[0].url)
        verified, _ = verify(extract(SHEET, more, SCOPE, DAY), more, SCOPE, DAY)
        self.assertIn("USD 17", verified.pricing.text)
        self.web.follow_up(SCOPE, SHEET, "pricing", need=need, prior=first)
        self.assertEqual(self.send.call_count, 2)

    def test_only_primary_offer_pages_can_select_the_member_query(self):
        text = "Billed annually for 1-10 members."
        prior = [
            page("external", text, "pricing", path="pricing", host="other.example"),
            page("post", text, "pricing", path="blog/pricing"),
            page("feature", text, path="pricing"),
        ]
        self.web.follow_up(SCOPE, SUBJECT, "pricing", need=PRICE, prior=prior)
        self.assertIn("plan comparison", self.payload()["query"])
        self.assertNotIn("per member", self.payload()["query"])

    def test_non_us_price_query_uses_local_scope_without_inventing_currency(self):
        req = SCOPE.model_copy(update={"region": "Canada"})
        prior = [page("plans", "5 members", "pricing", path="plans")]
        self.web.follow_up(req, SUBJECT, "pricing", need=PRICE, prior=prior)
        query = self.payload()["query"]
        self.assertIn("Canada", query)
        self.assertIn("per member", query)
        self.assertNotIn("USD", query)

    def test_buyer_lookup_narrows_only_after_three_distinct_official_pages(self):
        need = Need("features", "positioning", "unverified")
        pages = [page(f"f{i}", "Asana supports project tracking.") for i in range(3)]
        sparse = [*pages[:2], pages[0], page("ad", "Asana", host="ads.example")]
        for prior, expected in ((pages, 3), (sparse, 5)):
            with self.subTest(expected=expected):
                web = ExaResearch("test-credential", follow_up=True)
                self.addCleanup(web.close)
                web.follow_up(SCOPE, SUBJECT, "features", need=need, prior=prior)
                self.assertEqual(self.payload()["numResults"], expected)
                self.assertIn("built for small project teams", self.payload()["query"])

    def test_disputed_rate_keeps_full_search_window_and_both_sources(self):
        prior = [
            page(f"rate{i}", f"Core USD {i} per user per month billed annually.", "pricing", path=path)
            for i, path in ((12, "pricing"), (14, "plans"))
        ]
        prior.append(page("other", "Contact sales", "pricing", path="price"))
        need = _gap(SUBJECT, prior, SCOPE, DAY)
        self.assertEqual(need.field, "conflict")
        added = self.web.follow_up(SCOPE, SUBJECT, "pricing", need=need, prior=prior)
        self.assertEqual(self.payload()["numResults"], 5)
        self.assertIn("effective date", self.payload()["query"])
        self.assertEqual(price_conflict_ids(SUBJECT, prior + added, SCOPE, DAY), {"rate12", "rate14"})
