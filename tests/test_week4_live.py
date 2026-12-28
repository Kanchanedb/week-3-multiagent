"""Local production graph checks for name-only discovery and private live diagnostics."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from benchmarks.week4.__main__ import dataset
from benchmarks.week4.live import main, measure
from marketlens.models import ResearchRequest
from marketlens.retrieval import capture
from marketlens.search import comparison_lead, screened_source
from marketlens.target import profile_topics
from marketlens.trajectory import Trajectory


def row(host, title, text):
    return {"title": title, "url": f"https://{host}.test/profile", "content": text}


def source(item):
    return screened_source(item, "discovery", "")


class LiveCaseTests(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())) / "case"
        self.enterContext(patch.dict("os.environ", {"TAVILY_API_KEY": "offline-only"}, clear=True))
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value={}))
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("offline")))
        self.enterContext(patch("httpx.HTTPTransport.handle_request", side_effect=AssertionError("offline")))
        self.search = self.enterContext(
            patch("marketlens.search.TavilyClient.search", side_effect=self.lookup)
        )
        self.profiles = [
            row(
                "directory",
                "Northgate",
                "# Northgate\n## Company details\n## Products and services\n- Business areas: Endpoint Security, Cloud Security",
            ),
            row(
                "overview",
                "Northgate.com overview",
                "Northgate.com provides cybersecurity solutions, including endpoint security, identity management, and cloud storage.",
            ),
        ]
        self.lists = [
            row(
                "trade",
                "Northgate competitors",
                "Aster\n\nAster is a technology company.\n### Dewpoint\nDewpoint sells hardware.",
            ),
            row(
                "review",
                "Northgate alternatives",
                "- Aster Limited (AST): A technology company with offices in Europe.",
            ),
        ]
        self.pair = [
            row("tech", "Northgate vs Aster", "Aster provides endpoint security for enterprises."),
            row("journal", "Aster vs Northgate", "Aster offers endpoint security to global teams."),
        ]

    def lookup(self, query, **kwargs):
        pages = []
        if "company overview" in query:
            pages = self.profiles
        elif "alternatives to" in query:
            pages = self.lists
        elif '"Northgate" vs "Aster"' in query and "endpoint security" in query.lower():
            pages = self.pair
        return {"results": pages, "usage": {"credits": 1}}

    def run_case(self):
        row = {
            "id": "W4-13",
            "request": {"company": "Northgate", "max_depth": "tavily"},
            "provider": "tavily",
            "limit": 8,
        }
        return measure(row, "fixture", self.folder)

    def read(self, name):
        return json.loads((self.folder / name).read_text())

    def test_pair_is_just_a_query_and_each_decision_can_be_audited(self):
        result = self.run_case()
        self.assertEqual(result["candidates"], ["Aster"], result)
        self.assertEqual(result["category"].lower(), "endpoint security")
        self.assertLessEqual(result["searches"], 8)
        self.assertEqual(result["searches"], result["search_receipts"])
        self.assertEqual(result["model_calls"], 0)
        self.assertEqual(result["cache_hits"], 0)
        trace = self.read("trace.json")
        self.assertNotIn("https://", json.dumps(trace))
        self.assertNotIn("cybersecurity solutions", json.dumps(trace))
        self.assertNotIn("offline-only", json.dumps(trace))
        evidence = self.read("evidence.json")
        self.assertTrue(evidence)
        self.assertEqual(self.folder.stat().st_mode & 0o777, 0o700)
        for path in self.folder.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        lookups = [e["details"] for e in trace["events"] if e["kind"] == "retrieval"]
        self.assertEqual(set(evidence), {p for d in lookups for p in d["passage_ids"]})
        self.assertEqual(sum('"Northgate" vs "Aster"' in d["query"] for d in lookups), 1)
        detail = next(e["details"] for e in trace["events"] if e["name"] == "discover")
        self.assertEqual(detail["pair_check"]["name"], "Aster")
        self.assertEqual(len(detail["category_source_ids"]), 2)
        decisions = {d["name"]: d for d in detail["candidate_decisions"]}
        self.assertEqual(decisions["Aster"]["decision"], "Selected")
        self.assertIn("shared task", decisions["Dewpoint"]["reason"])
        self.assertTrue(decisions["Dewpoint"]["source_ids"])
        self.assertEqual(len(self.read("briefing.json")["profiles"]), 1)
        self.assertIn("Cloud Security. Research it separately", json.dumps(self.read("briefing.json")))

    def test_one_overlap_can_guide_a_query_between_two_supported_business_lines(self):
        self.profiles[1]["content"] = (
            "Northgate provides security solutions, including endpoint security, cloud security, and identity management."
        )
        self.lists[1]["content"] += "\n- Another provider of endpoint security."
        self.lists[0]["content"] += "\nNorthgate (NASDAQ: NGT)."
        result = self.run_case()
        self.assertEqual(result["candidates"], ["Aster"], result)
        details = next(e["details"] for e in self.read("trace.json")["events"] if e["name"] == "discover")
        self.assertEqual(set(details["competing_categories"]), {"Endpoint Security", "Cloud Security"})
        self.assertEqual(details["pair_check"]["topic"].lower(), "endpoint security")
        symbol = next(x for x in details["candidate_decisions"] if x["name"] == "NGT")
        self.assertEqual(symbol["decision"], "Rejected")
        self.assertIn("issuer alias", symbol["reason"])

    def competing_lines(self):
        self.profiles[1]["content"] = (
            "Northgate provides security solutions, including endpoint security, cloud security, and identity management."
        )
        self.lists[0]["content"] += "\nMarket focus includes cloud security."
        self.lists[1]["content"] += "\nMarket focus includes endpoint security."
        self.lists.append(
            row("guide", "Northgate competitors", "Aster and other firms. A guide to endpoint security.")
        )

    def test_stronger_topic_can_guide_one_query_without_changing_budget(self):
        self.competing_lines()
        result = self.run_case()
        self.assertEqual(result["candidates"], ["Aster"], result)
        self.assertLessEqual(result["searches"], 8)
        self.assertEqual(result["model_calls"], 0)
        details = next(e["details"] for e in self.read("trace.json")["events"] if e["name"] == "discover")
        self.assertEqual(details["comparison_topic_counts"], {"Endpoint Security": 2, "Cloud Security": 1})
        self.assertEqual(details["pair_check"]["topic"], "Endpoint Security")
        self.assertEqual(sum(' vs "Aster"' in c.kwargs["query"] for c in self.search.call_args_list), 1)

    def test_more_mentions_without_comparison_evidence_cannot_qualify_a_rival(self):
        self.competing_lines()
        self.pair.clear()
        result = self.run_case()
        self.assertTrue(any(' vs "Aster"' in c.kwargs["query"] for c in self.search.call_args_list))
        self.assertFalse(result["candidates"] or result["category"])

    def test_syndication_cannot_break_a_category_tie(self):
        self.competing_lines()
        self.lists[2]["content"] = self.lists[1]["content"]
        result = self.run_case()
        self.assertFalse(result["candidates"] or result["category"])
        self.assertFalse(any(' vs "Aster"' in c.kwargs["query"] for c in self.search.call_args_list))

    def test_unrelated_tied_categories_still_require_evidence(self):
        self.profiles[1]["content"] = (
            "Northgate provides security solutions, including endpoint security, cloud security, and identity management."
        )
        self.lists[1]["content"] += "\n- Another provider of endpoint security and cloud security."
        result = self.run_case()
        self.assertFalse(result["candidates"] or result["category"])
        self.assertFalse(any(' vs "Aster"' in c.kwargs["query"] for c in self.search.call_args_list))

    def test_a_list_mention_alone_does_not_make_a_competitor(self):
        self.pair.clear()
        result = self.run_case()
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["outcome"], "partial", result)
        self.assertTrue(self.read("evidence.json"))
        self.assertTrue(self.read("trace.json")["events"])

    def test_failed_request_keeps_trace_without_briefing(self):
        self.profiles.clear()
        self.lists.clear()
        result = self.run_case()
        self.assertEqual(result["outcome"], "no_evidence")
        self.assertFalse((self.folder / "briefing.json").exists())
        self.assertEqual(self.read("trace.json")["status"], "failed")
        self.assertEqual(self.read("evidence.json"), {})

    def test_copies_and_target_aliases_are_not_pair_leads(self):
        req = ResearchRequest(company="Northgate")
        copies = [source(self.lists[0]), source(self.lists[0] | {"url": "https://syndication.test/copy"})]
        self.assertIsNone(comparison_lead(req, copies))
        aliases = [
            source(
                row(
                    host,
                    "Northgate alternatives",
                    f"Northgate (NYSE: NGT)\n### NGT\nNGT provides services to {host}.",
                )
            )
            for host in ["trade", "guide"]
        ]
        self.assertIsNone(comparison_lead(req, aliases))

    def test_profile_needs_the_right_seller_and_positive_attribution(self):
        for body in [
            "# Rival\nNorthgate\nBusiness areas: Endpoint Security",
            "# Northgate\n## Rival\nBusiness areas: Endpoint Security",
            "Rival provides security solutions, including endpoint security.",
            "Northgate no longer provides software, including endpoint security.",
            "Northgate provides services for customers, including endpoint security.",
        ]:
            self.assertEqual(profile_topics("Northgate", source(row("directory", "Northgate", body))), [])
        self.assertFalse(
            profile_topics("Northgate", source(self.profiles[0] | {"title": "Northgate competitors"}))
        )

    def test_ordinary_traces_do_not_retain_excerpts(self):
        with Trajectory() as trace:
            capture({}, "Northgate", [source(self.profiles[0])])
        self.assertEqual(trace.evidence_snapshot(), {})

    def test_live_requires_valid_distinct_explicit_cases(self):
        with patch("sys.stderr"):
            for args in [[], ["W4-13"], ["--live", "W4-13", "W4-13"], ["--live", "W4-13", "bad"]]:
                with patch("sys.argv", ["live", *args]), self.assertRaises(SystemExit):
                    main()
        self.search.assert_not_called()
        data, _ = dataset(True)
        chosen = [r for r in data["cases"] if r["id"] in {"W4-13", "W4-16"}]
        self.assertEqual(len(chosen), 2)
        for case in chosen:
            self.assertEqual(
                (case["provider"], case["limit"], case["request"]["max_depth"]), ("tavily", 8, "tavily")
            )
