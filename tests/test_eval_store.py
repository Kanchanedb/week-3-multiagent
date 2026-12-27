"""Durability, privacy, provenance and isolation of local evaluations."""

import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from pydantic import ValidationError

from marketlens.eval_store import ISSUE_TYPES, EvalStore, Feedback, StoreError, briefing_id
from marketlens.models import AgentUsage, Briefing, RunPolicy
from marketlens.providers import ModelRoute
from marketlens.runtime import RunControl


def sample(stem="asana"):
    return Briefing.model_validate_json((Path(__file__).parents[1] / "samples" / f"{stem}.json").read_bytes())


class EvaluationTests(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.path = Path(directory) / "private" / "eval.sqlite3"
        self.store = EvalStore(self.path)
        self.brief = sample()
        self.rating = Feedback(
            usefulness=4, decision="Partly", issues=[ISSUE_TYPES[0]], comment=" Clearer 👍 "
        )

    def test_feedback_rejects_invalid_fields_and_likely_secrets(self):
        invalid_fields: list[dict[str, object]] = [
            {"usefulness": 0},
            {"usefulness": 6},
            {"usefulness": True},
            {"usefulness": "4"},
            {"decision": "Maybe"},
            {"issues": [ISSUE_TYPES[0]] * 2},
            {"issues": ["invalid"]},
            {"comment": "x" * 1001},
            {"comment": "Contact person@example.org"},
            {"comment": "I have sk-proj-testing-12345"},
            {"comment": "API key = secret"},
            {"email": "someone"},
        ]
        for invalid in invalid_fields:
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                Feedback.model_validate({**self.rating.model_dump(), **invalid})
        self.rating.issues.append("unknown")
        with self.assertRaises(ValidationError):
            self.store.save_feedback(self.brief, "A", self.rating)
        self.assertFalse(self.path.exists())

    def test_empty_reads_and_private_prepare(self):
        self.assertIsNone(self.store.get_feedback(self.brief, "A"))
        self.assertIsNone(self.store.get_judge(self.brief, ModelRoute(), "1"))
        self.assertEqual(self.store.records(), [])
        self.assertFalse(self.path.parent.exists())
        self.store.prepare()
        self.assertEqual(self.store.records(), [])
        self.assertTrue(self.path.is_file())
        if os.name == "posix":
            self.assertEqual(self.path.stat().st_mode & 0o077, 0)
            self.assertEqual(self.path.parent.stat().st_mode & 0o077, 0)
            self.path.chmod(0o644)
            with self.assertRaises(StoreError):
                self.store.prepare()

    def test_decision_only_feedback_can_coexist_with_previous_ratings(self):
        self.store.save_feedback(self.brief, "older", self.rating)
        self.store.save_feedback(self.brief, "new", Feedback(decision="Yes"))
        self.assertEqual(self.store.get_feedback(self.brief, "new"), Feedback(decision="Yes"))
        self.assertEqual(self.store.get_feedback(self.brief, "older"), self.rating)
        self.assertEqual([row["payload"]["usefulness"] for row in self.store.records()], [4, None])
        with self.assertRaises(ValidationError):
            Feedback.model_validate({"usefulness": 5})

    def test_update_once_per_report_and_reviewer_without_storing_identity_or_sources(self):
        report = self.brief
        before = report.model_dump_json()
        other = report.model_copy(update={"action": "A revised recommendation"})
        reviewer = "session-only-832130"
        with self.assertRaises(StoreError):
            self.store.save_feedback(report, " ", self.rating)
        self.store.save_feedback(report, reviewer, self.rating)
        reopened = EvalStore(self.path)
        self.assertIsNone(reopened.get_feedback(other, reviewer))
        self.assertIsNone(reopened.get_feedback(report, "B"))
        previous = reopened.get_feedback(report, reviewer)
        assert previous is not None
        self.assertEqual(previous.comment, "Clearer 👍")
        updated = Feedback(usefulness=5, decision="Yes")
        reopened.save_feedback(report, reviewer, updated)
        reopened.save_feedback(report, "B", self.rating)
        self.assertEqual(self.store.get_feedback(report, reviewer), updated)
        self.assertEqual(self.store.get_feedback(report, "B"), self.rating)
        rows = self.store.records()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["payload"], updated.model_dump())
        self.assertEqual(datetime.fromisoformat(rows[0]["updated_at"]).tzinfo, UTC)
        self.assertNotIn(reviewer, json.dumps(rows))
        self.assertNotIn("identity", rows[0])
        data = self.path.read_bytes()
        for text in (reviewer, report.summary, report.sources[0].url):
            self.assertNotIn(text.encode(), data)
        self.assertEqual(before, report.model_dump_json())

    def test_provenance_for_sample_archive_replay_and_partial_live(self):
        archived = sample("asana-tavily")
        replay = sample("asana-auto")
        with closing(RunControl(RunPolicy(search_provider="exa"))) as run:
            usage = AgentUsage(
                partial=True,
                model_calls=0,
                searches=0,
                search_limit=8,
                tool_calls=0,
                notes=0,
                metrics=run.metrics(set(), 0, 0),
            )
        live = archived.model_copy(update={"usage": usage})
        for brief in (self.brief, archived, replay, live):
            self.store.save_feedback(brief, "reviewer", self.rating)
        rows = self.store.records()
        self.assertEqual([r["origin"] for r in rows], ["sample", "archive", "replay", "live"])
        self.assertEqual([r["search_provider"] for r in rows], [None, "tavily", None, "exa"])
        self.assertTrue(rows[2]["simulated"])
        self.assertTrue(rows[3]["partial"])
        live.usage.delegations = {"one": 1, "two": 2}
        key = briefing_id(live)
        live.usage.delegations = {"two": 2, "one": 1}
        self.assertEqual(briefing_id(live), key)
        live.sources[0].excerpt += " New evidence."
        self.assertNotEqual(briefing_id(live), key)

    def test_first_judge_result_wins_per_briefing_model_and_rubric(self):
        route = ModelRoute()

        def write(number):
            return self.store.save_judge(self.brief, route, "1", {"index": number})

        with ThreadPoolExecutor(max_workers=3) as workers:
            results = list(workers.map(write, range(6)))
        first = self.store.get_judge(self.brief, route, "1")
        self.assertEqual(results, [first] * 6)
        self.assertEqual(len(self.store.records()), 1)
        self.assertIsNone(self.store.get_judge(self.brief, ModelRoute(model="other"), "1"))
        self.assertIsNone(self.store.get_judge(self.brief, route, "2"))
        self.assertIsNone(self.store.get_judge(sample("asana-auto"), route, "1"))

    def test_storage_errors_are_safe(self):
        self.store.save_feedback(self.brief, "A", self.rating)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE evaluations SET payload='sensitive-value'")
        for read in [self.store.records, lambda: self.store.get_feedback(self.brief, "A")]:
            with self.assertRaises(StoreError) as failure:
                read()
            self.assertNotIn("sensitive-value", str(failure.exception))
        with self.assertRaises(StoreError) as failure:
            EvalStore(self.path / "secret-path").prepare()
        self.assertNotIn("secret-path", str(failure.exception))
