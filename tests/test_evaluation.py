"""Offline regressions for the release rubric and secondary event evidence."""

from datetime import timedelta
from unittest import TestCase

from benchmarks.cases import asana, synthetic
from benchmarks.evaluate import evaluate, replay, score
from marketlens.analysis import extract, verify
from marketlens.models import Candidate, Claim


class ReleaseEvidenceTests(TestCase):
    def setUp(self):
        case = asana()
        self.req, self.day = case.request, case.as_of
        self.candidate = Candidate(name="monday.com", domain="monday.com", reason="test")
        self.source = next(s for s in case.sources if s.id == "monday-release")

    def test_official_descriptive_headline_retains_whole_claim(self):
        result = extract(self.candidate, [self.source], self.req, self.day)
        checked, rejected = verify(result, [self.source], self.req, self.day)
        self.assertEqual(rejected, 0)
        self.assertEqual(
            checked.news, [Claim(text=self.source.excerpt.rstrip("."), source_ids=[self.source.id])]
        )
        result.news[0].text = "The announcement introduces beta sign-in"
        self.assertFalse(verify(result, [self.source], self.req, self.day)[0].news)

    def test_another_vendor_announcement(self):
        other = Candidate(name="Asana", domain="asana.com", reason="test")
        page = self.source.model_copy(
            update={
                "title": "Asana · Reporting dashboards",
                "url": "https://asana.com/releases/reports",
                "excerpt": "This release adds dashboards with detailed cost breakdowns.",
            }
        )
        self.assertEqual(extract(other, [page], self.req, self.day).news[0].text, page.excerpt.rstrip("."))

    def test_secondary_release_rule_rejects_weak_signals(self):
        for change in (
            {"published": None},
            {"published": self.day + timedelta(days=1)},
            {"published": self.day - timedelta(days=30)},
            {"url": "https://monday.com/pricing?path=/updates/feature"},
            {"url": "https://outsider.test/updates/access"},
            {"title": "monday.com · Claude access guide"},
            {"title": "monday.com · Rumors of Claude access"},
            {"excerpt": "This announcement introduces a planned Claude preview."},
            {"excerpt": "The announcement introduces no Claude access."},
            {"excerpt": "The announcement introduces new travel benefits."},
            {"excerpt": "The announcement may introduce Claude access."},
        ):
            with self.subTest(change=change):
                page = self.source.model_copy(update=change)
                self.assertFalse(extract(self.candidate, [page], self.req, self.day).news)

    def test_shared_host_cannot_substitute_sibling(self):
        project = Candidate(name="Microsoft Project", domain="microsoft.com", reason="test")
        page = self.source.model_copy(
            update={
                "url": "https://microsoft.com/project/updates/views",
                "title": "Microsoft Project board views",
                "excerpt": "The announcement introduces board views for Microsoft Teams.",
            }
        )
        self.assertFalse(extract(project, [page], self.req, self.day).news)


class EvaluationTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = synthetic("Shopify")
        cls.report = replay(cls.case, "auto")

    def grade(self, report):
        return score(self.case, "auto", report)

    def test_closed_replays(self):
        evaluation = evaluate()
        for mode, calls in (("auto", 0), ("deepagents", 51)):
            totals = evaluation["totals"][mode]
            self.assertEqual(
                totals,
                {
                    "ranks_correct": 6,
                    "ranks_scored": 6,
                    "events_found": 9,
                    "events_expected": 9,
                    "rivals_found": 9,
                    "rivals_expected": 9,
                    "products": 12,
                    "returned": 38,
                    "correct": 38,
                    "available": 38,
                    "recovered": 38,
                    "withheld": 10,
                    "absent": 10,
                    "capability": 12,
                    "searches": 42,
                    "model_calls": calls,
                    "errors": 0,
                },
                evaluation["runs"],
            )
        self.assertEqual(len(evaluation["runs"]), 6)

    def test_wrong_passage_wrong_source_and_duplicate_fail(self):
        for corruption in ("text", "source", "extra", "date", "capability"):
            with self.subTest(corruption=corruption):
                report = self.report.model_copy(deep=True)
                p = report.baseline
                if corruption == "text":
                    p.pricing.text = "Core CAD 49"
                elif corruption == "source":
                    p.pricing.source_ids = p.features[0].source_ids
                elif corruption == "extra":
                    p.features.append(p.features[0])
                elif corruption == "date":
                    next(s for s in report.sources if s.id in p.news[0].source_ids).published = None
                else:
                    p.requirement.evidence[0].text = "Invented"
                result = self.grade(report)
                self.assertTrue(result["issues"])
                counts = result["counts"]
                self.assertTrue(counts["correct"] < counts["returned"] or counts["capability"] < 4)

    def test_missing_profile_does_not_score_as_correct_withholding(self):
        report = self.report.model_copy(deep=True)
        report.profiles = [p for p in report.profiles if p.candidate.name != "WooCommerce"]
        counts = self.grade(report)["counts"]
        self.assertEqual(counts["rivals_found"], 2)
        self.assertEqual(counts["absent"] - counts["withheld"], 3)
        self.assertEqual(counts["available"] - counts["recovered"], 1)

    def test_conflicting_price_and_unverified_positioning_cannot_slip_in(self):
        report = self.report.model_copy(deep=True)
        big = next(p for p in report.profiles if p.candidate.name == "BigCommerce")
        big.pricing = report.baseline.pricing
        next(p for p in report.profiles if p.candidate.name == "WooCommerce").positioning = big.positioning
        counts = self.grade(report)["counts"]
        self.assertEqual(counts["absent"] - counts["withheld"], 2)

    def test_recommendation_cannot_switch_to_unsupported_rival(self):
        report = self.report.model_copy(deep=True)
        report.action = report.action.replace("Wix", "BigCommerce")
        self.assertIn("action lead or product citations incorrect", self.grade(report)["issues"])

    def test_missing_conflict_record_fails_even_when_price_remains_blank(self):
        report = self.report.model_copy(deep=True)
        report.routing.conflict_ids.clear()
        self.assertIn("BigCommerce conflicting offers lost", self.grade(report)["issues"])
