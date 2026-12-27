"""Offline reporting against saved user and model evaluations."""

import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from unittest import TestCase
from unittest.mock import patch

from benchmarks.feedback import main, summarize
from marketlens.eval_store import ISSUE_TYPES, EvalStore, Feedback, briefing_id
from marketlens.judge import WEIGHTS, CriterionScore, JudgeResult
from marketlens.models import Briefing
from marketlens.providers import ModelRoute


def judge(score=4, issues=None, route=None, version="1"):
    return JudgeResult(
        rubric_version=version,
        scores={
            key: CriterionScore(score=score, reason="Private explanation", source_ids=["alternatives"])
            for key in WEIGHTS
        },
        summary="Private summary",
        critical_issues=issues or [],
        route=route or ModelRoute(),
        input_tokens=100,
        output_tokens=50,
    ).model_dump(mode="json")


class SummaryTests(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("marketlens.eval_store.DEFAULT_PATH", Path(directory) / "eval.sqlite3"))

    def cli(self, *args):
        with patch("sys.argv", ["feedback", *args]), patch("sys.stdout", new_callable=StringIO) as output:
            main()
        return output.getvalue()

    def test_empty_and_saved_local_results_without_identifiers_or_free_text(self):
        self.assertEqual(json.loads(self.cli("--json")), [])
        self.assertIn("No evaluations", self.cli())
        brief = Briefing.model_validate_json((Path(__file__).parents[1] / "samples/asana.json").read_bytes())
        store = EvalStore()
        responses: list[tuple[str, int, Literal["Yes", "Partly", "No"]]] = [
            ("a", 1, "No"),
            ("a", 3, "Partly"),
            ("b", 5, "Yes"),
        ]
        for person, score, decision in responses:
            rating = Feedback(
                usefulness=score, decision=decision, issues=[ISSUE_TYPES[0]], comment="Private comment"
            )
            store.save_feedback(brief, person * 32, rating)
        store.save_judge(brief, ModelRoute(), "1", judge(issues=["Private issue"]))
        key = briefing_id(brief)
        view = self.cli("--json", "--briefing", key[:12])
        text = self.cli()
        for value in ("Private", brief.request.company, key, "a" * 32):
            self.assertNotIn(value, view + text)
        [sample] = json.loads(view)
        self.assertEqual((sample["origin"], sample["briefings"]), ("sample", 1))
        self.assertEqual(
            sample["feedback"],
            {
                "responses": 2,
                "usefulness_count": 2,
                "mean_usefulness": 4,
                "decision_counts": {"Yes": 1, "Partly": 1, "No": 0},
                "issue_counts": {ISSUE_TYPES[0]: 2},
            },
        )
        self.assertIn("usefulness 4.0/5", text)
        self.assertIn("mean 80.0%", text)

    def test_optional_usefulness_counts_only_supplied_ratings(self):
        brief = Briefing.model_validate_json((Path(__file__).parents[1] / "samples/asana.json").read_bytes())
        store = EvalStore()
        store.save_feedback(brief, "a", Feedback(decision="No"))
        feedback = json.loads(self.cli("--json"))[0]["feedback"]
        self.assertEqual(feedback["usefulness_count"], 0)
        self.assertIsNone(feedback["mean_usefulness"])
        self.assertIn("responses 1", self.cli())
        self.assertNotIn("None/5", self.cli())
        store.save_feedback(brief, "b", Feedback(usefulness=4, decision="Yes"))
        feedback = json.loads(self.cli("--json"))[0]["feedback"]
        self.assertEqual(feedback["responses"], 2)
        self.assertEqual(feedback["decision_counts"], {"Yes": 1, "Partly": 0, "No": 1})
        self.assertEqual(feedback["usefulness_count"], 1)
        self.assertEqual(feedback["mean_usefulness"], 4)
        self.assertIn("usefulness 4.0/5 (1 rating)", self.cli())

    def test_separate_sources_completeness_models_and_rubrics(self):
        def row(key, payload, origin="live", search="exa", partial=False):
            return {
                "kind": "judge",
                "briefing_id": key,
                "payload": payload,
                "origin": origin,
                "search_provider": search,
                "partial": partial,
            }

        rows = [
            row("a", judge(5)),
            row("b", judge(2, ["Price mismatch", "Invalid source"])),
            row("b", judge(4, version="2")),
            row("a", judge(1, route=ModelRoute(model="different-model"))),
            row("c", judge(), partial=True),
            row("d", judge(), search="context"),
            row("e", judge(), origin="archive", search="tavily"),
            row("f", judge(), origin="replay", search=None),
        ]
        groups = summarize(rows)
        self.assertEqual(len(groups), 5)
        [live] = [g for g in groups if g["briefings"] == 2]
        self.assertIsNone(live["feedback"]["mean_usefulness"])
        self.assertEqual(len(live["judges"]), 3)
        [pair] = [review for review in live["judges"] if review["evaluations"] == 2]
        self.assertEqual(pair["mean_weighted_pct"], 70)
        self.assertEqual(pair["mean_scores"], dict.fromkeys(WEIGHTS, 3.5))
        self.assertEqual((pair["flagged_briefings"], pair["critical_issues"]), (1, 2))

    def test_ambiguous_absent_and_invalid_data_stop_safely(self):
        records = [
            {
                "kind": "feedback",
                "briefing_id": key,
                "origin": "sample",
                "search_provider": None,
                "partial": False,
                "payload": {"comment": "Private"},
            }
            for key in ("abc", "abd")
        ]
        with (
            patch("benchmarks.feedback.EvalStore.records", return_value=records),
            patch("sys.stderr", new_callable=StringIO) as err,
        ):
            for prefix in ("ab", "xxx", ""):
                with self.assertRaises(SystemExit):
                    self.cli("--briefing", prefix)
            self.assertIn("Use a longer ID", err.getvalue())
            self.assertIn("No evaluations match", err.getvalue())
            with self.assertRaises(SystemExit):
                self.cli("--json")
            records[:] = [records[0] | {"payload": judge()}]
            for change in ({"origin": "Private", "kind": "judge"}, {"kind": "Private"}):
                records[0].update({"origin": "sample"} | change)
                with self.assertRaises(SystemExit):
                    self.cli("--json")
        self.assertNotIn("Private", err.getvalue())
