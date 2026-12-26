"""Offline issuer and buying-task checks. All publishers and comparisons are synthetic."""

from datetime import date
from unittest import TestCase

from marketlens.discovery import DiscoveryPlan, Proposal, validate_plan
from marketlens.entities import entity_key, issuer_aliases
from marketlens.models import Candidate, ResearchRequest, Source
from marketlens.peers import market_peers
from marketlens.report import BriefView, render_markdown
from marketlens.search import TavilyResearch, _comparison_terms, _rank, _sector, keep_discovery
from marketlens.vocabulary import infer_category
from marketlens.workflow import run_research
from marketlens.workspace import Reader

REQUEST = ResearchRequest(company="Baker Hughes", industry="oilfield services")


def page(title, text="", site="review", kind="discovery"):
    return Source(title=title, excerpt=text, url=f"https://{site}.test/research", id=site, kind=kind)


class IssuerTests(TestCase):
    def test_listing_spellings_and_legal_forms_exclude_the_same_company(self):
        comparison = page("Baker Hughes vs BKR", "BKR supplies oilfield services.")
        for title in (
            "Baker Hughes Company (NASDAQ: BKR)",
            "Baker Hughes Co. (BKR:NASDAQ)",
            "Baker Hughes's (**NASDAQ: BKR**)",
            "Baker Hughes (NasdaqGS:BKR)",
            "Baker Hughes (BKR)",
            "Baker Hughes (BKR) NASDAQ",
            "BKR - Baker Hughes Company Stock Quote",
            "Baker Hughes trades on the Nasdaq under the symbol BKR.",
            "The ticker symbol for Baker Hughes is BKR.",
            "Baker Hughes’s stock ticker is BKR.",
        ):
            with self.subTest(title=title):
                listing = page(title, site="exchange")
                self.assertEqual(issuer_aliases("baker hughes", [listing]), {"BKR": "exchange"})
                self.assertEqual(_rank(REQUEST, [comparison, listing]), [])
        self.assertEqual(entity_key("Baker Hughes Company"), entity_key("Baker Hughes, Inc."))
        self.assertEqual(entity_key("Baker Hughes (BKR)"), entity_key("Baker Hughes"))
        self.assertEqual(entity_key("BKR Stock"), entity_key("BKR"))
        both = page("Baker Hughes (BKR) vs SLB", "Both provide oilfield services.")
        self.assertEqual([c.name for c in _rank(REQUEST, [both])], ["SLB"])
        self.assertEqual(
            _rank(REQUEST, [page("Baker Hughes vs Baker Hughes Company", "Both offer oilfield services.")]),
            [],
        )

    def test_explicit_quote_heading_can_bind_a_separate_stock_label(self):
        quote = page("Stock Info | Baker Hughes", "Stock Quote: NASDAQ GS: BKR")
        self.assertEqual(issuer_aliases("Baker Hughes", [quote]), {"BKR": "review"})
        self.assertEqual(issuer_aliases("Another Issuer", [quote]), {})
        self.assertEqual(
            issuer_aliases("Westwind", [page("Westwind Ltd (NYSE: WND.A)")]), {"WND.A": "review"}
        )
        self.assertEqual(
            infer_category("Westwind", "Westwind Ltd (NYSE: WND.A) supplies drilling equipment."),
            "drilling equipment",
        )

    def test_another_company_and_non_financial_labels_are_not_tickers(self):
        for title in (
            "Baker Hughes vs SLB (NYSE: SLB)",
            "Baker Hughes FAQ: SLB",
            "Baker Hughes (US) shares details",
            "Baker Hughes (UK) charges $50",
            "Baker Hughes (2025) said the share price declined",
            "FAQ about Baker Hughes",
            "Baker Hughes is a competitor to Shore (NASDAQ: BKR)",
        ):
            with self.subTest(title=title):
                self.assertEqual(issuer_aliases("Baker Hughes", [page(title)]), {})
        both = page("Baker Hughes (NASDAQ: BKR) vs SLB – Baker Hughes stock comparison")
        self.assertEqual(issuer_aliases("Baker Hughes", [both]), {"BKR": "review"})
        comparison = page(
            "Baker Hughes Company (NASDAQ: BKR) vs SLB (NYSE: SLB)", "SLB offers oilfield services."
        )
        self.assertEqual([c.name for c in _rank(REQUEST, [comparison])], ["SLB"])
        # Outside this run the same letters could identify an unrelated supplier.
        other = page("Acme vs BKR", "BKR provides oilfield services.")
        self.assertEqual(
            [c.name for c in _rank(REQUEST.model_copy(update={"company": "Acme"}), [both, other])], ["BKR"]
        )

    def test_repeated_url_cannot_erase_a_ticker_declaration(self):
        listing = page("Issuer", "Baker Hughes (NASDAQ: BKR)")
        comparison = page("Baker Hughes vs BKR", "BKR provides oilfield services.")
        for order in ([listing, comparison], [comparison, listing]):
            pages = {}
            for result in order:
                keep_discovery(pages, result, REQUEST)
            self.assertEqual(list(pages.values()), [listing])

    def test_issuer_evidence_beyond_the_model_window_invalidates_name_and_topic(self):
        comparison = page("Baker Hughes vs BKR", "BKR offers oilfield services.")
        plan = DiscoveryPlan(
            topics=["BKR products", "drilling equipment"],
            proposals=[
                Proposal(
                    name="BKR", source_ids=["review"], task_terms=["oilfield services"], relationship="direct"
                )
            ],
        )
        pages = [comparison, *(page("Industry news", site=f"trade{i}") for i in range(20))]
        pages.append(page("Baker Hughes [NASDAQ: BKR]", site="exchange"))
        checked = validate_plan(plan, REQUEST, pages)
        self.assertEqual(checked.topics, ["drilling equipment"])
        self.assertFalse(checked.proposals)
        self.assertFalse(_rank(REQUEST, pages, plan))

    def test_product_research_can_disqualify_a_ticker_before_analysis_and_export(self):
        class Research:
            def discover(self, req):
                return [
                    Candidate(name=name, reason="Reported competitor", source_ids=["review"])
                    for name in ("BKR", "SLB")
                ], [page("Baker Hughes alternatives", "BKR and SLB provide oilfield services.")]

            def gather(self, req, candidate):
                if candidate.name == "BKR":
                    return [
                        page("Baker Hughes Company (NASDAQ: BKR)", "Issuer overview.", "listing", "features")
                    ]
                return []

        brief = run_research(REQUEST, mode="tavily", research=Research())
        self.assertEqual([p.candidate.name for p in brief.profiles], ["SLB"])
        self.assertIn("BKR", " ".join(brief.discovery_notes))
        self.assertEqual(len(brief.alias_refs), 1)
        self.assertEqual(
            next(s.url for s in brief.sources if s.id in brief.alias_refs), "https://listing.test/research"
        )
        for presentation in (render_markdown(brief), Reader(BriefView(brief)).render("Synthetic")):
            self.assertIn("Company alias evidence", presentation)
            self.assertIn("https://listing.test/research", presentation)
            self.assertNotIn("vs. BKR", presentation)


class AdaptiveScopeTests(TestCase):
    def test_broad_requests_are_independent_of_the_company(self):
        for industry in ("AI agents", "database software", "big data", "data + AI", "AI SDLC"):
            scopes = [
                ResearchRequest(company=name, industry=industry)
                for name in ("Blitzy", "Databricks", "Orchid")
            ]
            self.assertEqual(len({(_sector(req), _comparison_terms(req)) for req in scopes}), 1)
        self.assertEqual(_sector(ResearchRequest(company="EDB", industry="Database software")), "other")
        self.assertEqual(_sector(ResearchRequest(company="Blitzy", industry="AI agents")), "other")

    def test_industrial_buyers_do_not_inherit_software_or_lodging_queries(self):
        for industry in ("drilling equipment rentals", "power tools", "mobile projectors", "project finance"):
            req = ResearchRequest(company="Industrial", industry=industry)
            self.assertEqual(_sector(req), "other")
            pricing = TavilyResearch._plan(
                req, Candidate(name=req.company, reason="Buyer"), "pricing", date.today(), False, ""
            )
            self.assertNotIn("per user", pricing.text)
            self.assertNotIn("booking", pricing.text)
            picks = _rank(
                req,
                [
                    page("Industrial vs Airbnb", "Airbnb provides vacation rentals.", "travel"),
                    page("Industrial vs Arbor", f"Arbor supplies {industry}."),
                ],
            )
            self.assertEqual([c.name for c in picks], ["Arbor"])

    def test_company_name_alone_cannot_prove_work_and_real_supplier_names_survive(self):
        name = "Acme Oilfield Services"
        title = f"Baker Hughes vs {name}"
        self.assertFalse(_rank(REQUEST, [page(title, f"{name} sells groceries.")]))
        self.assertEqual(
            [c.name for c in _rank(REQUEST, [page(title, f"{name} supplies oilfield services.")])], [name]
        )
        suppliers = [
            page("Trade", f"{name} offers oilfield services in Canada."),
            page("Review", f"{name} supplies oilfield services offshore.", "trade"),
        ]
        peers = market_peers(REQUEST, Candidate(name=REQUEST.company, reason="Target"), suppliers, [])
        self.assertEqual([c.name for c in peers], [name])

    def test_no_credit_for_negations_customer_mentions_or_a_different_suppliers_work(self):
        for body in (
            "PetroTech does not provide oilfield services.",
            "Baker Hughes offers oilfield services while PetroTech sells groceries.",
            "PetroTech sells groceries whereas Baker Hughes offers oilfield services.",
            "Baker Hughes supplies oilfield services and PetroTech makes groceries.",
            "PetroTech is a customer of Baker Hughes for oilfield services.",
            "PetroTech is a buyer of oilfield services.",
            "PetroTech is not a provider of oilfield services.",
        ):
            with self.subTest(body=body):
                self.assertFalse(_rank(REQUEST, [page("Baker Hughes vs PetroTech", body)]))

    def test_no_fixed_rival_veto_when_sources_explicitly_support_the_same_task(self):
        req = ResearchRequest(company="Studio", industry="project management")
        comparison = page("Studio vs Figma", "Figma offers project management for studios.")
        self.assertEqual([c.name for c in _rank(req, [comparison])], ["Figma"])
