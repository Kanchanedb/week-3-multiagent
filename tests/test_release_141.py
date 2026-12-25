"""Regression cases for evidence, ordering and blind review in V1.4.1."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from pydantic import ValidationError

from benchmarks.cases import cases, synthetic
from benchmarks.evaluate import replay, score
from benchmarks.review import Packet, blind_packet, run_packet
from marketlens.analysis import extract
from marketlens.models import AnnualCost
from marketlens.pricing import check_annual_costs
from marketlens.report import BriefView, render_markdown
from marketlens.search import _rank
from marketlens.workflow import load_sample
from marketlens.workspace import Reader


class CuratedTests(TestCase):
    def test_analyst_interpretation_is_separate_from_coverage(self):
        b = load_sample()
        self.assertNotIn("unlimited gantt", b.model_dump_json().lower())
        for p in [b.baseline, *b.profiles]:
            self.assertIsNone(p.positioning)
            self.assertTrue(p.analyst_fit.source_ids)
        for text in (render_markdown(b), Reader(BriefView(b)).render("Curated")):
            for phrase in ("Positioning 0/4", "Analyst interpretation", "Required feature supported 2/4"):
                self.assertIn(phrase, text)
        b.baseline.analyst_fit.source_ids = ["unknown"]
        with self.assertRaises(ValidationError):
            type(b).model_validate_json(b.model_dump_json())

    def test_unverified_plans_have_no_comparative_totals(self):
        b = load_sample()
        self.assertEqual({c.name for c in b.annual_costs}, {"Asana", "ClickUp"})
        for p in b.profiles[1:]:
            self.assertEqual(p.requirement.status, "unverified")
            self.assertFalse(p.terms.capability)
            self.assertNotIn("saves", p.advantage.text)
        b.annual_costs.append(AnnualCost(name="Wrike", usd=1200, source_id="wrike-price"))
        with self.assertRaises(ValueError):
            check_annual_costs(b)

    def test_plan_claim_needs_positive_proof_from_the_same_offer(self):
        for error in ("other", "removed", "negative"):
            b = load_sample()
            source = next(s for s in b.sources if s.id == "clickup-price")
            if error == "other":
                b.profiles[0].requirement.evidence[0].source_ids = ["asana-price"]
            if error == "removed":
                source.excerpt = source.excerpt.replace("Gantt charts", "scheduling")
            if error == "negative":
                source.excerpt += " Core does not support Gantt charts."
            with self.assertRaises(ValueError):
                check_annual_costs(b)

    def test_event_details_instead_of_release_indexes(self):
        b = load_sample()
        pages = {s.id: s for s in b.sources}
        for p in [b.baseline, *b.profiles]:
            source = pages[p.news[0].source_ids[0]]
            actual = extract(p.candidate, [source], b.request, b.as_of)
            self.assertEqual(actual.news[0].text, source.excerpt.rstrip("."))
            self.assertEqual(actual.news[0].source_ids, [source.id])
        for excerpt in (
            "",
            "Asana may release new dashboards.",
            "An unrelated release describes scheduling for small teams.",
            "OtherCo announced a launch for release managers.",
            "Asana announced no changes to the plan.",
        ):
            page = pages["asana-release"].model_copy(update={"excerpt": excerpt})
            self.assertFalse(extract(b.baseline.candidate, [page], b.request, b.as_of).news)

    def test_news_keeps_the_specific_headline_and_handles_dated_indexes(self):
        b = load_sample()
        source = next(s for s in b.sources if s.id == "asana-release")
        title = "Asana launches dashboards for teams"
        page = source.model_copy(update={"title": title})

        def news():
            return extract(b.baseline.candidate, [page], b.request, b.as_of).news

        self.assertEqual(news()[0].text, title)
        for label in ("Asana · May release notes", "Asana · What’s new"):
            page.title = label
            self.assertEqual(news()[0].text, page.excerpt.rstrip("."))
        page.title = "Asana may launch dashboards"
        self.assertFalse(news())


class StrongerEvaluationTests(TestCase):
    def test_ranking_stable_against_source_and_mention_order(self):
        for company in ("Airbnb", "Shopify"):
            case = synthetic(company)
            pages = [s for s in reversed(case.sources) if s.kind == "discovery"]
            for page in pages:
                page.excerpt = ". ".join(reversed(page.excerpt.rstrip(".").split(". "))) + "."
            self.assertEqual(tuple(c.name for c in _rank(case.request, pages)), case.ordered_rivals)

    def test_correct_set_in_wrong_order_loses_position_credit(self):
        case = synthetic("Airbnb")
        b = replay(case, "auto")
        b.profiles.reverse()
        result = score(case, "auto", b)
        self.assertIn("Incorrect rank order", result["issues"])
        self.assertEqual(result["counts"]["ranks_correct"], 1)
        self.assertEqual(result["counts"]["rivals_found"], 3)

    def test_headline_and_excerpt_fragment_fail_event_scoring(self):
        case = synthetic("Shopify")
        b = replay(case, "auto")
        for text in ("Shopify · Release notes", "Shopify introduces stock alerts"):
            b.baseline.news[0].text = text
            self.assertEqual(score(case, "auto", b)["counts"]["events_found"], 1)

    def test_blind_packets_match_original_evidence_and_are_offline(self):
        for case in cases():
            with self.subTest(company=case.request.company):
                packet = blind_packet(case.request, case.as_of, case.provenance, case.sources)
                path = (
                    Path(__file__).resolve().parents[1] / "review" / (case.request.company.lower() + ".json")
                )
                self.assertEqual(packet, Packet.model_validate_json(path.read_bytes()))
                self.assertEqual(set(packet.model_dump()), {"provenance", "as_of", "request", "sources"})
                self.assertTrue(all(s.id.startswith("E") and s.id[1:].isdigit() for s in packet.sources))
                with (
                    patch(
                        "marketlens.workflow.dotenv_values", side_effect=AssertionError("credential access")
                    ),
                    patch(
                        "marketlens.workflow.TavilyResearch", side_effect=AssertionError("provider access")
                    ),
                ):
                    b = run_packet(packet)
                self.assertTrue(b.usage.simulated)
                self.assertEqual(b.usage.model_calls, 0)
                self.assertCountEqual(
                    [p.candidate.name for p in b.profiles], set(case.labels) - {case.request.company}
                )

    def test_blind_inputs_reject_answers_extra_discovery_and_spend(self):
        c = synthetic("Shopify")
        packet = blind_packet(c.request, c.as_of, c.provenance, c.sources).model_dump()
        for change in (
            {"answers": []},
            {"request": c.request},
            {"sources": packet["sources"] * 2},
            {"sources": [s for s in packet["sources"] if s["kind"] != "discovery"]},
        ):
            with self.assertRaises(ValidationError):
                Packet.model_validate(packet | change)
