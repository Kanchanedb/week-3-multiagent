"""Regression checks for misleading excerpts, offer scope and decision evidence."""

import json
from datetime import date
from unittest import TestCase
from unittest.mock import patch

from marketlens.analysis import ModelAnalyst, Selections, extract, verify
from marketlens.comparison import all_claims, comparisons, product_claims
from marketlens.models import Candidate, Claim, Profile, ResearchRequest, Source
from marketlens.pricing import (
    amount_supported,
    check_annual_costs,
    comparison_status,
    primary_price,
    terms_for,
)
from marketlens.workflow import load_sample

DAY = date(2026, 6, 15)
REQ = ResearchRequest(seats=10)
TARGET = Candidate(name="Asana", domain="asana.com", reason="Target")


def claim(text, ref="s"):
    return Claim(text=text, source_ids=[ref])


def page(kind, text, title="Example", host="asana.com"):
    return Source(id="s", kind=kind, title=title, url=f"https://{host}/{kind}", excerpt=text, published=DAY)


class EvidenceReviewTests(TestCase):
    def test_currency_prefix_is_not_a_market_availability_claim(self):
        for region in ("US", "United States", "CA", "AU"):
            prefix = "US" if region == "United States" else region
            profile = Profile(candidate=TARGET, pricing=claim(f"Basic {prefix}$12 per month billed annually"))
            terms = terms_for(profile, ResearchRequest(region=region))
            self.assertTrue(terms.currency)
            self.assertEqual(terms.region, "")

    def test_omitted_qualifiers_and_negations_are_not_evidence(self):
        price = page("pricing", "Basic CAD 19 per user per month for first 2 months only.")
        item = claim("CAD 19 per user per month")
        result, dropped = verify(Profile(candidate=TARGET, pricing=item), [price], REQ, DAY)
        self.assertIsNone(result.pricing)
        self.assertEqual(dropped, 1)
        fact = page("features", "Basic does not support task automation.")
        result, _ = verify(
            Profile(candidate=TARGET, features=[claim("support task automation")]), [fact], REQ, DAY
        )
        self.assertFalse(result.features)
        self.assertTrue(extract(TARGET, [fact], REQ, DAY).features)
        self.assertFalse(product_claims(extract(TARGET, [fact], REQ, DAY)))

    def test_third_party_feature_must_reference_the_subject_in_that_passage(self):
        text = "Asana and Trello are competing tools. Trello automates reporting tasks for teams."
        source = page("features", text, host="guide.test")
        result, _ = verify(
            Profile(candidate=TARGET, features=[claim(text.split(". ")[1])]), [source], REQ, DAY
        )
        self.assertFalse(result.features)
        self.assertFalse(extract(TARGET, [source], REQ, DAY).features)

    def test_event_requires_relevant_headline_instead_of_incidental_body_claim(self):
        text = "Asana announces project tracking"
        for title in ("Trello launches boards", "Asana releases forms"):
            with self.subTest(title=title):
                source = page("news", text, title=title, host="press.test")
                result, _ = verify(Profile(candidate=TARGET, news=[claim(text)]), [source], REQ, DAY)
                self.assertFalse(result.news)

    def test_discount_or_noncanonical_page_cannot_set_price(self):
        for text in ("Save 20% annually", "Get a $20 monthly credit", "20% off bookings this month"):
            self.assertFalse(amount_supported(text))
        self.assertTrue(amount_supported("Guest service fee 10% of the booking subtotal"))
        src = page("pricing", "Annual USD 55 monthly")
        for path in ("/%62log/pricing", "/coupons/plans", "/product/%2e%2e/pricing"):
            self.assertFalse(
                primary_price(TARGET, src.model_copy(update={"url": "https://asana.com" + path}))
            )

    def test_store_fee_and_included_seats_have_distinct_units(self):
        profile = Profile(candidate=TARGET, pricing=claim("Pro CAD 39 per store per month for 10 users"))
        terms = terms_for(profile, REQ)
        self.assertEqual((terms.plan, terms.currency, terms.unit), ("Pro", "CAD", "per store"))
        profile.pricing = claim("Pro USD 45 per store per month plus a 2% processing fee")
        profile.terms = terms_for(profile, REQ)
        self.assertEqual(profile.terms.unit, "per store + percentage fee")
        self.assertIn("fee payer", comparison_status(profile, profile, REQ))
        profile.pricing = claim("Basic USD 25 per month for 10 users")
        self.assertEqual(terms_for(profile, REQ).unit, "")

    def test_explicit_plan_limits_qualify_comparison(self):
        profile = Profile(candidate=TARGET, pricing=claim("Team USD 15 per seat per month for 2 to 5 users"))
        profile.terms = terms_for(profile, REQ)
        other = Profile(candidate=TARGET, pricing=claim("Core USD 15 per user per month, minimum 15 seats"))
        other.terms = terms_for(other, REQ)
        message = comparison_status(profile, other, REQ)
        self.assertIn("maximum below 10", message)
        self.assertIn("minimum above 10", message)

    def test_annual_math_needs_matching_plan_cadence_and_seat_basis(self):
        for excerpt in (
            "Pro costs $10.99 per user per month on annual billing.",
            "Starter costs $10.99 per user per month on monthly billing.",
            "Starter costs $10.99 per store per month on annual billing.",
        ):
            report = load_sample()
            price = next(s for s in report.sources if s.id == "asana-price")
            price.excerpt = excerpt
            with self.assertRaises(ValueError):
                check_annual_costs(report)

    def test_unsupported_products_are_not_promoted_as_preferred_switches(self):
        base = Profile(candidate=TARGET, features=[claim("Create no-code workflows", "base")])
        other = Candidate(name="Example", confidence="weak", reason="Limited support", source_ids=["d"])
        rival = Profile(candidate=other, features=[claim("Shared task boards")])
        output = comparisons(REQ, base, [rival])
        self.assertIn("too little", output["summary"])
        self.assertIn("weakly supported", rival.advantage.text)
        self.assertIn("d", rival.advantage.source_ids)
        rival.candidate.confidence = "strong"
        rival.features = []
        rival.positioning = claim("A platform designed for small businesses")
        self.assertIn(rival.positioning, all_claims(rival))
        self.assertIn("too little", comparisons(REQ, base, [rival])["summary"])
        rival.features = [claim("Manage tasks on Kanban boards")]
        self.assertIn("Start with Example", comparisons(REQ, base, [rival])["summary"])

    def test_unusable_prices_skip_selection_and_news_bodies_are_omitted(self):
        with patch("langchain_openai.ChatOpenAI"):
            model = ModelAnalyst("offline", "fixture")
        model.select.invoke.return_value = Selections(pricing=None, features=[], positioning=None, news=[])
        model.analyze(TARGET, [page("pricing", "Save 20% annually")], REQ)
        model.select.invoke.assert_not_called()
        model.analyze(TARGET, [page("news", "Unrelated commentary. " * 100, "Asana launches boards")], REQ)
        data = json.loads(model.select.invoke.call_args.args[0][-1][1])
        self.assertEqual(data["evidence"][0]["title"], "Asana launches boards")
        self.assertEqual(data["evidence"][0]["excerpt"], "")
