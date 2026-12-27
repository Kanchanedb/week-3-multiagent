"""Synthetic company-only regressions derived from the Baker Hughes incident. No network access."""

from unittest import TestCase
from unittest.mock import patch

from marketlens.discovery import DiscoveryPlan, Proposal
from marketlens.models import Candidate, ResearchRequest, RunPolicy, Source
from marketlens.runtime import RunControl
from marketlens.search import ExaResearch, _names, _rank, keep_discovery, valid_rival_name
from marketlens.target import resolve_target
from marketlens.workflow import run_research


def page(key, title, text, host=""):
    return Source(
        id=key,
        kind="discovery",
        url=f"https://{host or key + '.test'}/{key}",
        title=title,
        excerpt=text,
    )


class CompanyDiscoveryTests(TestCase):
    def setUp(self):
        self.req = ResearchRequest(company="Windglass", industry="Windfarm services and equipment")
        self.offer = page(
            "products",
            "Windfarm services and equipment (WFSE) | Windglass",
            "We provide field support for turbine operators.",
            "windglass.com",
        )
        self.a = page(
            "first",
            "Windglass competitors",
            "No match in the first filing, but Windglass lists Northline as a principal WFSE competitor.",
        )
        self.b = page(
            "second",
            "Windglass competitors",
            "Other competitors include Redstone.\n"
            "> “WFSE competitors include Aster, Northline, and Dewpoint.”\n"
            "| Company | Revenue |\n| --- | --- |\n| Aster | 30 |",
        )

    def test_column_headings_are_not_vendors_and_legal_names_survive(self):
        table = page(
            "table",
            "Windglass competitors",
            "| Supplier Group | Annual sales |\n| :--- | ---: |\n| Northline Company | 10 |",
        )
        self.assertNotIn("Supplier Group", _names("Windglass", [table]))
        self.assertIn("Northline Company", _names("Windglass", [table]))
        for name in ["Company", "company", "Vendor", "Positioning", "Key Product Lines"]:
            self.assertFalse(valid_rival_name(name, "Windglass"))
        self.assertTrue(valid_rival_name("Northline Company", "Windglass"))

    def test_ordinary_descriptions_cannot_corroborate_a_heading_or_model_guess(self):
        pages = [
            page(k, "Windglass competitors", f"{vendor} is an energy technology company near the coast.")
            for k, vendor in [("west", "Aster"), ("east", "Dewpoint")]
        ]
        plan = DiscoveryPlan(
            topics=[],
            proposals=[
                Proposal(
                    name="Company",
                    source_ids=["west", "east"],
                    task_terms=["energy technology"],
                    relationship="direct",
                )
            ],
        )
        req = self.req.model_copy(update={"industry": "energy technology solutions"})
        self.assertFalse(_rank(req, [self.b, *pages], plan))

    def test_two_comparisons_and_the_printed_expansion_are_cited(self):
        for pages in ([self.offer, self.a, self.b], [self.b, self.a, self.offer]):
            (rival,) = _rank(self.req, pages)
            self.assertEqual((rival.name, rival.confidence), ("Northline", "moderate"))
            self.assertCountEqual(rival.source_ids, ["first", "second", "products"])
            self.assertIn("Windfarm services and equipment as WFSE", rival.reason)
            self.assertNotIn("WSAE", rival.reason)

    def test_abbreviation_requires_vendor_proof_and_two_matching_comparisons(self):
        for pages in (
            [self.a, self.b],
            [self.offer, self.a],
            [self.offer, self.b],
            [self.offer, self.a, self.b.model_copy(update={"url": "https://first.test/same"})],
            [self.offer.model_copy(update={"url": "https://different.com/"}), self.a, self.b],
            [
                self.offer.model_copy(update={"title": self.offer.title.replace("WFSE", "WXYZ")}),
                self.a,
                self.b,
            ],
        ):
            with self.subTest(pages=[s.id for s in pages]):
                self.assertFalse(_rank(self.req, pages))
        unrelated = self.req.model_copy(update={"industry": "warehouse automation"})
        self.assertFalse(_rank(unrelated, [self.offer, self.a, self.b]))

    def test_exclude_unrelated_lists_and_negation(self):
        for text in (
            "OtherCo's WFSE competitors include Northline and Dewpoint.",
            "OtherCo’s latest annual report\nWFSE competitors include Northline and Dewpoint.",
            "WFSE competitors include Dewpoint and Aster. Northline produces tractors.",
            "WFSE competitors include Dewpoint, but not Northline.",
            "WFSE customers include Aster, Northline, and Dewpoint.",
            "WFSE competitors include Northline Pro, Aster, and Dewpoint.",
            "WFSE competitors include Aster and Dewpoint. Other competitors include Northline.",
        ):
            with self.subTest(text=text):
                self.assertFalse(
                    _rank(self.req, [self.offer, self.a, self.b.model_copy(update={"excerpt": text})])
                )

    def test_own_name_is_never_an_offering(self):
        vendor = page("home", "North Bay", "We are North Bay.", "northbay.com")
        provider = ExaResearch("offline")
        self.addCleanup(provider.close)
        req = ResearchRequest(company="North Bay")
        subject = Candidate(name=req.company, reason="Target")
        self.assertFalse(resolve_target(provider, req, subject, [vendor]).category)

    def test_longer_slogan_cannot_displace_the_only_product_description(self):
        req = ResearchRequest(company="Windglass")
        offer = page(
            "products", "Windglass products", "Windglass makes industrial heat pumps.", "windglass.com"
        )
        slogan = offer.model_copy(
            update={
                "excerpt": "A brighter future starts with a better tomorrow. Explore our mission and our values."
            }
        )
        for first, second in ((offer, slogan), (slogan, offer)):
            pages = {}
            keep_discovery(pages, first, req)
            keep_discovery(pages, second, req)
            self.assertEqual(list(pages.values()), [offer])

    def test_many_headings_dont_replace_a_supported_description(self):
        provider = ExaResearch("offline")
        self.addCleanup(provider.close)
        req = ResearchRequest(company="Windglass")
        subject = Candidate(name=req.company, reason="Target")
        pages = [
            page(
                "home",
                "Windglass",
                "Windglass manufactures industrial heat pumps for factories.",
                "windglass.com",
            ),
            page(
                "review", "Windglass vs Eastbend", "Eastbend produces industrial heat pumps for warehouses."
            ),
        ]
        for i, topic in enumerate(
            (
                "Gas turbines",
                "Water filters",
                "Solar panels",
                "Heat exchangers",
                "Cooling towers",
                "Steam turbines",
                "Fuel cells",
                "Air purifiers",
            )
        ):
            pages.append(page(f"p{i}", f"{topic} | Windglass", "Learn more.", "windglass.com"))
        self.assertEqual(resolve_target(provider, req, subject, pages).category, "industrial heat pumps")

    def test_company_only_research_dispatches_real_names_with_or_without_planner(self):
        landing = page(
            "home",
            "Windglass",
            "We are Windglass. We provide energy technology solutions for producers. "
            "We offer industrial pumps, gas turbines, power plants, electric motors, "
            "steam turbines, cooling towers, and power systems.",
            "windglass.com",
        )
        pages = [landing, self.offer, self.a, self.b]
        queries = []

        def lookup(query, **options):
            queries.append(query)
            results = (
                pages[:2] if "company overview" in query else pages[2:] if "alternatives to" in query else []
            )
            return {"results": [{"url": p.url, "title": p.title, "content": p.excerpt} for p in results]}

        class Planner:
            def discover(self, req, evidence):
                return DiscoveryPlan(topics=["energy technology solutions"], proposals=[])

        self.enterContext(patch("httpx.HTTPTransport.handle_request", side_effect=AssertionError("offline")))
        self.enterContext(patch("marketlens.exa.ExaClient.search", side_effect=lookup))
        for maximum in ("tavily", "openai"):
            with self.subTest(maximum=maximum):
                queries.clear()
                provider = ExaResearch("offline")
                self.addCleanup(provider.close)
                req = ResearchRequest(company="windglass", max_depth=maximum)
                report = run_research(
                    req,
                    research=provider,
                    analyst=Planner() if maximum == "openai" else None,
                    control=RunControl(RunPolicy(search_provider="exa", search_limit=8)),
                )
                self.assertEqual(report.request, req)
                self.assertEqual(report.inferred_category, self.req.industry)
                self.assertEqual([p.candidate.name for p in report.profiles], ["Northline"])
                self.assertTrue(any('"Northline"' in q and "product features" in q for q in queries))
                self.assertFalse(any('"Company"' in q or "Asana" in q for q in queries))
                self.assertLessEqual(len(queries), 8)
