"""Synthetic data-platform features and buyer trials, with no provider calls."""

from datetime import date
from unittest import TestCase

from marketlens.analysis import extract, verify
from marketlens.comparison import buyer_task
from marketlens.models import Candidate, Claim, Profile, ResearchRequest, Source

DAY = date(2026, 12, 25)


class DataFeatureTests(TestCase):
    def test_only_verified_workloads_support_trials(self):
        for name, text, task in (
            (
                "EDB",
                "EnterpriseDB runs managed PostgreSQL for large enterprises",
                "running a PostgreSQL workload",
            ),
            ("EDB", "EDB Postgres AI supports logical replication", "keeping a database replica in sync"),
            ("EDB", "EDB provides point-in-time recovery", "recovering data after a failure"),
            ("Databricks", "Databricks runs ETL pipelines", "processing incoming data"),
            (
                "Databricks",
                "Databricks unifies lakehouse storage and SQL analytics",
                "running an analytical query on the same dataset",
            ),
            (
                "Snowflake",
                "Snowflake provides cloud data warehousing",
                "running an analytical query on the same dataset",
            ),
        ):
            with self.subTest(text=text):
                req = ResearchRequest(company=name)
                candidate = Candidate(name=name, reason="Synthetic target")
                page = Source(
                    id="f", kind="features", url="https://sample.test/product", title=name, excerpt=text
                )
                draft = extract(candidate, [page], req, DAY)
                checked, dropped = verify(draft, [page], req, DAY)
                self.assertEqual(dropped, 0)
                claim = Claim(text=text, source_ids=["f"])
                self.assertEqual(checked.features, [claim])
                self.assertEqual(buyer_task(checked, avoid=task), (task, claim))
                self.assertEqual(buyer_task(checked, preferred_id="other"), ("", None))

    def test_broad_terms_and_negated_workloads_cannot_justify_trials(self):
        req = ResearchRequest(company="EDB")
        candidate = Candidate(name=req.company, reason="Synthetic target")
        text = "EDB Postgres AI is a database platform for data and SQL"
        page = Source(id="f", kind="features", url="https://sample.test/product", title="EDB", excerpt=text)
        self.assertFalse(extract(candidate, [page], req, DAY).features)
        guess = Profile(candidate=candidate, features=[Claim(text=text, source_ids=["f"])])
        self.assertEqual(verify(guess, [page], req, DAY)[1], 1)
        page.excerpt = "EDB does not include automated failover"
        checked, _ = verify(extract(candidate, [page], req, DAY), [page], req, DAY)
        self.assertTrue(checked.features)
        self.assertEqual(buyer_task(checked), ("", None))
