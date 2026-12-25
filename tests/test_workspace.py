"""Workspace rendering contracts, independent of Streamlit's web browser."""

from html.parser import HTMLParser
from pathlib import Path
from unittest import TestCase

from marketlens.models import Briefing
from marketlens.report import BriefView
from marketlens.workspace import Reader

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
        self.assertIn("ml-notes", dom.attributes("id"))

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
