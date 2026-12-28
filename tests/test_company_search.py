"""Invented companies and publishers exercise the normal graph with no provider access."""

import os
from unittest import TestCase
from unittest.mock import patch

import httpx
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

from marketlens.comparison import eligible_rival
from marketlens.discovery import DiscoveryPlan
from marketlens.models import Briefing, ResearchRequest, RunPolicy
from marketlens.report import render_markdown
from marketlens.runtime import RunControl
from marketlens.search import TavilyResearch, domain_for
from marketlens.workflow import ResearchError, run_research


def row(url, title, content):
    return {"url": "https://" + url, "title": title, "content": content}


def vendor(name, domain, description):
    return [
        row(domain + "/product", name + " products", description),
        row(domain + "/about", "About " + name, name + " was established in 1981."),
    ]


FACTORY = vendor(
    "Windglass", "windglass.co.uk", "Windglass manufactures industrial heat pumps for factories."
)
SERVICE = vendor("Windglass", "windglass.io", "Windglass provides fleet maintenance services in Canada.")
SUPPLIERS = [
    row("buyer.test/heat", "Supplier guide", "Eastbend makes industrial heat pumps for food processors."),
    row("trade.test/heat", "Manufacturers", "Eastbend produces industrial heat pumps for warehouses."),
]


class CompanySearchTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(
            patch("marketlens.workflow.dotenv_values", return_value={"TAVILY_API_KEY": "offline"})
        )
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("offline")))
        self.model = self.enterContext(
            patch.object(httpx.HTTPTransport, "handle_request", side_effect=AssertionError("offline"))
        )
        self.search = self.enterContext(
            patch("marketlens.search.TavilyClient.search", side_effect=self.lookup)
        )
        self.overviews = FACTORY
        self.market = SUPPLIERS
        self.comparisons = []
        self.queries = []

    def lookup(self, query, **options):
        self.queries.append(query)
        result = []
        if "official website" in query and "Windglass" in query:
            result = self.overviews
        elif "companies providers comparison" in query:
            result = self.market
        elif "alternative comparison" in query:
            result = self.comparisons
        elif "product features" in query and "Windglass" in query:
            result = self.overviews[:1]
        return {"results": result, "usage": {"credits": 1}}

    def execute(self, name="Windglass", cap=8, **options):
        req = ResearchRequest(company=name, max_depth="tavily", **options)
        adapter = TavilyResearch("offline")
        self.addCleanup(adapter.close)
        brief = run_research(req, research=adapter, control=RunControl(RunPolicy(search_limit=cap)))
        self.assertEqual(brief.request, req)
        self.assertEqual(brief.usage.searches, self.search.call_count)
        self.assertLessEqual(brief.usage.searches, cap)
        self.assertEqual(brief.usage.metrics.search_credits, self.search.call_count)
        self.assertEqual(Briefing.model_validate_json(brief.model_dump_json()), brief)
        self.model.assert_not_called()
        return brief

    def test_name_alone_learns_category_and_finds_suppliers_without_a_named_comparison(self):
        self.assertFalse(domain_for("Windglass"))
        brief = self.execute()
        self.assertEqual((brief.request.industry, brief.request.audience, brief.request.region), ("", "", ""))
        self.assertEqual(brief.inferred_category, "industrial heat pumps")
        self.assertEqual(brief.baseline.candidate.domain, "windglass.co.uk")
        self.assertEqual(len(brief.baseline.candidate.domain_source_ids), 2)
        self.assertTrue(brief.baseline.features)
        self.assertEqual([p.candidate.name for p in brief.profiles], ["Eastbend"])
        supplier = brief.profiles[0]
        self.assertEqual(
            (supplier.candidate.relationship, supplier.candidate.confidence), ("potential", "weak")
        )
        self.assertEqual(len(supplier.candidate.source_ids), 2)
        self.assertFalse(eligible_rival(supplier))
        self.assertIn("too little corroborated evidence", brief.summary)
        md = render_markdown(brief)
        for evidence in (*SUPPLIERS, *FACTORY):
            self.assertIn(evidence["url"], md)
        self.assertIn("Inferred category", md)
        self.assertIn("Potential competitor", md)
        for unrelated in ("small teams", "project management", "Asana", "United States", "per user"):
            self.assertNotIn(unrelated, " ".join(self.queries) + md)
        self.assertTrue(any("industrial heat pumps" in q and "Windglass" not in q for q in self.queries))

    def test_typed_category_takes_priority_and_keeps_legal_name_in_brief(self):
        self.comparisons = [
            row(
                "trade.test/vs", "Windglass vs AltaWorks", "AltaWorks makes industrial heat pumps in Germany."
            )
        ]
        brief = self.execute("Windglass, Inc.", industry="heat pumps", region="Germany")
        self.assertEqual(brief.request.company, "Windglass, Inc.")
        self.assertFalse(brief.inferred_category)
        self.assertEqual(brief.baseline.candidate.domain, "windglass.co.uk")
        self.assertEqual(
            [(p.candidate.name, p.candidate.relationship) for p in brief.profiles], [("AltaWorks", "direct")]
        )
        self.assertTrue(any("heat pumps" in q and "Germany" in q for q in self.queries))

    def test_ambiguous_name_stops_before_product_search_and_market_can_disambiguate(self):
        self.overviews = FACTORY + SERVICE
        with self.assertRaisesRegex(ResearchError, "Several companies.*category"):
            self.execute()
        self.assertEqual(self.search.call_count, 2)
        self.assertFalse(any("official pricing" in q for q in self.queries))
        self.search.reset_mock()
        self.market = []
        brief = self.execute(region="Canada")
        self.assertEqual(brief.baseline.candidate.domain, "windglass.io")
        self.assertEqual(brief.inferred_category, "fleet maintenance services")
        self.assertNotIn("heat pumps", brief.model_dump_json())

    def test_single_matching_overview_can_guide_research_but_cannot_authorize_pricing(self):
        self.overviews = FACTORY[:1]
        brief = self.execute(cap=3)
        self.assertFalse(brief.baseline.candidate.domain)
        self.assertEqual(brief.inferred_category, "industrial heat pumps")
        self.assertTrue(brief.baseline.candidate.source_ids)
        self.assertIn("Unconfirmed company overview", render_markdown(brief))
        self.assertFalse(any("official pricing" in q for q in self.queries))

    def test_brand_title_beats_a_slogan_and_the_category_must_resolve_to_a_citation(self):
        self.overviews = [
            row("windglass.com/", "Windglass | Food processing equipment", "We build to a high standard."),
        ]
        brief = self.execute()
        self.assertEqual(brief.inferred_category, "Food processing equipment")
        self.assertEqual(len(brief.category_refs), 1)
        self.assertIn("Category evidence", render_markdown(brief))
        self.assertFalse(any("a high standard" in q for q in self.queries))
        exported = brief.model_dump()
        exported["inferred_category"] = "unrelated office supplies"
        with self.assertRaisesRegex(ValidationError, "target citation"):
            Briefing.model_validate(exported)

    def test_two_company_profiles_can_establish_a_category_without_a_website(self):
        self.overviews = [
            row(
                "guide.test/report", "Annual review", "Windglass provides airport shuttle services in Paris."
            ),
            row(
                "travel.test/report",
                "Transit options",
                "Windglass offers airport shuttle services for passengers.",
            ),
        ]
        self.comparisons = [
            row("buyer.test/review", "Windglass vs Orbital", "Orbital provides airport shuttle services.")
        ]
        brief = self.execute()
        self.assertEqual(brief.inferred_category, "airport shuttle services")
        self.assertEqual(len(brief.category_refs), 2)
        self.assertEqual([p.candidate.name for p in brief.profiles], ["Orbital"])
        self.assertFalse(brief.baseline.candidate.domain)
        self.assertFalse(any("official pricing" in q for q in self.queries))

    def test_default_auto_can_extract_a_literal_market_phrase_without_inventing_it(self):
        self.overviews = vendor(
            "Windglass",
            "windglass.co.uk",
            "Windglass helps facilities cut costs using industrial heat pumps.",
        )

        class Analyst:
            def discover(self, req, pages):
                return DiscoveryPlan(topics=["unrelated cargo planes", "industrial heat pumps"], proposals=[])

        brief = run_research(ResearchRequest(company="Windglass"), analyst=Analyst())
        self.assertEqual(brief.inferred_category, "industrial heat pumps")
        self.assertEqual(len(brief.category_refs), 1)
        self.assertEqual(brief.usage.model_calls, 1)
        self.assertLessEqual(brief.usage.searches, 15)
        self.assertNotIn("unrelated cargo planes", brief.model_dump_json())
        self.assertFalse(any("unrelated cargo planes" in q for q in self.queries))

    def test_copied_claims_vendor_pages_and_different_tasks_cannot_fill_empty_slots(self):
        for other in [
            row("syndication.test/guide", "Reprint", SUPPLIERS[0]["content"]),
            row("blog.buyer.test/list", "Same publisher", SUPPLIERS[1]["content"]),
            row("eastbend.com/products", "Eastbend", SUPPLIERS[1]["content"]),
            row("trade.test/offers", "Suppliers", "Eastbend offers air compressors."),
            row("trade.test/offers", "Suppliers", "Eastbend does not manufacture industrial heat pumps."),
        ]:
            with self.subTest(url=other["url"]):
                self.search.reset_mock()
                self.market = [SUPPLIERS[0], other]
                self.assertFalse(self.execute().profiles)

    def test_name_only_unknown_company_has_actionable_failure_without_unrelated_results(self):
        self.overviews = [row("random.test/home", "Something else", "A totally different company.")]
        with self.assertRaisesRegex(ResearchError, "Add a product category"):
            self.execute()
        self.assertLessEqual(self.search.call_count, 8)

    def test_select_namesake_updates_draft_and_waits_for_submission(self):
        self.overviews = FACTORY + SERVICE
        self.market = []
        app = AppTest.from_file("../app.py", default_timeout=12).run()
        next(s for s in app.selectbox if s.label == "Maximum allowed depth").select("tavily").run()
        app.text_input[0].set_value("Windglass")
        app.button(key="run_research").click().run()
        self.assertFalse(app.exception)
        before = self.search.call_count
        buttons = [b for b in app.button if b.label.startswith("Use windglass.")]
        self.assertEqual(len(buttons), 2)
        next(b for b in buttons if "windglass.io" in b.label).click().run()
        self.assertFalse(app.exception)
        self.assertEqual(self.search.call_count, before)
        self.assertEqual(
            next(x for x in app.text_input if x.label == "Product category").value,
            "fleet maintenance services",
        )
        self.overviews = SERVICE + FACTORY
        app.button(key="run_research").click().run()
        self.assertFalse(app.exception)
        self.assertGreater(self.search.call_count, before)
        self.assertEqual(app.session_state.briefing.baseline.candidate.domain, "windglass.io")
        self.model.assert_not_called()

    def test_real_streamlit_form_and_export_keep_market_context_separate(self):
        app = AppTest.from_file("../app.py", default_timeout=12).run()
        next(s for s in app.selectbox if s.label == "Maximum allowed depth").select("tavily").run()
        app.text_input[0].set_value("Windglass")
        app.button(key="run_research").click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        html = " ".join(item.value for item in app.html)
        self.assertIn("Windglass", html)
        self.assertIn("Eastbend", html)
        self.assertIn("Potential competitor", html)
        self.assertIn("industrial heat pumps", html)
        self.assertNotIn("Asana vs.", html)
        self.model.assert_not_called()
