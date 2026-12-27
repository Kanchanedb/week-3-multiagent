"""Synthetic financial listings and comparisons through the full offline research graph."""

import os
from unittest import TestCase
from unittest.mock import patch

import httpx
from streamlit.testing.v1 import AppTest

from marketlens.discovery import DiscoveryPlan, Proposal
from marketlens.models import ResearchRequest
from marketlens.search import TavilyResearch
from marketlens.workflow import run_research
from tests.test_company_search import FACTORY, SUPPLIERS, row, vendor

BAKER = vendor(
    "Baker Hughes", "bakerhughes.com", "Baker Hughes provides oilfield services for energy companies."
)
LISTING = row(
    "finance.test/issuer", "Issuer profile", "Baker Hughes Company (NASDAQ: BKR) reported earnings."
)


def comparison(name):
    return row(
        f"guide.test/{name.lower()}",
        f"Baker Hughes vs {name}",
        f"{name} provides oilfield services for drilling operators.",
    )


class Planner:
    """Deliberately suggest the ticker using a real citation from the supplied pages."""

    def __init__(self, ticker):
        self.ticker = ticker
        self.refs = []

    def discover(self, req, pages):
        self.refs = [s.id for s in pages if self.ticker in s.excerpt and req.industry in s.excerpt]
        proposal = Proposal(
            name=self.ticker, source_ids=self.refs, task_terms=[req.industry], relationship="direct"
        )
        return DiscoveryPlan(proposals=[proposal], topics=[])


class TickerWorkflowTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("offline")))
        self.enterContext(
            patch.object(httpx.HTTPTransport, "handle_request", side_effect=AssertionError("offline"))
        )
        self.search = self.enterContext(
            patch("marketlens.search.TavilyClient.search", side_effect=self.lookup)
        )
        self.company = "Baker Hughes"
        self.overview = BAKER
        self.comparisons = [comparison("BKR")]
        self.later = []
        self.market = []
        self.rival_lookup = []
        self.ticker_lookup = []

    def lookup(self, query, **kwargs):
        results = []
        if "official website" in query and self.company in query:
            results = self.overview
        elif "official website" in query and '"SLB"' in query:
            results = self.rival_lookup
        elif "official website" in query and '"BKR"' in query and "stock ticker" in query:
            results = self.ticker_lookup
        elif "alternatives to" in query:
            results = self.comparisons
        elif "alternative comparison" in query:
            results = self.later
        elif "companies providers comparison" in query:
            results = self.market
        return {"results": results}

    def research(self, ticker=None, *, planner=None):
        adapter = TavilyResearch("offline")
        self.addCleanup(adapter.close)
        req = ResearchRequest(company=self.company, max_depth="openai" if planner else "tavily")
        brief = run_research(req, research=adapter, analyst=planner)
        self.brief = brief
        self.assertEqual(brief.baseline.candidate.name, self.company)
        if planner:
            self.assertTrue(planner.refs)
            self.assertEqual(brief.usage.model_calls, 1)
        self.queries = [call.kwargs["query"] for call in self.search.call_args_list]
        if ticker:
            self.assertNotRegex(" ".join(self.queries), rf"(?i)\b{ticker}\b")
        return [p.candidate.name for p in brief.profiles]

    def test_uppercase_brand_without_issuer_evidence_is_still_researched(self):
        self.comparisons = [comparison("SLB")]
        self.assertEqual(self.research(), ["SLB"])
        self.assertTrue(any('"SLB"' in query for query in self.queries))

    def test_lookup_for_unexplained_abbreviation_finds_issuer_within_budget(self):
        self.comparisons.append(comparison("SLB"))
        self.ticker_lookup = [LISTING]
        self.assertEqual(self.research(), ["SLB"])
        ticker_queries = [q for q in self.queries if '"BKR"' in q]
        self.assertEqual(len(ticker_queries), 1)
        self.assertIn("stock ticker", ticker_queries[0])
        self.assertLessEqual(self.brief.usage.searches, self.brief.usage.search_limit)
        self.assertEqual(len(self.brief.alias_refs), 1)
        self.assertIn("BKR", " ".join(self.brief.discovery_notes))

    def test_issuer_listing_overrides_repeated_comparisons_and_planner_before_top_three(self):
        self.overview = [*BAKER, LISTING]
        self.comparisons += [
            row("trade.test/energy", "Baker Hughes alternatives", "BKR offers oilfield services in Texas."),
            comparison("SLB"),
            comparison("Halliburton"),
            comparison("Weatherford"),
        ]
        names = self.research("BKR", planner=Planner("BKR"))
        self.assertCountEqual(names, ["SLB", "Halliburton", "Weatherford"])

    def test_form_submission_links_the_listing_instead_of_rendering_a_ticker_profile(self):
        self.overview = [*BAKER, LISTING]
        self.comparisons += [comparison("SLB"), comparison("Halliburton"), comparison("Weatherford")]
        with patch("marketlens.workflow.dotenv_values", return_value={"TAVILY_API_KEY": "offline"}):
            app = AppTest.from_file("../app.py", default_timeout=12).run()
            next(s for s in app.selectbox if s.label == "Maximum allowed depth").select("tavily").run()
            app.text_input[0].set_value("Baker Hughes")
            next(b for b in app.form_submit_button if b.label == "Run live research").click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        brief = app.session_state.briefing
        self.assertCountEqual(
            [p.candidate.name for p in brief.profiles], ["SLB", "Halliburton", "Weatherford"]
        )
        self.assertEqual([s.url for s in brief.sources if s.id in brief.alias_refs], [LISTING["url"]])
        html = " ".join(item.value for item in app.html)
        self.assertIn("Baker Hughes vs. competitors", html)
        self.assertIn("Company alias evidence", html)
        self.assertNotIn("Asana vs. competitors", html)
        self.assertNotIn('"BKR"', " ".join(c.kwargs["query"] for c in self.search.call_args_list))

    def test_later_corroboration_removes_a_previously_plausible_ticker_before_dispatch(self):
        self.comparisons.append(comparison("SLB"))
        self.later = [LISTING]
        self.assertEqual(self.research("BKR"), ["SLB"])
        self.assertTrue(any("alternative comparison" in q for q in self.queries))

    def test_listing_from_first_rival_lookup_prevents_a_stale_second_lookup(self):
        self.comparisons += [
            comparison("SLB"),
            row("trade.test/services", "Baker Hughes alternatives", "SLB offers offshore oilfield services."),
        ]
        self.rival_lookup = [LISTING]
        self.assertEqual(self.research("BKR"), ["SLB"])
        self.assertTrue(any('"SLB"' in q and "official website" in q for q in self.queries))

    def test_another_issuer_cannot_return_as_a_model_follow_up_or_category_peer(self):
        self.company = "Windglass"
        self.overview = [
            *FACTORY,
            row("exchange.test/issuer", "Issuer directory", "Windglass Co (NYSE: XYZ) issued a statement."),
        ]
        self.comparisons = [
            row("check.test/list", "Windglass alternatives", "Buyers consider XYZ for industrial heat pumps.")
        ]
        self.market = [
            *SUPPLIERS,
            row("guide.test/heat", "Supplier guide", "XYZ makes industrial heat pumps for shops."),
            row("energy.test/heat", "Supplier list", "XYZ produces industrial heat pumps for schools."),
        ]
        self.assertEqual(self.research("XYZ", planner=Planner("XYZ")), ["Eastbend"])
        self.assertTrue(any("companies providers comparison" in q for q in self.queries))
