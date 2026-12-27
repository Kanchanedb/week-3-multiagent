"""Regression cases for the two wasted discovery and follow-up patterns. No live calls."""

import json
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch

import httpx

from benchmarks.retrieval import DAY, SCOPE, SUBJECT, evaluate, page
from marketlens.autonomous import DISCOVER, DeepSession, Job
from marketlens.evidence import EvidenceIndex, identity
from marketlens.replay import ScriptedModel
from marketlens.retrieval_plan import Need, redundant
from marketlens.routing import price_conflict_ids
from marketlens.search import ExaResearch
from marketlens.trajectory import Trajectory
from marketlens.workflow import _gap, run_research
from tests.test_exa import reply


class Requests(TestCase):
    def setUp(self):
        self.web = ExaResearch("test-credential", follow_up=True)
        self.addCleanup(self.web.close)
        self.send = self.enterContext(
            patch.object(
                httpx.HTTPTransport, "handle_request", return_value=httpx.Response(200, json={"results": []})
            )
        )

    def calls(self):
        return [json.loads(call.args[0].content) for call in self.send.call_args_list]

    def test_repeated_scope_and_close_discovery_phrases_get_different_intents(self):
        job = Job(DeepSession(self.web, ScriptedModel()), DISCOVER, SCOPE)
        search = job.search_tool("discovery")
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(
                pool.map(
                    search.invoke,
                    [
                        {
                            "query": "Asana project management software small teams Gantt charts US direct alternatives"
                        },
                        {"query": "Asana direct substitutes Gantt charts United States"},
                    ],
                )
            )
        queries = [c["query"].casefold() for c in self.calls()]
        self.assertEqual(len(queries), 2)
        self.assertEqual(sum("migration" in q for q in queries), 1)
        for q in queries:
            for term in (
                "asana",
                "project management software",
                "gantt charts",
                "united states",
                "small project teams",
            ):
                self.assertEqual(q.count(term), 1, q)
            self.assertNotIn(" us ", q)
        self.assertFalse(redundant(queries[0], [queries[1]]) and redundant(queries[1], [queries[0]]))

    def test_reversed_discovery_arrival_keeps_distinct_topics(self):
        tool = Job(DeepSession(self.web, ScriptedModel()), DISCOVER, SCOPE).search_tool("discovery")
        tool.invoke({"query": "workflow comparison"})
        tool.invoke({"query": "direct alternatives"})
        first, second = self.calls()
        self.assertIn("migration", first["query"])
        self.assertTrue(second["query"].endswith("direct alternatives"))

    def test_scope_removal_never_sanitizes_an_operator_into_a_paid_search(self):
        for query in ("Asana site:example.com", "Asana test-credential", "Gantt charts OR pricing"):
            with self.assertRaises(ValueError):
                self.web.scoped_search(SCOPE, None, "discovery", query, discovery_slot=2)
        self.send.assert_not_called()

    def test_exact_gap_uses_positioning_instead_of_a_generic_feature_retry(self):
        pages = [
            page("rate", "Asana Core USD 12 per user per month billed annually.", "pricing", path="pricing"),
            page("work", "Asana supports Gantt charts for project tracking."),
        ]
        need = _gap(SUBJECT, pages, SCOPE, DAY)
        self.assertEqual(need.field, "positioning")
        self.web.scoped_search(SCOPE, SUBJECT, "features", "help center limitations", need=need, prior=pages)
        body = self.calls()[0]
        self.assertIn("built for small project teams", body["query"])
        self.assertNotIn("limitations", body["query"])
        self.assertEqual(body["includeDomains"], ["asana.com"])

    def test_per_offer_queries_depend_on_pages_seen_and_never_copy_web_content(self):
        need = Need("pricing", "price", "unverified")
        first = page("q", "NEVER_ECHO", "pricing", path="pricing")
        self.web.follow_up(SCOPE, SUBJECT, "pricing", need=need, prior=[first])
        self.web.follow_up(SCOPE, SUBJECT, "pricing", need=need, prior=[])
        q1, q2 = self.calls()
        self.assertIn("subscription cost", q1["query"])
        self.assertIn("plan comparison", q2["query"])
        self.assertNotIn("NEVER_ECHO", str(self.calls()))
        self.assertEqual(q1["includeDomains"], ["asana.com"])
        self.assertIn("10 seats", q1["query"])

    def test_paraphrase_does_not_spend_a_slot(self):
        self.assertTrue(redundant("US annual price per seat", ["United States pricing per user annually"]))
        need = Need("features", "positioning", "unverified")
        self.web.follow_up(SCOPE, SUBJECT, "features", need=need)
        self.web.scoped_search(SCOPE, SUBJECT, "features", "different topic", need=need)
        self.assertEqual(self.web.attempts, 1)

    def test_graph_records_verified_repair_and_keeps_raw_retrieval_denominator(self):
        def response(request):
            body = json.loads(request.content)
            if body["numResults"] == 5 and "Gantt charts" in body["query"]:
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "url": f"https://{body['includeDomains'][0]}/product",
                                "title": "Features",
                                "highlights": ["Supports Gantt charts for project tracking."],
                            }
                        ]
                    },
                )
            if "customer use cases" in body["query"]:
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "url": f"https://{body['includeDomains'][0]}/product",
                                "title": "Solutions",
                                "highlights": ["Built for small project teams in the United States."],
                            }
                        ]
                    },
                )
            return reply(request)

        self.send.side_effect = response
        with Trajectory() as trace:
            brief = run_research(SCOPE, "deepagents", research=self.web, deep_model=ScriptedModel())
        snap = trace.snapshot()
        nodes = {e["name"]: e["details"] for e in snap["events"] if e["kind"] == "node"}
        self.assertTrue(brief.baseline.positioning)
        self.assertEqual(nodes["verify"]["followups"]["Asana"], {"field": "positioning", "resolved": True})
        self.assertTrue(nodes["screen"]["scores"])
        self.assertEqual(snap["retrieval"]["returned"], self.send.call_count)
        self.assertEqual(snap["retrieval"]["attempted"], self.send.call_count)
        self.assertNotIn("Built for small project teams", str(snap))


class Evidence(TestCase):
    def test_labeled_top_one_in_both_orders(self):
        result = evaluate()
        self.assertTrue(result["passed"], [r for r in result["results"] if not r["pass"]])

    def test_same_url_conflicting_rates_survive_deduplication(self):
        a = page("first", "Core USD 12 per user per month billed annually.", "pricing", path="pricing")
        copy = a.model_copy(
            update={
                "id": "repeat",
                "url": a.url + "?utm_source=x#buy",
                "excerpt": "Core  USD 12 per user per month billed annually.",
            }
        )
        b = a.model_copy(update={"id": "second", "excerpt": a.excerpt.replace("12", "19")})
        index = EvidenceIndex()
        kept = index.rank(SUBJECT, [a, copy, b], SCOPE, DAY)
        self.assertEqual(index.duplicates, 1)
        self.assertEqual(price_conflict_ids(SUBJECT, kept, SCOPE, DAY), {"first", "second"})
        self.assertNotEqual(identity(a), identity(a.model_copy(update={"url": a.url + "?region=fr"})))

    def test_shared_passage_has_one_record_and_distinct_owners_without_citation_transfer(self):
        features = page("local", "Asana supports Gantt charts for project tracking.")
        discovery = features.model_copy(update={"id": "discover", "kind": "discovery"})
        index = EvidenceIndex()
        index.seed("Asana", [discovery])
        self.assertEqual(index.rank(SUBJECT, [features], SCOPE, DAY), [features])
        self.assertEqual(index.rank(SUBJECT, [features], SCOPE, DAY), [])
        self.assertEqual(len(index.entries), 1)
        record = index.entries[identity(features)]
        self.assertEqual(len(record.owners), 2)
        index.mark_cited([features])
        self.assertEqual(record.cited_by, {"local"})
        clean = EvidenceIndex()
        clean.rank(SUBJECT, [features], SCOPE, DAY)
        self.assertEqual(clean.scores["local"] - index.scores["local"], 5)

    def test_distinct_owners_still_require_independent_eligibility(self):
        features = page("local", "Asana supports Gantt charts.")
        index = EvidenceIndex()
        index.rank(SUBJECT, [features], SCOPE, DAY)
        rival = SUBJECT.model_copy(update={"name": "Wrike", "domain": "wrike.com"})
        self.assertEqual(index.rank(rival, [features], SCOPE, DAY), [])
