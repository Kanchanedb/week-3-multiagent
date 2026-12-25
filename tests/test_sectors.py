"""End-to-end graph tests using synthetic replies, never live prices or product claims."""

import json
from datetime import date
from unittest import TestCase
from unittest.mock import Mock, patch

from marketlens.analysis import ModelAnalyst, Selection, Selections
from marketlens.comparison import Decision
from marketlens.models import ResearchRequest
from marketlens.report import BriefView
from marketlens.search import TavilyResearch
from marketlens.workflow import run_research
from marketlens.workspace import Reader


class FixedDate(date):
    @classmethod
    def today(cls):
        return cls(2026, 10, 15)


def offline_analyst():
    """Return structured selections from the evidence supplied by the real graph."""

    def select(messages):
        pages = {s["kind"]: s for s in json.loads(messages[-1][1])["evidence"]}

        def pick(kind, line=0):
            page = pages[kind]
            text = page["title"] if kind == "news" else page["excerpt"].splitlines()[line]
            return Selection(source_id=page["id"], passage=text)

        return Selections(
            pricing=pick("pricing"),
            features=[pick("features")],
            positioning=pick("features", 1),
            news=[pick("news")],
        )

    def synthesize(messages):
        data = json.loads(messages[-1][1])
        rival = data["rivals"][-1]  # A different lead from the first-ranked rules fallback.
        return Decision(
            lead=rival["candidate"]["name"],
            rival_feature_id=rival["features"][0]["source_ids"][0],
            baseline_feature_id=data["unranked_target"]["features"][0]["source_ids"][0],
            news_id=rival["news"][0]["source_ids"][0],
        )

    with patch("langchain_openai.ChatOpenAI") as client:
        client.return_value.with_structured_output.side_effect = [
            Mock(invoke=Mock(side_effect=select)),
            Mock(invoke=Mock(side_effect=synthesize)),
        ]
        return ModelAnalyst("offline-only", "offline")


class SectorIntegrationTests(TestCase):
    mode = "tavily"

    def scenario(self, req, vendors, adjacent, task, price_pair, expected_units):
        """Mock at the SDK boundary so all ranking, filtering and verification run."""
        target = req.company
        rivals = set(vendors) - {target}

        def replies(query, topic, **kwargs):
            # All modes get identical evidence. The delegated specialists add
            # their chosen phrase to a scope supplied by the application.
            first = "alternatives to" in query or query.endswith("direct alternatives")
            second = "vs competitors" in query or query.endswith("workflow comparison")
            if first or second:
                site = "guide" if first else "review"
                return {
                    "results": [
                        {
                            "url": f"https://{site}.test/{i}",
                            "title": f"{target} vs {name}",
                            "content": (
                                f"{name} supports {task} for {req.audience} in {req.region} "
                                f"with {req.capability}."
                                if first
                                else f"In {req.region}, {req.audience} use {name} for {task} and {req.capability}."
                            ),
                        }
                        for i, name in enumerate([*vendors, adjacent])
                    ]
                }
            name = query.split('"')[1]
            domain = vendors[name]
            if topic == "news":
                # One roundup URL with four query-specific excerpts exercises source scoping.
                return {
                    "results": [
                        {
                            "url": "https://press.test/roundup",
                            "title": f"{name} launches new {req.capability}",
                            "published_date": "2026-10-10",
                            "content": f"{name} updates its {task} service.",
                        },
                        {
                            "url": "https://press.test/old",
                            "title": f"{name} launches an older product",
                            "published_date": "2026-01-01",
                            "content": "Earlier announcement.",
                        },
                    ]
                }
            if "official" in query:
                path = "/fees" if "%" in price_pair[0] else "/pricing"
                if name == "Airbnb":
                    path = "/help/article/1857"
                return {
                    "results": [
                        {
                            "url": f"https://{domain}{path}",
                            "title": f"{name} fees and plans",
                            "content": price_pair[0] if name == target else price_pair[1],
                        },
                        {
                            "url": f"https://{domain}/blog/deals",
                            "title": f"{name} discounts",
                            "content": "Sale USD 1 per user per month billed annually.",
                        },
                    ]
                }
            return {
                "results": [
                    {
                        "url": f"https://{domain}/product",
                        "title": f"{name} product",
                        "content": f"{name} supports {req.capability} for {task}.\n"
                        f"{name} is a platform designed for {req.audience} in {req.region}.",
                    },
                ]
            }

        analyst = offline_analyst() if self.mode == "openai" else None
        model = None
        if self.mode == "deepagents":
            from marketlens.replay import ScriptedModel

            model = ScriptedModel()

        with (
            patch("marketlens.search.date", FixedDate),
            patch("marketlens.search.TavilyClient.search", side_effect=replies) as search,
        ):
            report = run_research(
                req,
                mode=self.mode,
                deep_model=model,
                analyst=analyst,
                research=TavilyResearch("offline-only"),
                as_of=FixedDate.today(),
            )
        self.assertEqual(report.routing.requested, self.mode)
        self.assertEqual(report.mode, "tavily" if self.mode == "auto" else self.mode)
        if self.mode == "auto":
            self.assertEqual(report.usage.model_calls, 0)
            self.assertFalse(report.usage.partial)
        if analyst:
            self.assertEqual(analyst.select.invoke.call_count, 4)
            analyst.synthesize.invoke.assert_called_once()
            self.assertIn(report.profiles[-1].candidate.name, report.summary)
            self.assertIn("OpenAI selected", report.methodology)
        if self.mode == "deepagents":
            self.assertEqual(
                report.usage.delegations,
                {
                    "competitor-discovery": 1,
                    "company-research": 4,
                    "comparative-analysis": 1,
                },
            )
            self.assertIn("comparison specialist selected verified decision references", report.methodology)
            self.assertEqual(report.usage.notes, 4)
            self.assertEqual(report.usage.searches, 14)
            self.assertEqual(report.usage.search_limit, 14)
            self.assertGreater(report.usage.model_calls, 0)
            self.assertGreater(report.usage.tool_calls, 14)
            for phrase in ("direct alternatives", "workflow comparison"):
                self.assertEqual(sum(c.kwargs["query"].endswith(phrase) for c in search.call_args_list), 1)
        self.assertEqual(search.call_count, 14)
        self.assertTrue(all(c.kwargs["search_depth"] == "basic" for c in search.call_args_list))
        self.assertEqual(sum(c.kwargs["topic"] == "news" for c in search.call_args_list), 4)
        self.assertEqual(report.baseline.candidate.name, target)
        self.assertEqual(report.baseline.candidate.confidence, "unrated")
        self.assertCountEqual([p.candidate.name for p in report.profiles], rivals)
        self.assertEqual(report.annual_costs, [])
        reader = Reader(BriefView(report))
        page = reader.render("Industry fixture")
        self.assertFalse(reader.edition.curated)
        self.assertNotIn("ml-price", page)
        self.assertIn(f"{target} vs. competitors", page)
        self.assertEqual(reader.names[0], target)
        self.assertCountEqual(reader.names[1:], rivals)
        for company, advice in zip(reader.names[1:], reader.edition.advice, strict=True):
            self.assertIn(company, advice.body.text)
            self.assertIn(target, advice.body.text)
            self.assertIn(f'aria-label="{company} recommendation"', page)

        sources = {s.id: s for s in report.sources}
        self.assertEqual(len(sources), len(report.sources))
        for ids in (report.summary_ids, report.action_ids, report.counterpoint_ids, report.change_ids):
            self.assertTrue(ids)
            self.assertLessEqual(set(ids), sources.keys())
        self.assertIn("news", {sources[i].kind for i in report.action_ids})

        for profile in [report.baseline, *report.profiles]:
            name = profile.candidate.name
            self.assertEqual(profile.terms.unit, expected_units[int(name != target)])
            self.assertIn(req.capability, " ".join(c.text for c in profile.features))
            self.assertEqual(len(profile.news), 1)
            self.assertEqual(sources[profile.news[0].source_ids[0]].published, date(2026, 10, 10))
            self.assertIsNotNone(profile.positioning)
            self.assertIsNotNone(profile.pricing)
            for claim in [profile.pricing, *profile.features, profile.positioning, *profile.news]:
                for ref in claim.source_ids:
                    self.assertIn(name, sources[ref].title)
                    self.assertNotIn("/blog/", sources[ref].url)
            if name == target:
                continue
            self.assertEqual(profile.candidate.confidence, "strong")
            self.assertEqual(len(profile.candidate.source_ids), 2)
            for ref in profile.candidate.source_ids:
                self.assertEqual(sources[ref].kind, "discovery")
                self.assertIn(name, sources[ref].title)
            for claim in (profile.advantage, profile.limitation):
                self.assertIsNotNone(claim)
                self.assertEqual(
                    {sources[i].title for i in claim.source_ids}, {f"{target} product", f"{name} product"}
                )
            self.assertNotRegex(profile.comparability, r"\$|savings|cheaper")
        return report

    def test_asana_per_seat_mixed_cadence(self):
        report = self.scenario(
            ResearchRequest(capability="Kanban boards", seats=10),
            {"Asana": "asana.com", "ClickUp": "clickup.com", "Trello": "trello.com", "Wrike": "wrike.com"},
            "Slack",
            "project management",
            (
                "Core USD 12 per user per month billed annually.",
                "Basic USD 14 per seat per month billed monthly.",
            ),
            ("per seat", "per seat"),
        )
        self.assertTrue(all("cadence" in p.comparability for p in report.profiles))

    def test_shopify_store_pricing_mixed_currency(self):
        report = self.scenario(
            ResearchRequest(
                company="Shopify",
                industry="ecommerce platforms",
                audience="small merchants",
                region="Canada",
                capability="inventory tracking",
            ),
            {
                "Shopify": "shopify.com",
                "BigCommerce": "bigcommerce.com",
                "Wix": "wix.com",
                "WooCommerce": "woocommerce.com",
            },
            "Stripe",
            "online stores",
            (
                "Core CAD 49 per store per month billed monthly.",
                "Pro USD 40 per store per month billed monthly.",
            ),
            ("per store", "per store"),
        )
        self.assertTrue(all("currency" in p.comparability for p in report.profiles))

    def test_airbnb_fees_versus_nightly_prices(self):
        report = self.scenario(
            ResearchRequest(
                company="Airbnb",
                industry="vacation rental marketplace",
                audience="families",
                region="United Kingdom",
                capability="cancellation filters",
            ),
            {"Airbnb": "airbnb.com", "Vrbo": "vrbo.com", "Booking.com": "booking.com", "Agoda": "agoda.com"},
            "Google Flights",
            "vacation rentals",
            ("Guest service fee 12% of the booking subtotal.", "Family offer GBP 125 per night."),
            ("percentage fee", "per night"),
        )
        self.assertTrue(all("same stay" in p.comparability for p in report.profiles))


class DeepSectorIntegrationTests(SectorIntegrationTests):
    """Run all three industry scenarios through the real Deep Agents delegates."""

    mode = "deepagents"


class OpenAISectorIntegrationTests(SectorIntegrationTests):
    """Use the OpenAI analysis adapter with offline structured output fixtures."""

    mode = "openai"


class AutoSectorIntegrationTests(SectorIntegrationTests):
    """Three landscape searches reuse the initial pass with no paid model stages."""

    mode = "auto"
