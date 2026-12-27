"""Synthetic vendor card regressions derived from the live Asana evaluation."""

from datetime import date
from unittest import TestCase

from marketlens.analysis import extract, verify
from marketlens.models import Candidate, Claim, Profile, ResearchRequest, Source
from marketlens.pricing import comparison_status, terms_for

DAY = date(2026, 12, 26)
SCOPE = ResearchRequest(company="Atlas", seats=10, region="United States")
VENDOR = Candidate(name="Atlas", domain="atlas.test", reason="Synthetic case")


def page(text: str) -> Source:
    return Source(
        id="rate", kind="pricing", title="Atlas plans", url="https://atlas.test/pricing", excerpt=text
    )


class PricingRegressionTests(TestCase):
    def test_feature_value_is_never_a_subscription_rate(self):
        for label in (
            "2K Automations / mo$35 value",
            "5M Automations / mo $1,500 value",
            "Includes reports worth $49 per month",
            "Monthly reporting ($49 value)",
            "1K Automations / mo$35",
        ):
            with self.subTest(label=label):
                sources = [page(label)]
                self.assertIsNone(extract(VENDOR, sources, SCOPE, DAY).pricing)
                guess = Profile(candidate=VENDOR, pricing=Claim(text=label, source_ids=["rate"]))
                checked, rejected = verify(guess, sources, SCOPE, DAY)
                self.assertIsNone(checked.pricing)
                self.assertEqual(rejected, 1)

    def test_labeled_regular_rate_stays_attached_to_its_offer(self):
        source = page(
            "### Basic\n\n$7\n\nRegular price $11\n\nuser / mo · billed yearly\n\n"
            "2K Automations / mo$35 value\n\n### Advanced\n\n$19\n\nRegular price $29\n\n"
            "user / mo · billed yearly"
        )
        raw = extract(VENDOR, [source], SCOPE, DAY)
        profile, rejected = verify(raw, [source], SCOPE, DAY)
        self.assertEqual(rejected, 0)
        self.assertEqual(
            profile.pricing,
            Claim(text="Basic $7 Regular price $11 user / mo · billed yearly", source_ids=["rate"]),
        )
        terms = profile.terms = terms_for(profile, SCOPE)
        self.assertEqual((terms.plan, terms.unit, terms.cadence), ("Basic", "per seat", "annual"))
        self.assertEqual((terms.currency, terms.region, terms.quantity), ("", "", ""))
        self.assertTrue(terms.promotion)
        self.assertIn("renewal", comparison_status(profile, profile, SCOPE))
        for text in ("Basic $7 user / mo · billed yearly", "Regular price $11 user / mo · billed yearly"):
            with self.subTest(abridged=text):
                raw.pricing = Claim(text=text, source_ids=["rate"])
                self.assertIsNone(verify(raw, [source], SCOPE, DAY)[0].pricing)

    def test_billing_period_before_a_rate_does_not_make_it_a_quota(self):
        offer = "Plus per user per month $16 billed annually"
        self.assertEqual(
            extract(VENDOR, [page(offer)], SCOPE, DAY).pricing, Claim(text=offer, source_ids=["rate"])
        )

    def test_no_offer_inferred_from_detached_or_unlabeled_amounts(self):
        for fragment in (
            "### Team\n$8\n$12\nuser / mo · billed yearly",
            "### Team\n$8\nRegular price $12\n### Plus\nuser / mo · billed yearly",
            "### Team\n$8\nRegular price $12",
            "Regular price $12 user / mo · billed yearly",
        ):
            with self.subTest(fragment=fragment):
                self.assertIsNone(extract(VENDOR, [page(fragment)], SCOPE, DAY).pricing)

    def test_attach_adjacent_tier_without_guessing_billing_or_borrowing_other_terms(self):
        source = page("### Start\n\n$ 8 seat / month\n\nTotal of\n\n$80\n\n...\n\nPro\n$16 $12 seat / month")
        raw = extract(VENDOR, [source], SCOPE, DAY)
        checked, rejected = verify(raw, [source], SCOPE, DAY)
        self.assertEqual(rejected, 0)
        self.assertEqual(checked.pricing, Claim(text="Start $ 8 seat / month", source_ids=["rate"]))
        terms = terms_for(checked, SCOPE)
        self.assertEqual(
            (terms.plan, terms.unit, terms.cadence, terms.quantity), ("Start", "per seat", "", "")
        )
        for amount in ("$ 8 seat / month", "$16 $12 seat / month", "Pro $16 $12 seat / month"):
            with self.subTest(amount=amount):
                self.assertIsNone(extract(VENDOR, [page(amount)], SCOPE, DAY).pricing)
                raw.pricing = Claim(text=amount, source_ids=["rate"])
                self.assertIsNone(verify(raw, [source], SCOPE, DAY)[0].pricing)

    def test_choose_a_matching_seat_band_over_unscoped_free_tier(self):
        source = page(
            "### Free\n\nBasic software tools\n\n$0\n\nuser/month\n\n...\n\n"
            "### Studio\n\nManagement tools for projects\n\n$13\n\nuser/month\n\n"
            "All of Free, plus:\n\n- 2 to 12 users\n\n...\n\n"
            "### Large\n\n$29\n\nuser/month\n\n- 20 to 100 users"
        )
        for size, plan, quantity in ((10, "Studio", "2 to 12 users"), (25, "Large", "20 to 100 users")):
            with self.subTest(size=size):
                req = SCOPE.model_copy(update={"seats": size})
                raw = extract(VENDOR, [source], req, DAY)
                profile, rejected = verify(raw, [source], req, DAY)
                self.assertEqual(rejected, 0)
                terms = terms_for(profile, req)
                self.assertEqual((terms.plan, terms.quantity, terms.cadence), (plan, quantity, ""))
                self.assertIn(quantity, profile.pricing.text)

    def test_plan_eligibility_without_price_has_no_rate(self):
        text = "### Pro\nBilled yearly 1-15 Members, unlimited Contributors\nIncludes reporting."
        self.assertIsNone(extract(VENDOR, [page(text)], SCOPE, DAY).pricing)
