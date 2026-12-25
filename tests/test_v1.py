"""V1 invariants, including a race test at the actual search client boundary."""

import contextlib
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from unittest import TestCase
from unittest.mock import patch

from pydantic import ValidationError

from marketlens.analysis import verify
from marketlens.comparison import Decision, validate_decision
from marketlens.models import QUESTIONS, Briefing, Candidate, Claim, Profile, ResearchRequest, Source
from marketlens.pricing import check_annual_costs
from marketlens.report import render_markdown
from marketlens.search import TavilyResearch
from marketlens.workflow import load_sample, load_snapshot, run_research


class V1Tests(TestCase):
    def test_parallel_budget_is_hard_even_when_upstream_fails(self):
        for extra, limit in [(False, 14), (True, 18)]:
            adapter = TavilyResearch("test", follow_up=extra)
            gate = threading.Barrier(24)

            def worker(_, gate=gate, adapter=adapter):
                gate.wait(timeout=8)
                with contextlib.suppress(RuntimeError):
                    adapter._query("test", "features", 1)

            with (
                patch("marketlens.search.TavilyClient.search", side_effect=TimeoutError()) as call,
                ThreadPoolExecutor(max_workers=24) as pool,
            ):
                list(pool.map(worker, range(24)))
            adapter.close()
            self.assertEqual(adapter.attempts, limit)
            self.assertEqual(call.call_count, limit)

    def test_follow_up_is_opt_in_and_once_per_company(self):
        def provider(query, **kwargs):
            if "alternatives to" in query or "vs competitors" in query:
                base = "https://comparison.test" if "alternatives to" in query else "https://guide.test"
                return {
                    "results": [
                        {
                            "title": f"Asana vs {name}",
                            "url": f"{base}/{name}",
                            "content": f"{name} offers project management for small teams in the United States.",
                        }
                        for name in ["Wrike", "ClickUp", "Trello"]
                    ]
                }
            return {"results": []}

        for enabled, n in [(True, 18), (False, 14)]:
            with patch("marketlens.search.TavilyClient.search", side_effect=provider) as requests:
                report = run_research(
                    ResearchRequest(follow_up=enabled), research=TavilyResearch("mock", follow_up=enabled)
                )
                self.assertEqual(len(report.profiles), 3)
                self.assertEqual(requests.call_count, n)
                extra = [
                    a.kwargs["query"] for a in requests.call_args_list if "billing FAQ" in a.kwargs["query"]
                ]
                self.assertEqual(len(extra), 4 if enabled else 0)
                self.assertEqual(len(extra), len(set(extra)))
                self.assertIn("too little", report.summary)

    def test_cannot_relabel_a_vendor_blog_or_subset_as_a_verified_price(self):
        c = Candidate(name="Example", domain="example.com", reason="Target")
        profile = Profile(candidate=c, pricing=Claim(text="$9 per user per month", source_ids=["p"]))
        for path, excerpt in [
            ("/blog/pricing", "$9 per user per month"),
            ("/pricing", "$19 per user per month"),
            ("/article", "$9 per user per month"),
        ]:
            src = Source(
                id="p", title="Price", url="https://example.com" + path, kind="pricing", excerpt=excerpt
            )
            result, count = verify(profile, [src], ResearchRequest(), date.today())
            self.assertIsNone(result.pricing)
            self.assertEqual(count, 1)

    def test_billing_conditions_and_arithmetic_are_checked(self):
        sample = load_sample()
        check_annual_costs(sample)
        for field, value in [
            ("currency", "GBP"),
            ("cadence", "Monthly"),
            ("quantity", "7 seats"),
            ("promotion", ""),
            ("capability", "unknown"),
            ("region", "India"),
        ]:
            modified = sample.model_copy(deep=True)
            setattr(modified.profiles[0].terms, field, value)
            with self.assertRaises(ValueError):
                check_annual_costs(modified)
        sample.annual_costs[0].usd += 1
        with self.assertRaises(ValueError):
            check_annual_costs(sample)

    def test_decision_requires_correct_rival_baseline_and_news(self):
        report = load_snapshot()
        a, b = report.profiles[:2]
        good = {
            "lead": a.candidate.name,
            "rival_feature_id": a.features[0].source_ids[0],
            "baseline_feature_id": report.baseline.features[0].source_ids[0],
            "news_id": None,
        }
        self.assertIs(validate_decision(Decision(**good), report.baseline, report.profiles), a)
        for field, value in [
            ("lead", "Asana"),
            ("baseline_feature_id", good["rival_feature_id"]),
            ("rival_feature_id", b.features[0].source_ids[0]),
            ("news_id", "unknown"),
        ]:
            with self.assertRaises(ValueError):
                validate_decision(Decision(**{**good, field: value}), report.baseline, report.profiles)

    def test_legacy_snapshots_and_invalid_references(self):
        old = load_snapshot().model_dump()
        for field in ["baseline", "questions", "summary_ids", "counterpoint_ids", "action_ids", "change_ids"]:
            old.pop(field)
        legacy = Briefing.model_validate(old)
        self.assertIn("Target baseline unavailable", render_markdown(legacy))
        old["summary_ids"] = ["does-not-exist"]
        with self.assertRaises(ValidationError):
            Briefing.model_validate(old)

    def test_saved_reports_include_all_questions_and_compared_products(self):
        for sample in (load_sample(), load_snapshot()):
            self.assertEqual(len(sample.profiles), 3)
            self.assertEqual(sample.baseline.candidate.name, sample.request.company)
            self.assertNotIn(sample.request.company, [p.candidate.name for p in sample.profiles])
            self.assertTrue(sample.change_trigger and sample.change_ids and sample.summary_ids)
            self.assertTrue(all(p.advantage and p.limitation for p in sample.profiles))
            self.assertEqual(sample.questions, QUESTIONS)
            for q in QUESTIONS:
                self.assertEqual(render_markdown(sample).count(q), 1)
