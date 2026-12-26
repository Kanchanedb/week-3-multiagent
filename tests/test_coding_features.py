"""Synthetic coding workloads, with no provider calls."""

from datetime import date
from unittest import TestCase

from marketlens.analysis import extract, verify
from marketlens.comparison import buyer_task, eligible_rival
from marketlens.models import Candidate, Claim, Profile, ResearchRequest, Source

DAY = date(2026, 12, 25)


class CodingFeatureTests(TestCase):
    def setUp(self):
        self.req = ResearchRequest(company="Blitzy")
        self.candidate = Candidate(name="Blitzy", reason="Synthetic target")

    def page(self, text):
        return Source(
            id="f", kind="features", url="https://sample.test/features", title="Blitzy", excerpt=text
        )

    def test_coding_trials_cite_the_exact_supported_activity(self):
        for text, task in (
            ("Blitzy generates code", "writing code for a small feature"),
            ("Blitzy writes production-ready software from a spec", "writing code for a small feature"),
            ("Blitzy builds production-grade software", "writing code for a small feature"),
            ("Blitzy offers AI-assisted coding", "writing code for a small feature"),
            ("Blitzy supports automated code reviews", "reviewing a code change"),
            ("Blitzy provides AI code review", "reviewing a code change"),
            ("Blitzy reviews pull requests", "reviewing a code change"),
            ("Blitzy refactors legacy code", "refactoring an existing module"),
            ("Blitzy generates unit tests", "writing tests for a code change"),
            ("Blitzy runs integration tests", "testing a code change"),
            ("Blitzy tests software", "testing a code change"),
            ("Blitzy opens a draft pull request", "opening a pull request"),
        ):
            with self.subTest(text=text):
                page = self.page(text)
                draft = extract(self.candidate, [page], self.req, DAY)
                checked, dropped = verify(draft, [page], self.req, DAY)
                claim = Claim(text=text, source_ids=["f"])
                self.assertEqual(dropped, 0)
                self.assertEqual(checked.features, [claim])
                self.assertEqual(buyer_task(checked), (task, claim))
                self.assertEqual(buyer_task(checked, preferred_id="other"), ("", None))

    def test_generic_marketing_and_mentions_do_not_prove_a_workload(self):
        for text in (
            "Blitzy is a leading AI coding platform",
            "Blitzy is the future of software development",
            "Blitzy improves code quality for developers",
            "Blitzy publishes a guide to code reviews and software testing",
            "Blitzy generates software documentation",
            "Blitzy generates promotional codes for merchants",
        ):
            with self.subTest(text=text):
                page = self.page(text)
                self.assertFalse(extract(self.candidate, [page], self.req, DAY).features)
                guess = Profile(candidate=self.candidate, features=[Claim(text=text, source_ids=["f"])])
                self.assertEqual(verify(guess, [page], self.req, DAY)[1], 1)

    def test_negations_cannot_justify_trials_or_be_removed_from_citations(self):
        for text in (
            "Blitzy does not generate code",
            "Blitzy can't review pull requests",
            "Blitzy cannot refactor legacy code",
            "Blitzy won’t run unit tests",
        ):
            with self.subTest(text=text):
                page = self.page(text)
                draft = extract(self.candidate, [page], self.req, DAY)
                checked, _ = verify(draft, [page], self.req, DAY)
                self.assertEqual(checked.features, [Claim(text=text, source_ids=["f"])])
                self.assertEqual(buyer_task(checked), ("", None))
                self.assertFalse(eligible_rival(checked))
                guess = Profile(
                    candidate=self.candidate, features=[Claim(text="Blitzy generates code", source_ids=["f"])]
                )
                self.assertEqual(verify(guess, [page], self.req, DAY)[1], 1)
