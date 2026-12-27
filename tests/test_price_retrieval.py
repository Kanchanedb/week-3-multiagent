"""Only complete, attributable rate cards should resolve pricing follow-ups."""

from datetime import date
from unittest import TestCase

from marketlens.analysis import extract, verify
from marketlens.models import Candidate, Claim, Profile, ResearchRequest, Source
from marketlens.pricing import terms_for
from marketlens.routing import follow_up_need, price_conflict_ids

TODAY = date(2026, 12, 26)
REQUEST = ResearchRequest(company="Atlas", objective="comparison", seats=10)
VENDOR = Candidate(name="Atlas", domain="atlas.test", reason="Synthetic vendor")
FEATURE = Source(
    id="feature",
    kind="features",
    title="Atlas features",
    url="https://atlas.test/features",
    excerpt="Atlas supports task boards and dashboards.",
)
BILLING = "per member per month billed annually\n1-10 Members"


def card(amount: str) -> Source:
    return Source(
        id="rate",
        kind="pricing",
        title="Atlas pricing",
        url="https://atlas.test/pricing",
        excerpt=f"### Pro\n{amount}\n{BILLING}",
    )


class PriceRetrievalTests(TestCase):
    def test_complete_split_card_needs_no_second_search(self):
        for amount, code in (("USD 9", "USD"), ("CA$12", "CAD"), ("EUR 9.50", "EUR")):
            with self.subTest(amount=amount):
                sources = [FEATURE, card(amount)]
                raw = extract(VENDOR, sources, REQUEST, TODAY)
                profile, rejected = verify(raw, sources, REQUEST, TODAY)
                self.assertEqual(rejected, 0)
                self.assertEqual(
                    profile.pricing,
                    Claim(
                        text=f"Pro {amount} per member per month billed annually 1-10 Members",
                        source_ids=["rate"],
                    ),
                )
                terms = terms_for(profile, REQUEST)
                self.assertEqual((terms.plan, terms.currency, terms.unit), ("Pro", code, "per seat"))
                self.assertEqual((terms.quantity, terms.cadence), ("1-10 members", "annual"))
                self.assertIsNone(follow_up_need(REQUEST, profile, sources, TODAY))

    def test_unverified_or_ambiguous_cards_still_require_search(self):
        for source in (
            card("USD 9").model_copy(update={"url": "https://other.test/pricing"}),
            card("USD 9").model_copy(update={"kind": "features"}),
            card("USD 9\nUSD 12"),
            card("USD 100.50\nUSD 12"),
            card("USD 9\n### Enterprise"),
            card("Trial only\nUSD 9"),
            card("Billed annually"),
        ):
            with self.subTest(source=source):
                sources = [source, FEATURE]
                profile = extract(VENDOR, sources, REQUEST, TODAY)
                self.assertIsNone(profile.pricing)
                guess = Claim(text="Pro USD 9 per member per month billed annually", source_ids=["rate"])
                checked, rejected = verify(Profile(candidate=VENDOR, pricing=guess), sources, REQUEST, TODAY)
                self.assertIsNone(checked.pricing)
                self.assertEqual(rejected, 1)
                self.assertEqual(follow_up_need(REQUEST, profile, sources, TODAY).field, "price")

    def test_split_and_inline_rates_for_same_offer_can_conflict(self):
        other = card("USD 12").model_copy(
            update={
                "id": "other",
                "url": "https://atlas.test/plans",
                "excerpt": "Pro USD 12 per member per month billed annually 1-10 Members",
            }
        )
        sources = [card("USD 9"), other, FEATURE]
        self.assertEqual(price_conflict_ids(VENDOR, sources, REQUEST, TODAY), {"rate", "other"})
        profile = extract(VENDOR, sources, REQUEST, TODAY)
        self.assertEqual(follow_up_need(REQUEST, profile, sources, TODAY).field, "conflict")
