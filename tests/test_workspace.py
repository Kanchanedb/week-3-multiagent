"""Workspace rendering contracts, independent of Streamlit's web browser."""

import tomllib
from html.parser import HTMLParser
from pathlib import Path
from unittest import TestCase

from marketlens.models import Briefing, Objective
from marketlens.report import BriefView
from marketlens.workspace import Reader, brand

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def load(name: str = "asana") -> Briefing:
    return Briefing.model_validate_json((SAMPLES / f"{name}.json").read_text())


class Elements(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.tags = []
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def attributes(self, name):
        return [attrs[name] for _, attrs in self.tags if name in attrs]


class WorkspaceMarkupTests(TestCase):
    def test_brand_shows_project_version_beside_name_with_or_without_a_briefing(self):
        with (SAMPLES.parent / "pyproject.toml").open("rb") as metadata:
            version = tomllib.load(metadata)["project"]["version"]
        for view in (BriefView(load()), None):
            header = brand(view, "Research status")
            self.assertIn(f'MarketLens <span class="ml-version">v{version}</span>', header)
            self.assertLess(header.index("ml-version"), header.index("Research status"))

    def test_curated_decision_and_trial_precede_plan_controls_and_optional_detail(self):
        brief = load()
        original = brief.model_dump_json()
        view = BriefView(brief)
        page = Reader(view).render("Offline sample")
        sequence = (
            "Should Asana match ClickUp’s price?",
            "Compare three alternatives for a US team of 10",
            "Test how chats become tasks before offering a discount.",
            "Next step · Two-week test",
            "Count missed tasks and track setup time.",
            "What would change the decision?",
            "How the plans compare",
            ">$9 offer<",
            ">$12 regular<",
            "Side-by-side comparison",
            "Annual totals require confirmed Gantt charts.",
            "Evidence coverage",
            "Plan terms · Original offers",
            "Reasons to switch or stay",
        )
        positions = [page.index(fragment) for fragment in sequence]
        self.assertEqual(positions, sorted(positions))
        lead = page.split("How the plans compare")[0]
        for phrase in ("$238.80 a year", "if its $9 offer lasts 12 months", "$121.20 more per year"):
            self.assertIn(phrase, lead)
        for source_id in ("asana-price", "clickup-price", "asana-release", "clickup-chat"):
            n = view.index[source_id]
            self.assertIn(f'popovertarget="ml-ref-{n}"', lead)
        self.assertEqual(page.count("Count missed tasks and track setup time."), 1)
        self.assertEqual(page.count("Evidence coverage"), 1)
        self.assertIn("$1,080.00", page)
        self.assertIn("$1,440.00", page)
        self.assertEqual(brief.model_dump_json(), original)

    def test_reported_questions_follow_objective_and_keep_original_next_step(self):
        questions: dict[Objective, str] = {
            "landscape": "Which alternatives to Asana matter most to small project teams?",
            "comparison": "How does Asana compare on price and features?",
            "market_entry": "Who would Asana compete with in this market?",
            "strategy": "How should Asana respond to competitors?",
            "monitoring": "Which recent developments matter to Asana?",
        }
        for objective, question in questions.items():
            with self.subTest(objective=objective):
                brief = load("asana-auto")
                brief.request.objective = objective
                page = Reader(BriefView(brief)).render("Replay")
                self.assertIn(question, page)
                self.assertEqual(page.count(brief.headline), 1)
                self.assertIn(brief.summary, page)
                self.assertIn(brief.counterpoint, page)
                self.assertIn("10 seats · Requires Gantt charts", page)
                self.assertLess(page.index(brief.action), page.index("How the alternatives compare"))
                self.assertIn(brief.change_trigger, page)
                self.assertNotIn("ml-price", page)
                self.assertNotIn("Should Asana match", page)

    def test_single_rival_keeps_headline_and_gaps_without_an_orphan_picker(self):
        brief = load("asana-auto")
        brief.profiles = brief.profiles[1:2]
        brief.profiles[0].candidate.confidence = "weak"
        brief.headline = "New findings"
        brief.summary = "Plan support remains unconfirmed."
        brief.action = "Check the intended plan."
        page = Reader(BriefView(brief)).render("Replay")
        self.assertLess(page.index(brief.headline), page.index(brief.summary))
        self.assertLess(page.index(brief.summary), page.index(brief.action))
        for phrase in ("weak evidence", "Verify the requirement first", "Unverified", "Differences only"):
            self.assertIn(phrase, page)
        for selector in ("Choose a challenger", "Compare rivals", "ml-price", "focus-1"):
            self.assertNotIn(selector, page)

    def test_reported_reader_excludes_operational_details_and_keeps_context(self):
        brief = load("asana-auto")
        brief.discovery_notes = ["Internal query expansion"]
        brief.warnings = ["Internal provider details"]
        view = BriefView(brief)
        page = Reader(view).render("Replay")
        for private in (*brief.discovery_notes, *brief.warnings, "Discovery notes", view.depth_summary):
            self.assertNotIn(private, page)
        self.assertIn("Compare rivals", page)
        self.assertIn("Choose a challenger", page)
        self.assertIn("How does Asana compare with Wrike?", page)
        self.assertIn("Verify the requirement first", page)
        self.assertIn("Required feature supported 2/4", page)
        self.assertIn("Check first", page)

    def test_citation_targets_and_external_links_resolve_for_every_example(self):
        for name in ("asana", "asana-tavily", "asana-auto", "asana-deep-replay"):
            with self.subTest(name=name):
                brief = load(name)
                dom = Elements(Reader(BriefView(brief)).render("Example"))
                ids = dom.attributes("id")
                self.assertEqual(len(set(ids)), len(ids))
                self.assertLessEqual(set(dom.attributes("popovertarget")), set(ids))
                self.assertEqual(set(dom.attributes("href")), {s.url for s in brief.sources})
                self.assertTrue(
                    all(src.startswith("data:image/svg+xml;base64,") for src in dom.attributes("src"))
                )
                self.assertEqual(set(dom.attributes("rel")), {"noopener noreferrer"})
                self.assertEqual({a["type"] for tag, a in dom.tags if tag == "button"}, {"button"})
                self.assertFalse({"script", "form", "iframe"} & {tag for tag, _ in dom.tags})
                self.assertEqual("ml-price" in dom.attributes("name"), name == "asana")
                self.assertEqual(len([x for x in ids if x.startswith("ml-product-")]), 4)

    def test_untrusted_rival_source_text_and_warnings_are_inert(self):
        brief = load()
        bad = '"></button><script>alert(42)</script><img src=x onerror="1">'
        brief.sources[0].title = bad
        brief.sources[1].excerpt = bad
        brief.profiles[0].candidate.name = bad
        brief.warnings.append(bad)
        html = Reader(BriefView(brief)).render(bad)
        self.assertNotIn(bad, html)
        self.assertIn("&lt;script&gt;alert(42)", html)
        dom = Elements(html)
        self.assertFalse(dom.attributes("onerror"))
        self.assertNotIn("x", dom.attributes("src"))
        self.assertNotIn("ml-notes", dom.attributes("id"))
        self.assertNotIn("ml-discovery", dom.attributes("id"))

    def test_difference_filter_keeps_missing_values_and_only_hides_matches(self):
        dom = Elements(Reader(BriefView(load())).render("Sample"))
        self.assertNotIn("r-gantt match", dom.attributes("class"))
        self.assertIn("r-gantt match-1", dom.attributes("class"))
        self.assertNotIn("r-bolt match", dom.attributes("class"))
        brief = load("asana-auto")
        assert brief.baseline
        brief.profiles[1].features[0].text = brief.baseline.features[0].text
        dom = Elements(Reader(BriefView(brief)).render("Auto"))
        self.assertIn("r-features match-2", dom.attributes("class"))
        self.assertNotIn("r-fit match", dom.attributes("class"))

    def test_shortlist_without_baseline_does_not_infer_a_price_or_preferred_switch(self):
        brief = load()
        brief.baseline = None
        brief.profiles = []
        brief.sources = []
        brief.annual_costs = []
        brief.summary = "Insufficient evidence."
        brief.headline = "Research incomplete"
        brief.action = "Check the target with the buyer."
        html = Reader(BriefView(brief)).render("Partial")
        self.assertIn("ml-product-0", html)
        self.assertIn(brief.action, html)
        self.assertIn("Target baseline unavailable", html)
        self.assertNotIn("Recommended response", html)
        self.assertNotIn("Reasons to switch or stay", html)
        self.assertIn("What we could verify", html)
        self.assertIn("Verify support for Gantt charts on each plan.", html)
        self.assertNotIn('class="diff"', html)
        self.assertNotIn("ClickUp", html)
        self.assertNotIn("ml-sources", html)

    def test_weak_candidate_advice_requests_validation(self):
        brief = load("asana-auto")
        brief.profiles[0].candidate.confidence = "weak"
        result = Reader(BriefView(brief))
        self.assertIn("Verify buyer overlap", result.edition.advice[0].title)
        self.assertIn("weak evidence", result.render("Example"))

    def test_no_stale_news_in_product_profile(self):
        brief = load()
        brief.request.news_days = 7
        profile = Reader(BriefView(brief)).render("Sample").split('id="ml-product-0"')[1].split("</aside>")[0]
        self.assertIn("No verified update", profile)
        self.assertNotIn("2026-12-04", profile)
