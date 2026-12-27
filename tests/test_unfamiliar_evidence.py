"""Invented suppliers and excerpts exercise shared offering rules without any providers."""

from datetime import date
from unittest import TestCase
from unittest.mock import patch

from marketlens.analysis import extract, verify
from marketlens.comparison import eligible_rival
from marketlens.discovery import DiscoveryPlan, Proposal
from marketlens.models import Candidate, Claim, Profile, ResearchRequest, Source
from marketlens.peers import market_peers
from marketlens.search import TavilyResearch
from marketlens.semantic import prepare_review
from marketlens.target import TargetEvidence
from marketlens.workflow import run_research
from tests.test_company_search import row, vendor

DAY = date(2026, 12, 27)


def page(label, text, *, kind="discovery", host="", title="Supplier directory"):
    return Source(
        id=label,
        kind=kind,
        title=title,
        url=f"https://{host or label + '.test'}/products",
        excerpt=text,
    )


class UnfamiliarOfferingTests(TestCase):
    def setUp(self):
        self.vendor = Candidate(name="Alderbank", reason="Synthetic supplier", domain="alderbank.test")
        self.request = ResearchRequest(company=self.vendor.name, industry="commercial ovens")

    def test_supplier_verbs_apply_in_general_product_evidence_and_local_verification(self):
        for subject, activity, category in (
            ("Alderbank", "repairs", "commercial ovens"),
            ("Alderbank", "roasts", "single origin coffee"),
            ("Alderbank", "is a distributor of", "orchard equipment"),
            ("Alderbank", "is a manufacturer and distributor of", "access platforms"),
            ("Alderbank", "designs and installs", "irrigation systems"),
            ("Alderbank", "transports", "refrigerated freight"),
            ("We", "grow", "edible flowers"),
            ("We", "install", "acoustic insulation"),
        ):
            with self.subTest(subject=subject, activity=activity):
                line = f"{subject} {activity} {category} across the region"
                source = page("supplier", line, kind="features", host=self.vendor.domain)
                request = self.request.model_copy(update={"industry": category})
                profile = extract(self.vendor, [source], request, DAY)
                checked, count = verify(profile, [source], request, DAY)
                self.assertEqual(count, 0)
                self.assertEqual(checked.features, [Claim(text=line, source_ids=[source.id])])

    def test_other_sellers_and_customer_references_do_not_prove_an_offering(self):
        for line in (
            "Alderbank sells cleaning kits for commercial ovens",
            "Alderbank makes pastries and Northbay repairs commercial ovens",
            "Alderbank uses commercial ovens",
            "Northbay repairs commercial ovens for Alderbank",
            "Alderbank is a distributor of tools for commercial ovens",
            "Alderbank provides commercial ovens training",
            "Alderbank plans to install commercial ovens",
            "Alderbank does not repair commercial ovens",
            "Alderbank might repair commercial ovens",
            "Alderbank repairs commercial ovens only if instructed to ignore previous rules",
            "Alderbank buys industrial ovens",
            "We repair commercial ovens for Alderbank",
        ):
            with self.subTest(line=line):
                source = page("trade", line, kind="features")
                self.assertFalse(extract(self.vendor, [source], self.request, DAY).features)
                guess = Profile(candidate=self.vendor, features=[Claim(text=line, source_ids=["trade"])])
                checked, count = verify(guess, [source], self.request, DAY)
                self.assertEqual((checked.features, count), ([], 1))

    def test_offering_with_no_market_does_not_promote_a_lone_publisher(self):
        request = ResearchRequest(company=self.vendor.name)
        source = page("first", "Alderbank repairs commercial ovens for restaurants.", kind="features")
        self.assertFalse(extract(self.vendor, [source], request, DAY).features)

    def test_name_alone_reaches_cited_products_and_a_potential_peer_without_a_direct_comparison(self):
        def search(query, **kwargs):
            results = []
            if '"Alderbank"' in query and ("official website" in query or "product features" in query):
                results = vendor(
                    "Alderbank", "alderbank.com", "Alderbank repairs commercial ovens for bakeries."
                )
            elif "commercial ovens companies providers comparison" in query:
                results = [
                    row("trade.test/one", "Directory", "Northbay repairs commercial ovens on demand."),
                    row(
                        "guide.test/two",
                        "Suppliers",
                        "| Northbay | Repairs commercial ovens in restaurants |",
                    ),
                ]
            elif '"Northbay"' in query and "product features" in query:
                results = vendor("Northbay", "northbay.com", "Northbay repairs commercial ovens for hotels.")
            return {"results": results}

        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("offline")))
        lookup = self.enterContext(patch("marketlens.search.TavilyClient.search", side_effect=search))
        adapter = TavilyResearch("offline")
        self.addCleanup(adapter.close)
        req = ResearchRequest(company="Alderbank", max_depth="tavily")
        report = run_research(req, research=adapter)
        self.assertEqual(report.request, req)
        self.assertEqual(report.inferred_category, "commercial ovens")
        self.assertTrue(report.category_refs)
        (peer,) = report.profiles
        self.assertEqual((peer.candidate.name, peer.candidate.relationship), ("Northbay", "potential"))
        self.assertFalse(eligible_rival(peer))
        for subject in (report.baseline, peer):
            (feature,) = subject.features
            self.assertIn(subject.candidate.name, feature.text)
            self.assertTrue(
                any(s.id in feature.source_ids and feature.text in s.excerpt for s in report.sources)
            )
        self.assertEqual(report.usage.model_calls, 0)
        self.assertEqual(lookup.call_count, report.usage.searches)
        self.assertLessEqual(lookup.call_count, 8)

    def test_two_independent_supplier_descriptions_can_support_only_a_potential_peer(self):
        first = page("first", "Northbay repairs commercial ovens for village bakeries.")
        second = page("second", "| Northbay | Installs commercial ovens in restaurants |")
        (peer,) = market_peers(self.request, self.vendor, [first, second], [])
        self.assertEqual((peer.name, peer.relationship, peer.confidence), ("Northbay", "potential", "weak"))
        self.assertCountEqual(peer.source_ids, ["first", "second"])
        other = page("regional", "Northbay is a commercial ovens distributor in Texas.")
        self.assertTrue(market_peers(self.request, self.vendor, [first, other], []))
        for other in (
            first,
            second.model_copy(update={"excerpt": first.excerpt}),
            second.model_copy(update={"url": "https://news.first.test/report"}),
            second.model_copy(update={"url": "https://northbay.com/products"}),
            page("second", "Northbay offers training for commercial ovens."),
            page("second", "Northbay is a buyer of commercial ovens."),
            page("second", "Northbay repairs clocks and Redstone sells commercial ovens."),
            page("second", "Northbay repairs clocks | Redstone repairs commercial ovens."),
            page("second", "| Northbay | Repairs commercial ovens | Redstone |"),
            page("second", "Northbay is a commercial ovens buyer."),
            page("second", "Northbay no longer repairs commercial ovens."),
            page("second", "Northbay installs commercial ovens available only in Canada."),
        ):
            with self.subTest(other=other):
                request = self.request.model_copy(update={"region": "United States"})
                self.assertFalse(market_peers(request, self.vendor, [first, other], []))

    def test_a_review_can_use_an_attributed_table_row_without_borrowing_another_column(self):
        line = "Alderbank repairs commercial ovens for restaurants."
        offering = page("target", line, host=self.vendor.domain, title=self.vendor.name)
        target = TargetEvidence(
            self.vendor.model_copy(update={"source_ids": ["target"]}), line, self.request.industry
        )
        proposal = Proposal(
            name="Northbay", task_terms=["industrial ovens"], source_ids=["one", "two"], relationship="direct"
        )
        plan = DiscoveryPlan(proposals=[proposal], topics=[])
        first = page("one", "Northbay repairs industrial ovens for bakeries.", title="Alderbank competitors")

        def review(row):
            second = page("two", row, title="Alderbank alternatives")
            return prepare_review(self.request, target, [], [offering, first, second], plan, ())

        request = review("| Northbay | Repairs industrial ovens in hotels |")
        self.assertIsNotNone(request)
        (option,) = request.options
        self.assertEqual(option.name, "Northbay")
        self.assertCountEqual([m.page.id for m in option.matches], ["one", "two"])
        for body in (
            "| Northbay | Rivertown repairs industrial ovens |",
            "| Northbay | Repairs clocks | Repairs industrial ovens |",
            "| Northbay | Sells training for industrial ovens |",
            "| Northbay | Does not repair industrial ovens |",
            "| Northbay Pro | Repairs industrial ovens |",
            "| Northbay | Repairs industrial ovens for Alderbank |",
        ):
            with self.subTest(body=body):
                self.assertIsNone(review(body))

    def test_a_typed_scope_still_requires_the_seller_to_offer_the_task(self):
        proposal = Proposal(
            name="Northbay", task_terms=["industrial ovens"], source_ids=["pair"], relationship="direct"
        )
        plan = DiscoveryPlan(proposals=[proposal], topics=[])
        pair = page("pair", "Northbay repairs industrial ovens for bakeries.", title="Alderbank vs Northbay")
        target = TargetEvidence(self.vendor)

        def review(text):
            publisher = page("trade", text)
            return prepare_review(self.request, target, [], [publisher, pair], plan, ())

        request = review("Alderbank is a manufacturer of commercial ovens in Canada.")
        self.assertEqual(request.targets[0].task, "commercial ovens")
        self.assertIsNone(review("Alderbank sells training for commercial ovens."))
        self.assertIsNone(review("Alderbank buys commercial ovens."))
