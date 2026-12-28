"""Contract tests for the human-reviewed benchmark. No external providers."""

import json
import re
from collections import Counter
from copy import deepcopy
from pathlib import Path
from unittest import TestCase

from benchmarks.cases import cases
from benchmarks.week4.__main__ import REVISIONS, dataset
from benchmarks.week4.grounding import grounding
from benchmarks.week4.review_checks import correction_checks, escalation
from benchmarks.week4.review_report import scorecard
from marketlens.models import Briefing

REPORT = Path(__file__).resolve().parents[1] / "reports/week4/v1.1.0"


def trace(n, tag="improved"):
    return json.loads((REPORT / "traces" / f"W4-{n:02}-{tag}.json").read_bytes())


def answer(t):
    return Briefing.model_validate(t["briefing"]) if t["briefing"] else None


class ReviewedWeekFourTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.digest = dataset(True)
        cls.rows = cls.data["cases"]
        cls.archive = {c.request.company: c for c in cases()}
        cls.report = json.loads((REPORT / "results.json").read_bytes())
        cls.runs = cls.report["cases"]

    def evaluate(self, n, t, b):
        return correction_checks(
            self.rows[n - 1], b, t, t["error"], t["evaluation"], t["claim_checks"], t["scope_check"]
        )

    def test_reviewed_references_and_saved_runs_agree(self):
        parent, digest = dataset()
        self.assertEqual(self.data["parent"]["sha256"], digest)
        self.assertEqual(self.digest, self.report["dataset_sha256"])
        self.assertEqual(self.report["commits"], REVISIONS)
        self.assertEqual(self.report["human_review"], self.data["human_review"])
        seen = set()
        for n, (old, case, r) in enumerate(zip(parent["cases"], self.rows, self.runs, strict=True), 1):
            for k in ("id", "request", "fixtures", "provider", "limit", "origin", "archive"):
                self.assertEqual(case[k], old[k])
            self.assertEqual(r["id"], case["id"])
            self.assertEqual(r["expected"], case["review"]["reviewed_reference"])
            if case["review"]["decision"] == "Accept":
                self.assertEqual(old["expected"], case["expected"])
            for label, version in REVISIONS.items():
                t = trace(n, label)
                run = r[label]
                self.assertEqual(t["evaluation"], run)
                self.assertEqual(t["review"], case["review"])
                self.assertEqual(t["case_id"], case["id"])
                self.assertEqual(t["dataset_sha256"], self.digest)
                self.assertEqual(t["reference"], case["expected"])
                self.assertEqual(t["version"], version)
                self.assertTrue(t["events"] and t["simulated"] and not t["truncated"])
                self.assertEqual(run["passed"], not run["errors"])
                self.assertLessEqual(run["searches"], case["limit"])
                self.assertEqual(len(t["claim_checks"]), run["citations_total"])
                self.assertEqual(sum(c["matched"] for c in t["claim_checks"]), run["citations_correct"])
                self.assertTrue((REPORT / run["trace"]).exists())
                if case["review"]["decision"] == "Correct":
                    self.assertTrue(run["review_checks"])
                seen.add(t["run_id"])
        self.assertEqual(len(seen), 60)
        self.assertEqual(Counter(r["review"]["decision"] for r in self.rows), {"Accept": 4, "Correct": 26})

    def test_summary_and_live_metrics(self):
        s = scorecard(self.data, self.runs)
        self.assertEqual(s, json.loads((REPORT / "summary.json").read_bytes()))
        self.assertEqual(s["regressions"], ["W4-19"])
        self.assertEqual(s["wins"], ["W4-20", "W4-23", "W4-25", "W4-27", "W4-28"])
        for k, n, retries in [("baseline", 4, 27), ("improved", 8, 30)]:
            m = s[k]["metrics"]
            self.assertEqual(m["research_correctness"]["numerator"], n)
            self.assertEqual(m["correct_agent_escalation"]["numerator"], retries)
            self.assertEqual(m["p95_latency"]["status"], "unmeasured")
            self.assertEqual(m["average_live_research_cost"]["status"], "unmeasured")
        for url in re.findall(r"\]\(([^)]+)\)", (REPORT / "README.md").read_text()):
            self.assertTrue((REPORT / url).is_file(), url)

    def test_recompute_current_checks_from_all_thirty_briefings(self):
        for n, row in enumerate(self.rows, 1):
            with self.subTest(id=row["id"]):
                t = trace(n)
                brief = answer(t)
                self.assertEqual(t["claim_checks"], grounding(row, brief, self.archive))
                checks = self.evaluate(n, t, brief)
                self.assertEqual(
                    checks, [c for c in t["evaluation"]["review_checks"] if c["area"] != "Citation"]
                )
                self.assertEqual(
                    escalation(row, t, brief, t["evaluation"]), t["evaluation"]["escalation_correct"]
                )

    def test_counterexamples_to_the_corrected_text_checks(self):
        # These edits apply only to disposable evaluation inputs, never to application behavior.
        additions = {
            1: "Wrike and monday.com both have general Gantt support.",
            2: "Qualified alternatives — Wix",
            4: "Inferred audience — factories.",
            5: "Geographic overlap and distribution coverage are unknown.",
            6: "Service areas, transport routes and service capabilities are unverified.",
            7: "Supplying materials differs from installation services.",
            8: "Geographic coverage, project capacity and commercial specialization are unknown.",
            9: "Training specialization, delivery model and geographic coverage remain unconfirmed.",
            10: "Enterprise capabilities remain unverified. Subscription price excludes total cost of ownership.",
            11: "Data warehousing is the verified overlap. Other platform capabilities are unverified.",
            12: "Process intelligence is broader than process mining. Functional overlap is unknown.",
            13: "Scope limited to endpoint protection. Cloud security merits further research.",
            14: "Vendor positioning — AI-powered experience orchestration.",
            15: "Cursor offers code generation, Devin is autonomous and GitHub Copilot is a coding assistant. End-to-end SDLC coverage is unverified.",
            21: "Eastbend is an unverified lead. Identical descriptions count as one source.",
        }
        for n, note in additions.items():
            with self.subTest(case=n):
                t = trace(n)
                b = answer(t)
                self.assertTrue(any(not c["passed"] for c in self.evaluate(n, t, b)))
                b.discovery_notes.append(note)
                if n == 7:
                    b.profiles[0].candidate.relationship = "potential"
                self.assertFalse([c for c in self.evaluate(n, t, b) if not c["passed"]])

    def test_targeted_followup_is_distinct_from_initial_feature_search(self):
        t = trace(3)
        b = answer(t)
        self.assertEqual((b.usage.searches, b.usage.search_limit), (14, 15))
        self.assertFalse(self.evaluate(3, t, b)[-1]["passed"])
        t["events"].append(
            {
                "kind": "retrieval",
                "name": "followup",
                "subject": "Booking.com",
                "details": {"attempted": True, "query": "cancellation filters"},
            }
        )
        self.assertTrue(self.evaluate(3, t, b)[-1]["passed"])

    def test_alias_selection_and_editable_scope_are_checked(self):
        t = trace(16)
        b = answer(t)
        b.alias_refs = []
        self.assertFalse(self.evaluate(16, t, b)[0]["passed"])
        t = trace(17)
        t["error"] = (
            "Choose a company to resume.\nwindglass.io · Fleet maintenance in Canada\nwindglass.co.uk · Heat pumps"
        )
        self.assertTrue(all(c["passed"] for c in self.evaluate(17, t, None)))
        for n in (18, 28):
            t = trace(n)
            b = answer(t)
            self.assertTrue(all(c["passed"] for c in self.evaluate(n, t, b)))
            t["scope_check"] = {}
            self.assertFalse(all(c["passed"] for c in self.evaluate(n, t, b)))

    def test_product_evidence_must_be_cited_and_belong_to_the_target(self):
        old = trace(19, "baseline")
        t = trace(19)
        self.assertTrue(old["evaluation"]["passed"])
        self.assertFalse(t["evaluation"]["passed"])
        self.assertEqual([c["kind"] for c in t["claim_checks"] if not c["matched"]], ["overview"])
        b = answer(old)
        b.baseline.features[0].source_ids = b.profiles[0].candidate.source_ids
        self.assertTrue(any(not c["matched"] for c in grounding(self.rows[18], b, {})))
        b = answer(trace(3))
        booking = next(p for p in b.profiles if p.candidate.name == "Booking.com")
        booking.requirement.status = "supported"
        self.assertTrue(any(not c["matched"] for c in grounding(self.rows[2], b, self.archive)))

    def test_gen_academy_partial_attribution_relationship_and_guidance(self):
        t = trace(24)
        self.assertFalse(self.evaluate(24, t, None)[0]["passed"])
        b = answer(trace(27))
        b.baseline.features[0].text = self.rows[23]["expected"]["required_claim"]
        t["claim_checks"] = [
            {
                "kind": "product",
                "company": "The Gen Academy",
                "matched": True,
                "claim": self.rows[23]["expected"]["required_claim"],
                "url": self.rows[23]["expected"]["evidence"][0],
            }
        ]
        self.assertTrue(all(c["passed"] for c in self.evaluate(24, t, b)))
        b.warnings.append("The Gen Academy offers tailored AI training and")
        self.assertFalse(self.evaluate(24, t, b)[-1]["passed"])
        t = trace(26)
        b = answer(t)
        self.assertFalse(self.evaluate(26, t, b)[0]["passed"])
        b.profiles[0].candidate.relationship = "potential"
        self.assertTrue(all(c["passed"] for c in self.evaluate(26, t, b)))
        t = trace(27)
        b = answer(t)
        b.discovery_notes = []
        b.routing.reasons = ["No additional guidance."]
        self.assertFalse(self.evaluate(27, t, b)[0]["passed"])

    def test_retrieval_does_not_count_as_a_diagnostic(self):
        for n in (29, 30):
            t = trace(n)
            b = answer(t)
            self.assertFalse(self.evaluate(n, t, b)[0]["passed"])
            t["checks"].append({"warning": "Suspicious page rejected"})
            self.assertTrue(all(c["passed"] for c in self.evaluate(n, t, b)))

    def test_wrong_retry_count_and_missing_scope_are_rejected(self):
        t = trace(23)
        b = answer(t)
        row = self.rows[22]
        self.assertTrue(escalation(row, t, b, t["evaluation"]))
        original = deepcopy(t["events"])
        retry = next(e for e in original if e["kind"] == "assignment" and e["name"] == "competitor-discovery")
        for events in (
            original + [retry],
            [e for e in original if e["kind"] != "input"],
            [e for e in original if e != retry],
        ):
            t["events"] = events
            self.assertFalse(escalation(row, t, b, t["evaluation"]))
