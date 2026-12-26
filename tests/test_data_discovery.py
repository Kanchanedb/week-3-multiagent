"""Synthetic comparison pages and offline research for PostgreSQL and analytics buyers."""

from unittest import TestCase
from unittest.mock import patch

from marketlens.models import ResearchRequest, Source
from marketlens.report import BriefView, render_markdown
from marketlens.search import TavilyResearch, _rank, discovery_gap, domain_for
from marketlens.workflow import ResearchError, run_research
from marketlens.workspace import Reader

EDB = ResearchRequest(company="EDB", industry="Enterprise PostgreSQL database", audience="Enterprises")
DATA = ResearchRequest(company="Databricks", industry="Data and AI platform", audience="Enterprises")


def page(title, text, publisher="guide"):
    return Source(
        id=publisher, kind="discovery", url=f"https://{publisher}.test/compare", title=title, excerpt=text
    )


class DataDiscoveryTests(TestCase):
    def test_qualified_names_do_not_split_into_extra_products(self):
        for title, name in (
            ("EnterpriseDB vs Amazon RDS for PostgreSQL", "Amazon RDS for PostgreSQL"),
            ("Azure Database for PostgreSQL vs EDB Postgres AI", "Azure Database for PostgreSQL"),
            ("EDB (EnterpriseDB) vs Crunchy Bridge", "Crunchy Data"),
            ("EnterpriseDB vs Blue Sky", "Blue Sky"),
        ):
            with self.subTest(title=title):
                picks = _rank(EDB, [page(title, "Both run managed Postgres databases.")])
                self.assertEqual([p.name for p in picks], [name])
        self.assertEqual(domain_for("EnterpriseDB"), "enterprisedb.com")
        self.assertEqual(domain_for("Blue Sky"), "")

    def test_abbreviated_categories_keep_the_same_workload(self):
        for scope in ("Big data", "Data & AI", "Data + AI", "Analytics", "Data intelligence platform"):
            with self.subTest(scope=scope):
                req = DATA.model_copy(update={"industry": scope})
                result = page("Databricks vs BigQuery", "BigQuery offers a serverless SQL warehouse.")
                self.assertEqual([c.name for c in _rank(req, [result])], ["Google BigQuery"])
        req = EDB.model_copy(update={"company": "EnterpriseDB", "industry": "Database software"})
        match = page("EDB vs Percona", "Percona offers PostgreSQL support.")
        self.assertEqual([c.name for c in _rank(req, [match])], ["Percona"])
        self.assertFalse(_rank(req.model_copy(update={"industry": "payroll software"}), [match]))

    def test_unknown_product_list_rows_need_independent_evidence(self):
        first = page("Databricks alternatives", "RidgeWare: Cloud data warehouse for enterprises.")
        copy = page("Databricks alternatives", first.excerpt, "copy")
        second = page(
            "Alternatives to Databricks", "| RidgeWare | Managed lakehouse for analytics.", "guide2"
        )
        self.assertFalse(_rank(DATA, [first, copy]))
        picks = _rank(DATA, [first, second])
        self.assertEqual(
            [(p.name, p.domain, p.source_ids) for p in picks], [("RidgeWare", "", ["guide", "guide2"])]
        )

    def test_reject_headings_ambiguous_terms_and_unrelated_comparisons(self):
        for req, title, text in (
            (EDB, "EDB Postgres AI vs Slack", "Slack offers chat."),
            (EDB, "EDB vs PostgreSQL", "PostgreSQL supports many database clients."),
            (EDB, "EDB vs Aurora", "PostgreSQL support varies."),
            (EDB, "EnterpriseDB vs RDS", "These PostgreSQL plans vary."),
            (EDB, "Postgres Database Providers: A Comparative Analysis | EnterpriseDB", "PostgreSQL plans."),
            (EDB, "EDB alternatives", "Benefits: Postgres backups."),
            (DATA, "Databricks vs Fabric", "Fabric is an analytics platform."),
            (DATA, "Databricks vs Snowflake", "Snowflake offers branded merchandise."),
            (DATA, "Databricks alternatives", "The lakehouse integrates with BigQuery."),
            (
                DATA,
                "Data lakes compared",
                "Databricks uses a data lake.\nDelta Lake: A storage layer for data lakes.",
            ),
        ):
            with self.subTest(title=title):
                self.assertFalse(_rank(req, [page(title, text), page(title, text + " More.", "other")]))

    def test_explicit_substitution_is_distinct_from_a_mention_or_denial(self):
        title = "PostgreSQL service comparison"
        direct = page(
            title, "Percona for PostgreSQL provides an alternative to OtherDB, EnterpriseDB and SkyDB."
        )
        direct.url = "https://www.percona.com/compare"
        (pick,) = _rank(EDB, [direct])
        self.assertEqual((pick.name, pick.confidence), ("Percona", "weak"))
        self.assertIn("Only vendor comparisons", pick.reason)
        for text in (
            "Percona is not an alternative to EnterpriseDB for PostgreSQL.",
            "Percona supports Postgres and EnterpriseDB migrations.",
            "Percona offers a PostgreSQL alternative to OtherDB. EnterpriseDB is also mentioned.",
        ):
            self.assertFalse(_rank(EDB, [page(title, text)]))

    def test_no_results_distinguishes_search_from_insufficient_corroboration(self):
        other = page("EnterpriseDB pricing", "PostgreSQL support levels.")
        weak = page("EDB alternatives", "Percona supports PostgreSQL.", "other")
        self.assertIn("no usable results", discovery_gap(EDB, []))
        self.assertIn("none mentioned", discovery_gap(EDB, [other]))
        self.assertIn("1 of 2", discovery_gap(EDB, [other, weak]))
        provider = TavilyResearch("offline-only")
        self.addCleanup(provider.close)
        rows = [{"title": s.title, "url": s.url, "content": s.excerpt} for s in (other, weak)]
        with (
            patch("marketlens.search.TavilyClient.search", return_value={"results": rows}),
            self.assertRaisesRegex(ResearchError, "1 of 2 discovery results"),
        ):
            run_research(EDB, mode="tavily", research=provider)

        def reply(query, **kwargs):
            if "product features" in query:
                return {
                    "results": [
                        {
                            "url": "https://enterprisedb.com/features",
                            "title": "EDB",
                            "content": "EDB offers managed PostgreSQL.",
                        }
                    ]
                }
            return {"results": rows}

        provider = TavilyResearch("offline-only")
        self.addCleanup(provider.close)
        with patch("marketlens.search.TavilyClient.search", side_effect=reply):
            report = run_research(EDB, mode="tavily", research=provider)
        self.assertFalse(report.profiles)
        self.assertIn(discovery_gap(EDB, [other, weak]), report.warnings)

    def test_delegated_discovery_keeps_scope_and_adds_market_language(self):
        provider = TavilyResearch("offline-only")
        self.addCleanup(provider.close)
        with patch("marketlens.search.TavilyClient.search", return_value={"results": []}) as search:
            for req, expected in ((EDB, "EnterpriseDB"), (DATA, "data lakehouse")):
                provider.scoped_search(req, None, "discovery", "direct alternatives")
                query = search.call_args.kwargs["query"]
                for phrase in (req.company, req.industry, req.region, req.audience, expected):
                    self.assertIn(phrase, query)
        self.assertEqual(search.call_count, 2)

    def test_auto_shortlist_reaches_workspace_and_export(self):
        for req, target, rivals, task, expansion in (
            (EDB, "EnterpriseDB", ["Percona", "Crunchy Data"], "managed PostgreSQL", "EnterpriseDB"),
            (
                DATA,
                "Databricks",
                ["Snowflake", "Google BigQuery", "Microsoft Fabric"],
                "data warehouse",
                "lakehouse",
            ),
        ):
            with self.subTest(company=req.company):
                self.check_report(req, target, rivals, task, expansion)

    def check_report(self, req, target, rivals, task, expansion):
        def reply(query, **kwargs):
            if "alternatives to" in query or "vs competitors" in query:
                site = "review" if "alternatives to" in query else "guide"
                return {
                    "results": [
                        {
                            "title": f"{target} alternatives",
                            "url": f"https://{site}.test/compare",
                            "content": "\n".join(
                                f"{r}: Offers {task} for enterprises according to {site}." for r in rivals
                            ),
                        }
                    ]
                }
            if "product features" in query:
                name = query.split('"')[1]
                return {
                    "results": [
                        {
                            "title": f"{name} features",
                            "url": f"https://{domain_for(name)}/overview",
                            "content": f"{name} offers {task} for enterprise workloads.",
                        }
                    ]
                }
            if "official pricing" in query:
                name = query.split('"')[1]
                return {
                    "results": [
                        {
                            "title": f"{name} pricing",
                            "url": f"https://{domain_for(name)}/pricing",
                            "content": f"{name} Starter USD 90 per month billed monthly.",
                        }
                    ]
                }
            return {"results": []}

        provider = TavilyResearch("offline-only")
        self.addCleanup(provider.close)
        with patch("marketlens.search.TavilyClient.search", side_effect=reply) as search:
            brief = run_research(
                req.model_copy(update={"max_depth": "tavily"}), mode="auto", research=provider
            )
        self.assertEqual(brief.baseline.candidate.domain, domain_for(req.company))
        self.assertCountEqual([p.candidate.name for p in brief.profiles], rivals)
        self.assertEqual(brief.usage.model_calls, 0)
        self.assertEqual((search.call_count, brief.usage.searches, brief.usage.search_limit), (8, 8, 8))
        queries = [c.kwargs["query"] for c in search.call_args_list]
        # With two rivals all three price lookups fit. With three rivals, only
        # the baseline and highest-ranked rival fit after all feature checks.
        priced = {"EDB", "Crunchy Data", "Percona"} if req == EDB else {"Databricks", "Google BigQuery"}
        self.assertCountEqual(
            [q.split('"')[1] for q in queries if "product features" in q], [req.company, *rivals]
        )
        self.assertCountEqual([q.split('"')[1] for q in queries if "official pricing" in q], priced)
        self.assertFalse(any(c.kwargs["topic"] == "news" for c in search.call_args_list))
        self.assertIn(f"{3 if req == EDB else 6} product searches", " ".join(brief.discovery_notes))
        self.assertTrue(any("vs competitors" in q and expansion in q for q in queries))
        self.assertFalse(any("per user" in q for q in queries))
        html = Reader(BriefView(brief)).render("Synthetic")
        markdown = render_markdown(brief)
        ids = {s.id for s in brief.sources if s.kind == "discovery"}
        self.assertEqual(len(ids), 2)
        prices = {s.id: s.url for s in brief.sources if s.kind == "pricing"}
        self.assertEqual(len(prices), len(priced))
        for profile in [brief.baseline, *brief.profiles]:
            name = profile.candidate.name
            self.assertEqual(
                [c.text for c in profile.features], [f"{name} offers {task} for enterprise workloads"]
            )
            if name in priced:
                self.assertIsNotNone(profile.pricing)
                self.assertEqual(profile.pricing.text, f"{name} Starter USD 90 per month billed monthly")
                self.assertEqual(
                    [prices[ref] for ref in profile.pricing.source_ids],
                    [f"https://{domain_for(name)}/pricing"],
                )
            else:
                self.assertIsNone(profile.pricing)
                self.assertIn("Unverified price", profile.comparability)
        for profile in brief.profiles:
            self.assertEqual(set(profile.candidate.source_ids), ids)
            self.assertIn(profile.candidate.name, html)
            self.assertIn(profile.candidate.name, markdown)
