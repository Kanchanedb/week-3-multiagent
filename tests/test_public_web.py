"""The public-web regression suite never uses a network or reads an account key."""

import json
from datetime import date
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from benchmarks.positioning import compare
from benchmarks.public_web import SCOPES, public_scan
from marketlens.analysis import extract, verify
from marketlens.models import Briefing, Candidate, Claim, Profile, Source
from marketlens.report import render_markdown
from marketlens.search import TavilyResearch, domain_for
from marketlens.workflow import ResearchError, run_research

DAY = date(2026, 12, 25)


def evidence(company, kind, text, path="product", title="Product information"):
    req = SCOPES[company]
    candidate = Candidate(name=req.company, domain=domain_for(req.company), reason="Fixture")
    item = Source(
        id="v",
        kind=kind,
        title=title,
        excerpt=text,
        url=f"https://{candidate.domain}/{path}",
        published=DAY if kind == "news" else None,
    )
    checked, _ = verify(extract(candidate, [item], req, DAY), [item], req, DAY)
    return checked, candidate, item


class PublicTest(TestCase):
    def test_zero_account_path_closed_to_credentials_and_models(self):
        with self.assertRaises(ValueError):
            TavilyResearch("fake", keyless=True)
        with self.assertRaises(ValueError):
            public_scan(SCOPES["asana"].model_copy(update={"max_depth": "openai"}))
        adapter = TavilyResearch("", keyless=True)
        self.addCleanup(adapter.close)
        with self.assertRaises(ResearchError):
            run_research(SCOPES["asana"], mode="openai", research=adapter)
        self.assertEqual(adapter.attempts, 0)

    def test_public_search_headers_usage_and_exports(self):
        def fake(_client, query, **kwargs):
            self.assertTrue(kwargs["include_usage"])
            self.assertFalse(_client.session.trust_env)
            self.assertFalse(_client.session.proxies)
            self.assertEqual(_client.session.headers.get("X-Tavily-Access-Mode"), "keyless")
            self.assertFalse(
                {k.lower() for k in _client.session.headers}
                & {"authorization", "x-project-id", "x-tavily-orgid"}
            )
            return {
                "results": [
                    {
                        "title": "Asana tasks",
                        "url": "https://asana.com/tasks",
                        "content": "Asana supports task management and Gantt charts.",
                    }
                ],
                "usage": {"credits": 1},
            }

        with (
            patch.dict(
                "os.environ",
                {
                    "TAVILY_API_KEY": "never",
                    "TAVILY_PROJECT": "blocked",
                    "TAVILY_ORG_ID": "blocked",
                    "OPENAI_API_KEY": "never",
                },
                clear=True,
            ),
            patch("marketlens.workflow.dotenv_values", side_effect=AssertionError("no config")),
            patch("marketlens.search.TavilyClient.search", autospec=True, side_effect=fake),
            patch("requests.Session.send", side_effect=AssertionError("no network")),
        ):
            report = public_scan(SCOPES["asana"])
        usage = report.usage
        self.assertEqual(usage.searches, 5)
        self.assertEqual((usage.model_calls, usage.metrics.estimated_usd), (0, 0))
        self.assertEqual(usage.metrics.search_receipts, 5)
        self.assertEqual(usage.metrics.search_credits, 5)
        self.assertEqual(usage.metrics.keyless_searches, 5)
        self.assertIn("Public keyless", render_markdown(report))
        self.assertEqual(Briefing.model_validate_json(report.model_dump_json()), report)

    def test_missing_receipt_is_not_zero_credit_usage(self):
        fake = {
            "results": [
                {
                    "title": "Asana projects",
                    "url": "https://asana.com/projects",
                    "content": "Asana supports task management and Gantt charts.",
                }
            ],
            "usage": {"credits": False},
        }
        with patch("marketlens.search.TavilyClient.search", return_value=fake):
            report = public_scan(SCOPES["asana"])
        self.assertIn("Credit usage unavailable", render_markdown(report))
        self.assertEqual(report.usage.metrics.search_receipts, 0)

    def test_supplement_preserves_unranked_baseline_and_missing_original(self):
        original, updated = compare()

        def products(brief):
            return [brief.baseline, *brief.profiles]

        self.assertEqual(
            [p.candidate.name for p in products(original)], [p.candidate.name for p in products(updated)]
        )
        self.assertTrue(all(p.positioning is None for p in products(original)))
        self.assertEqual(len(products(updated)), 4)
        for p in products(updated):
            self.assertTrue(p.positioning)
            self.assertIn("buyer", p.positioning.source_ids[0])
        self.assertEqual(updated.usage.model_calls, 0)
        self.assertTrue(updated.usage.simulated)

    def test_price_only_and_unrelated_plan_do_not_supply_positioning(self):
        for text in (
            "Starter USD 12 per seat per month.",
            "Enterprise\nFor large organizations that require complex security.\n$92",
            "Starter\nFor small teams with native reporting.\n$10",
        ):
            with self.subTest(offer=text):
                checked, candidate, page = evidence("asana", "pricing", text, "pricing")
                self.assertEqual(bool(checked.positioning), "For small teams" in text)
                guess = Claim(text="For small teams with native reporting", source_ids=[page.id])
                self.assertIsNone(
                    verify(Profile(candidate=candidate, positioning=guess), [page], SCOPES["asana"], DAY)[
                        0
                    ].positioning
                )

    def test_promotion_unlabelled_prices_and_components_are_not_regular_rates(self):
        for text in (
            "Try 3 days free, then $1 CAD/month for 3 months.",
            "$37/mo $49/mo",
            "from $2,300/mo from $2,300/mo",
            "Upgrade to unlock new features starting at $8 a month.",
            "$25 – $350/month for most stores, but scales with traffic.",
            "US$0 per seat/month",
            "$29/year per extension to enhance your store.",
        ):
            with self.subTest(text=text):
                checked, candidate, page = evidence("shopify", "pricing", text, "ca/pricing")
                self.assertIsNone(checked.pricing)
                guessed = Profile(candidate=candidate, pricing=Claim(text=text, source_ids=["v"]))
                self.assertIsNone(verify(guessed, [page], SCOPES["shopify"], DAY)[0].pricing)
        self.assertIsNotNone(
            evidence("shopify", "pricing", "Basic CAD 39 per store per month.", "ca/pricing")[0].pricing
        )

    def test_guest_stay_is_distinct_from_host_and_service_fees(self):
        for text in (
            "For service reservations we charge a 15% service fee.",
            "Hosts pay a 15% service fee.",
            "The single fee is 16% for these listings.",
        ):
            self.assertIsNone(evidence("airbnb", "pricing", text, "help/article/1857")[0].pricing)
        self.assertIsNotNone(
            evidence(
                "airbnb", "pricing", "Guest service fee 14% of the booking subtotal.", "help/article/1857"
            )[0].pricing
        )

    def test_generic_prose_and_addon_templates_are_not_positioning(self):
        for text, path in (
            ("Use search filters to select the number of guests.", "help"),
            ("For many merchants, reporting is important.", "guide"),
            ("A survey template for growing teams.", "templates/surveys"),
            ("Image: Inventory management for small teams.", "help"),
        ):
            self.assertIsNone(evidence("shopify", "features", text, path)[0].positioning)

    def test_release_feed_is_not_an_event(self):
        for title in ("Latest Product Updates topics - Asana Community", "Asana Latest Updates"):
            self.assertFalse(
                evidence("asana", "news", "Asana supports task dashboards.", "c/forum/news/topics", title)[
                    0
                ].news
            )

    def test_approved_phrasings_preserve_explicit_denials(self):
        for name, phrase, status in (
            ("airbnb", "You can use the free cancellation search option to filter for houses.", "supported"),
            ("shopify", "Manage and track inventory for all types of orders.", "supported"),
            ("shopify", "The app does not track inventory for any products.", "unsupported"),
            ("asana", "Asana supports a Gantt chart for team projects.", "supported"),
            ("asana", "Does the app support a Gantt chart?", "unverified"),
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(evidence(name, "features", phrase)[0].requirement.status, status)

    def test_public_run_records_and_holdout_separation(self):
        reports = Path(__file__).resolve().parents[1] / "reports"
        audit = json.loads((reports / "public-web.json").read_text())
        self.assertEqual(len(audit["runs"]), 6)
        self.assertEqual(sum(x["public_queries"] for x in audit["runs"]), 67)
        for run in audit["runs"]:
            self.assertEqual(len(run["measurements"]), run["public_queries"])
            self.assertLessEqual(run["public_queries"], 14)
            self.assertGreater(run["elapsed_ms"], 0)
            self.assertNotIn(run["scope"]["company"], ["Calendly", "Typeform"])
            self.assertFalse(run["scope"]["follow_up"])
        form = (reports / "reviewer.html").read_text()
        self.assertNotIn("fetch(", form)
        self.assertNotIn("public-web.json", form)
        self.assertIn("Download completed review", form)
