"""Synthetic comparisons for Blitzy and products outside the vendor directory."""

from unittest import TestCase
from unittest.mock import patch

from marketlens.models import Candidate, ResearchRequest, Source
from marketlens.products import attributed
from marketlens.report import BriefView, render_markdown
from marketlens.search import TavilyResearch, _comparisons, _rank, domain_for, keep_discovery
from marketlens.workflow import run_research
from marketlens.workspace import Reader

REQUEST = ResearchRequest(
    company="blitzy", industry="AI SDLC", audience="enterprise customers", region="United States"
)


def page(title, excerpt, site="guide"):
    return Source(
        id=site, kind="discovery", title=title, excerpt=excerpt, url=f"https://{site}.test/comparison"
    )


class CodingDiscoveryTests(TestCase):
    def test_coding_language_and_product_aliases(self):
        for industry, title, text, name in (
            ("AI SDLC", "Blitzy vs Cursor AI", "Cursor supports AI code generation.", "Cursor"),
            ("AI coding", "GitHub Copilot vs Blitzy", "Both offer coding assistants.", "GitHub Copilot"),
            ("AI software development", "Blitzy vs Codex", "Codex reviews code.", "OpenAI Codex"),
            ("AI agents", "Blitzy is taking on Claude Code", "Claude Code is a coding agent.", "Claude Code"),
            (
                "Code modernization",
                "Blitzy profile",
                "Cognition’s Devin is a direct rival, an autonomous software engineer.",
                "Devin",
            ),
            ("Software engineering", "Blitzy vs Factory.ai", "Factory.ai supports the SDLC.", "Factory.ai"),
        ):
            with self.subTest(title=title):
                req = REQUEST.model_copy(update={"industry": industry})
                picks = _rank(req, [page(title, text)])
                self.assertEqual([(p.name, p.source_ids) for p in picks], [(name, ["guide"])])
        self.assertEqual(domain_for("BLITZY"), "blitzy.com")
        self.assertEqual(domain_for("Blitzy AI"), "blitzy.com")
        self.assertEqual(domain_for("Blitzy Labs"), "")

    def test_new_names_in_markdown_and_prose_still_require_comparison_evidence(self):
        first = page("Blitzy alternatives", "1. **Maple AI** — AI coding agents for development teams.")
        copy = page("Alternatives to Blitzy", first.excerpt, "syndicated")
        second = page("Top Blitzy competitors", "Maple AI offers automatic code completion.", "review")
        self.assertFalse(_rank(REQUEST, [first, copy]))
        (pick,) = _rank(REQUEST, [first, second])
        self.assertEqual((pick.name, pick.domain, pick.source_ids), ("Maple AI", "", ["guide", "review"]))
        direct = page("Developer survey", "Spruce is a coding assistant alternative to Blitzy.")
        self.assertEqual([p.name for p in _rank(REQUEST, [direct])], ["Spruce"])

    def test_unlisted_market_can_match_a_specific_task_without_a_generic_suffix(self):
        req = REQUEST.model_copy(update={"company": "Oak", "industry": "Podcast editing software"})
        good = page("Oak vs Redwood", "Redwood offers podcast editing for production teams.")
        bad = page("Oak vs Cypress", "Cypress offers editing tools for photographers.")
        self.assertEqual([p.name for p in _rank(req, [good, bad])], ["Redwood"])

    def test_reject_integrations_labels_denials_and_target_only_workloads(self):
        for title, text in (
            ("Blitzy alternatives", "AI Coding: software development tools."),
            ("Blitzy alternatives", "Code Generation: a feature of AI coding agents."),
            ("Blitzy alternatives", "Our Platform provides software development tools."),
            ("Blitzy alternatives", "Blitzy's AI coding agent integrates with GitHub Copilot."),
            ("Blitzy alternatives", "Blitzy works with Cursor for code generation."),
            ("Blitzy alternatives", "Cursor is not an AI coding alternative to Blitzy."),
            ("Blitzy vs Devin", "Blitzy offers code generation. Devin offers games."),
            ("Blitzy vs Slack", "Slack receives notifications for pull requests."),
            ("Blitzy vs Cursor", "AI tools for generating medical records."),
            ("Blitzy vs Codex", "Codex is a direct rival to OtherCo for advertising."),
        ):
            with self.subTest(text=text):
                pages = [page(title, text), page(title, text + " More.", "other")]
                self.assertFalse(_rank(REQUEST, pages))
        wrong_scope = REQUEST.model_copy(update={"industry": "sales forecasting"})
        self.assertFalse(_rank(wrong_scope, [page("Blitzy vs Cursor", "Cursor writes code.")]))

    def test_duplicate_url_keeps_the_direct_passage_once_in_either_order(self):
        description = page("Blitzy profile", "Blitzy specializes in the software development lifecycle.")
        comparison = page("Blitzy profile", "Devin is a direct rival, a coding agent that writes code.")
        for pair in ((description, comparison), (comparison, description)):
            pages = {}
            for source in pair:
                keep_discovery(pages, source, REQUEST)
            self.assertEqual(list(pages.values()), [comparison])
            (pick,) = _rank(REQUEST, list(pages.values()))
            self.assertEqual((pick.confidence, pick.source_ids), ("weak", ["guide"]))

    def test_shared_domains_cannot_establish_a_price_for_another_product(self):
        for name, url, title in (
            ("GitHub Copilot", "https://github.com/example/pricing", "GitHub Copilot pricing"),
            ("Claude Code", "https://claude.com/pricing", "Chat subscriptions"),
            ("OpenAI Codex", "https://openai.com/pricing", "ChatGPT subscriptions"),
            ("Amazon Q Developer", "https://aws.amazon.com/redshift/pricing", "Amazon Redshift"),
        ):
            with self.subTest(name=name):
                c = Candidate(name=name, domain=domain_for(name), reason="Synthetic")
                s = Source(
                    id="test", kind="pricing", url=url, title=title, excerpt="Starter USD 9 per month."
                )
                self.assertFalse(attributed(c, s))

    def test_auto_with_nineteen_synthetic_pages_and_seventeen_comparisons(self):
        rows = [
            {
                "url": f"https://source{i}.test/",
                "title": "Blitzy alternatives" if i < 17 else "Other news",
                "content": f"General information for buyer group {i}.",
            }
            for i in range(19)
        ]
        for i, text in enumerate(
            (
                "Devin is an autonomous software engineer. Cursor supports code generation.",
                "Cursor is an AI coding agent. Devin supports the software development lifecycle.",
                "GitHub Copilot is an AI coding assistant.",
            )
        ):
            rows[i]["content"] = text
        rows[2]["title"] = "GitHub Copilot vs Blitzy"

        def reply(query, **kwargs):
            if "alternatives to" in query:
                return {"results": rows[:10]}
            if "vs competitors" in query:
                return {"results": rows[10:]}
            if "product features" in query:
                name = query.split('"')[1]
                path = "features/copilot" if name == "GitHub Copilot" else "platform"
                return {
                    "results": [
                        {
                            "url": f"https://{domain_for(name)}/{path}",
                            "title": name,
                            "content": f"{name} generates code for engineering teams.",
                        }
                    ]
                }
            if "official pricing" in query and '"Cursor"' in query:
                return {
                    "results": [
                        {
                            "url": "https://cursor.com/pricing",
                            "title": "Cursor plans",
                            "content": "Starter USD 18 per month billed monthly.",
                        }
                    ]
                }
            return {"results": []}

        pages = [page(r["title"], r["content"], f"source{i}") for i, r in enumerate(rows)]
        self.assertEqual(len(_comparisons(REQUEST, pages)), 17)
        provider = TavilyResearch("offline-fixture")
        self.addCleanup(provider.close)
        req = REQUEST.model_copy(update={"max_depth": "tavily"})
        with patch("marketlens.search.TavilyClient.search", side_effect=reply) as search:
            report = run_research(req, mode="auto", research=provider)
        self.assertEqual(report.request, req)
        self.assertEqual(
            (report.usage.searches, report.usage.search_limit, report.usage.model_calls), (8, 8, 0)
        )
        self.assertEqual(report.baseline.candidate.domain, "blitzy.com")
        self.assertTrue(report.baseline.features)
        self.assertIsNone(report.baseline.pricing)
        self.assertCountEqual(
            [p.candidate.name for p in report.profiles], ["Devin", "Cursor", "GitHub Copilot"]
        )
        calls = [c.kwargs for c in search.call_args_list]
        self.assertEqual(len(calls), 8)
        self.assertCountEqual(
            [c["query"].split('"')[1] for c in calls if "product features" in c["query"]],
            ["blitzy", "Cursor", "Devin", "GitHub Copilot"],
        )
        self.assertFalse(any(c["topic"] == "news" for c in calls))
        self.assertTrue(any("AI SDLC" in c["query"] and "enterprise customers" in c["query"] for c in calls))
        self.assertTrue(any("coding agents" in c["query"] and "vs competitors" in c["query"] for c in calls))
        self.assertCountEqual(
            [c["include_domains"] for c in calls if "official pricing" in c["query"]],
            [["blitzy.com"], ["cursor.com"]],
        )
        self.assertNotIn("pricing search skipped", " ".join(report.warnings))
        self.assertIn("6 product searches", " ".join(report.discovery_notes))
        self.assertEqual(
            [(p.candidate.name, p.pricing.text) for p in report.profiles if p.pricing],
            [("Cursor", "Starter USD 18 per month billed monthly")],
        )
        self.assertEqual(
            [s.url for s in report.sources if s.kind == "pricing"], ["https://cursor.com/pricing"]
        )
        sources = {s.id: s for s in report.sources if s.kind == "discovery"}
        html, markdown = Reader(BriefView(report)).render("Synthetic"), render_markdown(report)
        for rival in report.profiles:
            self.assertTrue(rival.features)
            self.assertIn(rival.candidate.name, html)
            self.assertIn(rival.candidate.name, markdown)
            self.assertTrue(rival.candidate.source_ids)
            for ref in rival.candidate.source_ids:
                self.assertIn(sources[ref].url, markdown)
