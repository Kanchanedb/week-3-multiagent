"""Offline routing checks with synthetic passages and the production verifier."""

from datetime import date, timedelta
from unittest import TestCase
from unittest.mock import patch

from marketlens.analysis import extract, verify
from marketlens.models import Candidate, Objective, ResearchRequest, Source
from marketlens.routing import assess, follow_up_target, price_conflict, price_conflict_ids

DAY = date(2026, 9, 3)
NAMES = ("Asana", "ClickUp", "Wrike", "Trello")
PRICE = "Core USD 12 per user per month billed annually in the United States."


def offer(name, text=PRICE, path="pricing", ref="price"):
    return Source(
        id=f"{name}_{ref}",
        kind="pricing",
        title=f"{name} plans",
        url=f"https://{name.lower()}.test/{path}",
        excerpt=text,
    )


def pages(name):
    return [
        offer(name),
        Source(
            id=f"{name}_product",
            kind="features",
            title=f"{name} product",
            url=f"https://{name.lower()}.test/product",
            excerpt=f"{name} supports Kanban boards and task scheduling.\n"
            f"{name} is a platform designed for small teams in the United States.",
        ),
        Source(
            id=f"{name}_update",
            kind="news",
            title=f"{name} launches a scheduling update",
            url=f"https://{name.lower()}.test/releases",
            published=DAY,
        ),
    ]


class RoutingTests(TestCase):
    def setUp(self):
        self.evidence = {name: pages(name) for name in NAMES}

    def route(self, weak=False, unknown=False, **kwargs):
        req = ResearchRequest(**kwargs)
        profiles = []
        for name, sources in self.evidence.items():
            candidate = Candidate(
                name=name,
                domain="" if unknown else f"{name.lower()}.test",
                confidence="unrated" if name == req.company else "weak" if weak else "strong",
                reason="Fixture",
            )
            profile, dropped = verify(extract(candidate, sources, req, DAY), sources, req, DAY)
            self.assertEqual(dropped, 0)
            profiles.append(profile)
        return assess(req, profiles[0], profiles[1:], self.evidence, DAY)

    def test_manual_and_auto_follow_ups_share_priorities(self):
        self.evidence["Asana"] = [self.evidence["Asana"][1]]
        candidate = Candidate(name="Asana", domain="asana.test", reason="Fixture")
        sources = self.evidence["Asana"]
        cases: list[tuple[Objective, str]] = [("monitoring", "news"), ("comparison", "pricing")]
        for objective, expected in cases:
            with self.subTest(objective=objective):
                req = ResearchRequest(objective=objective, follow_up=True)
                profile, _ = verify(extract(candidate, sources, req, DAY), sources, req, DAY)
                self.assertEqual(follow_up_target(req, profile, sources, DAY), expected)
                self.assertEqual(self.route(objective=objective).targets, {"Asana": expected})

    def test_unsearchable_domain_does_not_displace_a_valid_feature_request(self):
        self.evidence["Asana"] = []
        result = self.route(unknown=True)
        self.assertEqual(result.targets, {"Asana": "features"})
        self.assertIn("product feature", result.gaps[0])

    def test_manual_price_conflict_is_searchable_even_when_all_fields_present(self):
        req = ResearchRequest(follow_up=True)
        candidate = Candidate(name="Asana", domain="asana.test", reason="Fixture")
        sources = self.evidence["Asana"]
        profile, _ = verify(extract(candidate, sources, req, DAY), sources, req, DAY)
        self.assertIsNone(follow_up_target(req, profile, sources, DAY))
        sources.append(offer("Asana", PRICE.replace("12", "18"), "plans", "alternate"))
        self.assertEqual(follow_up_target(req, profile, sources, DAY), "pricing")

    def test_sufficient_landscape_no_geography_or_novelty_guess(self):
        result = self.route(region="Austin, Texas", audience="founders, PMs", industry="emerging AI tools")
        self.assertEqual((result.score, result.signals, result.gaps, result.targets), (0, [], [], {}))
        self.assertEqual(result.preferred, "tavily")
        self.assertFalse(result.can_interpret)
        self.assertEqual(self.route(objective="strategy").suggested, "tavily")

    def test_market_entry_requires_evidence_for_the_requested_region(self):
        self.assertFalse(self.route(objective="market_entry", region="U.S.").targets)
        result = self.route(objective="market_entry", region="Canada")
        self.assertEqual(result.targets, dict.fromkeys(NAMES, "pricing"))
        self.assertTrue(all("eligibility in Canada" in gap for gap in result.gaps))
        self.assertEqual(result.score, 6)

    def test_score_bands_do_not_authorize_spending(self):
        cases: list[tuple[dict[str, str | bool], int, str, str]] = [
            ({"emerging_market": True, "multiple_markets": True}, 4, "openai", "tavily"),
            ({"emerging_market": True, "detailed_recommendations": True}, 4, "openai", "openai"),
            (
                {"objective": "strategy", "multiple_markets": True, "complex_pricing": True},
                7,
                "openai",
                "openai",
            ),
            (
                {
                    "objective": "strategy",
                    "emerging_market": True,
                    "multiple_markets": True,
                    "complex_pricing": True,
                },
                9,
                "deepagents",
                "openai",
            ),
        ]
        for options, score, suggested, preferred in cases:
            with self.subTest(**options):
                result = self.route(**options)
                self.assertEqual(
                    (result.score, result.suggested, result.preferred), (score, suggested, preferred)
                )
                self.assertFalse(result.targets)

    def test_material_news_gap_depends_on_objective(self):
        self.evidence["ClickUp"][-1].published = DAY - timedelta(days=30)
        comparison = self.route(objective="comparison")
        self.assertFalse(comparison.targets)
        self.assertFalse(comparison.gaps)
        monitoring = self.route(objective="monitoring")
        self.assertEqual(monitoring.targets, {"ClickUp": "news"})
        self.assertIn("30 days", monitoring.gaps[0])
        self.assertEqual(monitoring.score, 3)
        self.evidence["ClickUp"].pop(0)
        self.assertEqual(self.route(objective="monitoring").targets, {"ClickUp": "news"})

    def test_missing_evidence_scored_once_with_at_most_one_search_per_subject(self):
        self.evidence["Asana"] = []
        self.evidence["Wrike"] = [offer("Wrike")]
        result = self.route(
            objective="market_entry",
            emerging_market=True,
            complex_pricing=True,
            multiple_markets=True,
            detailed_recommendations=True,
        )
        self.assertEqual((result.score, len(result.signals)), (14, 6))
        self.assertEqual(result.targets, {"Asana": "pricing", "Wrike": "features"})
        self.assertEqual(result.preferred, "deepagents")
        self.assertFalse(result.can_interpret)

    def test_scoped_official_conflict_is_material_even_if_a_price_was_selected(self):
        self.evidence["Trello"].append(offer("Trello", PRICE.replace("12", "14"), "plans", "other"))
        result = self.route(objective="market_entry", multiple_markets=True)
        self.assertEqual(result.score, 8)
        self.assertEqual(result.conflicts, {"Trello"})
        self.assertEqual(result.conflict_ids, {"Trello": {"Trello_price", "Trello_other"}})
        self.assertEqual(result.targets, {"Trello": "pricing"})
        self.assertEqual(result.preferred, "deepagents")
        self.assertTrue(result.can_interpret)
        self.assertIn("withheld", result.gaps[0])

    def test_mixed_billing_evidence_can_support_existing_offer_interpretation(self):
        self.evidence["Asana"][0] = offer("Asana", PRICE.replace("annually", "monthly"))
        for declared in (False, True):
            result = self.route(objective="comparison", complex_pricing=declared, multiple_markets=True)
            self.assertEqual((result.score, result.preferred), (4, "openai"))
            self.assertFalse(result.conflicts)
            self.assertTrue(result.can_interpret)

    def test_absent_primary_price_or_untrusted_domain_cannot_be_repaired_by_a_model(self):
        self.evidence["Asana"][0] = offer("Asana", path="blog/pricing")
        result = self.route(objective="comparison", complex_pricing=True)
        self.assertEqual((result.score, result.preferred), (5, "tavily"))
        self.assertFalse(result.can_interpret)
        self.assertEqual(result.targets, {"Asana": "pricing"})
        self.assertFalse(self.route(unknown=True, objective="comparison").targets)

    def test_weak_only_or_empty_shortlist_never_promotes(self):
        for count in (3, 0):
            if count == 0:
                self.evidence = {"Asana": self.evidence["Asana"]}
            result = self.route(weak=True, objective="strategy", detailed_recommendations=True)
            self.assertEqual((result.suggested, result.preferred), ("deepagents", "tavily"))
            self.assertFalse(result.can_interpret)
            self.assertFalse(result.targets)

    def test_capability_matching_respects_word_boundaries_and_negative_evidence(self):
        self.assertFalse(self.route(capability="KANBAN boards").targets)
        self.assertEqual(self.route(capability="board").targets, dict.fromkeys(NAMES, "features"))
        for name, sources in self.evidence.items():
            sources[1].excerpt = f"{name} does not offer Kanban boards or scheduling for small teams."
        result = self.route(objective="strategy", detailed_recommendations=True)
        self.assertFalse(result.can_interpret)
        self.assertEqual(result.preferred, "tavily")


class PriceConflictTests(TestCase):
    def conflict(self, *pages):
        candidate = Candidate(name="Asana", domain="asana.test", reason="Fixture")
        return price_conflict(candidate, list(pages), ResearchRequest(), DAY)

    def test_matching_offer_or_fee_on_distinct_primary_sources(self):
        for line in (
            PRICE,
            "Core $12.99 per person per month billed monthly.",
            "Pro 12 USD per month for 25 users.",
            "Guest service fee 12% of the booking subtotal.",
        ):
            with self.subTest(line=line):
                first = offer("Asana", line)
                second = offer("Asana", line.replace("12", "14"), "plans", "alternate")
                self.assertTrue(self.conflict(first, second))
                self.assertTrue(self.conflict(second, first))

    def test_punctuation_does_not_hide_a_distinct_rate(self):
        second = PRICE.replace("12", "15").replace("month billed", "month, billed")
        self.assertTrue(self.conflict(offer("Asana"), offer("Asana", second, "plans", "other")))

    def test_disputed_ids_isolate_verified_quotes_across_all_affected_tiers(self):
        candidate = Candidate(name="Asana", domain="asana.test", reason="Fixture")
        pro = PRICE.replace("Core", "Pro")
        sources = [
            offer("Asana"),
            offer("Asana", PRICE.replace("12", "15"), "plans", "core"),
            offer("Asana", pro, "price", "pro1"),
            offer("Asana", pro.replace("12", "24"), "pricing-plans", "pro2"),
            offer("Asana", PRICE.replace("Core", "Other"), "fees", "unaffected"),
            offer("Asana", PRICE.replace("12", "18"), "blog/pricing", "secondary"),
            offer("Wrike"),
        ]
        ids = price_conflict_ids(candidate, sources, ResearchRequest(), DAY)
        self.assertEqual(ids, {"Asana_price", "Asana_core", "Asana_pro1", "Asana_pro2"})

    def test_unrelated_or_ineligible_prices_do_not_create_a_conflict(self):
        first = offer("Asana")
        other = PRICE.replace("12", "14")
        for alternate in (
            offer("Asana", other, "blog/pricing", "other"),
            offer("Wrike", other),
            offer("Asana", other, "ca/pricing", "other"),
            offer("Asana", other, "pricing?country=CA", "other"),
            offer("Asana", other, "plans"),  # same source ID
        ):
            with self.subTest(url=alternate.url):
                self.assertFalse(self.conflict(first, alternate))
        for line in (
            PRICE.replace("12", "12.00"),
            other.replace("Core", "Plus"),
            other.replace("USD", "CAD"),
            other.replace("per user", "per store"),
            other.replace("annually", "monthly"),
            other.replace("per month", "per year"),
            other.replace("United States", "United Kingdom"),
            other.replace("per user", "per user for 10 seats"),
            other.replace("Core", "Core introductory"),
            other.replace("Core", "Save on Core"),
        ):
            with self.subTest(line=line):
                self.assertFalse(self.conflict(first, offer("Asana", line, "plans", "other")))

    def test_distinct_plan_cards_do_not_trigger_reverification_of_each_page(self):
        rows = "\n".join(f"Offer {i} USD {i} per seat per month billed annually." for i in range(1, 40))
        with patch("marketlens.routing.verify", wraps=verify) as check:
            self.assertFalse(self.conflict(offer("Asana", rows), offer("Asana", rows, "plans", "other")))
            check.assert_not_called()

    def test_ambiguous_or_unverified_lines_do_not_force_a_conflict(self):
        for line in (
            "USD 12 per month.",
            "Discount for Core USD 12 per month.",
            "Pro USD 12 per month or USD 99 per year.",
            "Core USD 12.",
        ):
            with self.subTest(line=line):
                self.assertFalse(
                    self.conflict(
                        offer("Asana", line),
                        offer("Asana", line.replace("12", "14"), "plans", "other"),
                    )
                )
