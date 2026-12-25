"""Offline presentation tests. Reading and exploring a report cannot change it."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from marketlens.models import Briefing
from marketlens.report import BriefView, render_markdown
from marketlens.workspace_data import Workspace, workspace

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def saved(name: str = "asana") -> Briefing:
    return Briefing.model_validate_json((SAMPLES / f"{name}.json").read_text())


class WorkspaceTests(TestCase):
    def check_shape(self, view: BriefView, data: Workspace) -> None:
        self.assertEqual(len(data.plans), len(view.products))
        self.assertEqual(len(data.advice), len(view.brief.profiles))
        cells = [data.summary]
        for row in data.rows:
            self.assertEqual(len(row.cells), len(view.products))
            cells.extend(row.cells)
        for advice in data.advice:
            cells.extend([advice.summary, advice.why, advice.stay, advice.body, advice.criteria])
        for cell in cells:
            self.assertTrue(cell.text)
            self.assertLessEqual(set(cell.ids), view.sources.keys())
            if data.curated and cell.text != "Unverified":
                self.assertTrue(cell.ids, cell.text)

    def test_curated_rates_change_only_the_clickup_scenario(self):
        report = saved()
        original_json, original_md = report.model_dump_json(), render_markdown(report)
        view = BriefView(report)
        offer = workspace(view)
        regular = workspace(view, regular=True)
        for data in (offer, regular):
            self.check_shape(view, data)
            self.assertTrue(data.curated)
            self.assertEqual(data.plans, ("Starter", "Core", "Team", "Standard"))
            self.assertEqual(data.summary.ids, ("asana-price", "clickup-price"))
            self.assertEqual([r.key for r in data.rows], ["cost", "rate", "gantt", "bolt", "fit", "eye"])
            self.assertEqual(
                [c.text for c in data.rows[2].cells], ["Included", "Included", "Unverified", "Unverified"]
            )
            self.assertEqual(data.rows[3].cells[2].text, "Unverified")
            self.assertEqual(len({a.act for a in data.advice}), 3)
            self.assertEqual(len({a.criteria for a in data.advice}), 3)
        self.assertEqual(
            [(cell.text, cell.detail) for cell in offer.rows[0].cells],
            [
                ("$1,318.80", "Reference"),
                ("$1,080.00", "$238.80 less"),
                ("Unverified", ""),
                ("Unverified", ""),
            ],
        )
        self.assertEqual(offer.rows[0].cells[1].tone, "good")
        total = regular.rows[0].cells[1]
        self.assertEqual((total.text, total.detail, total.tone), ("$1,440.00", "$121.20 more", "bad"))
        self.assertEqual(regular.rows[1].cells[1].text, "$12.00")
        self.assertIn("$121.20 more", regular.advice[0].headline)
        self.assertIn("$238.80", offer.advice[0].headline)
        self.assertEqual(offer.advice[1:], regular.advice[1:])
        for before, after in zip(offer.rows, regular.rows, strict=True):
            self.assertEqual(before.cells[0], after.cells[0])
            self.assertEqual(before.cells[2:], after.cells[2:])
        self.assertEqual(report.model_dump_json(), original_json)
        self.assertEqual(render_markdown(report), original_md)

    def test_editorial_comparison_requires_exact_edition_and_valid_costs(self):
        changed_scope, changed_evidence, reordered, invalid, live = [saved() for _ in range(5)]
        changed_scope.request.seats = 11
        changed_evidence.sources[5].excerpt = changed_evidence.sources[5].excerpt.replace("$12", "$20")
        reordered.profiles.reverse()
        invalid.annual_costs[0].usd += 1
        live.mode = "tavily"
        for report in (changed_scope, changed_evidence, reordered, invalid, live):
            view = BriefView(report)
            data = workspace(view)
            self.assertFalse(data.curated)
            self.assertEqual(data, workspace(view, regular=True))
            self.assertFalse({"cost", "rate", "bolt", "gantt"} & {row.key for row in data.rows})
        view = BriefView(saved())
        with patch.object(view, "costs", return_value=[]):
            self.assertFalse(workspace(view).curated)

    def test_replays_and_snapshot_use_their_own_claims_and_pair_specific_trials(self):
        for name in ("asana-auto", "asana-deep-replay", "asana-tavily"):
            with self.subTest(name=name):
                report = saved(name)
                view = BriefView(report)
                data = workspace(view)
                self.check_shape(view, data)
                self.assertFalse(data.curated)
                self.assertEqual(data.summary.text, report.summary)
                self.assertEqual(data.summary.ids, tuple(report.summary_ids))
                self.assertEqual(data.scope, " · ".join(view.scope))
                self.assertEqual(data, workspace(view, regular=True))
                for i, (_, profile) in enumerate(view.products):
                    assert profile is not None
                    self.assertEqual(
                        data.rows[0].cells[i].text, profile.pricing.text if profile.pricing else "Unverified"
                    )
                    self.assertEqual(data.rows[1].cells[i].text, profile.features[0].text)
                for rival, decision in zip(report.profiles, data.advice, strict=True):
                    assert rival.advantage and rival.limitation
                    self.assertEqual(decision.summary.text, rival.candidate.reason)
                    self.assertEqual(decision.why.text, rival.advantage.text)
                    self.assertEqual(decision.stay.text, rival.limitation.text)
                    if rival.requirement and rival.requirement.status != "supported":
                        self.assertEqual(decision.act, "Verify the requirement first")
                        self.assertIn(report.request.capability, decision.body.text)
                    else:
                        self.assertEqual(decision.act, "Run a side-by-side trial")
                    self.assertIn(rival.candidate.name, decision.body.text)
                    self.assertIn(report.request.company, decision.body.text)
                    self.assertIn(rival.candidate.name, decision.criteria.text)
                    self.assertTrue(set(decision.body.ids).intersection(rival.advantage.source_ids))
                    for other in report.profiles:
                        if other is not rival:
                            self.assertNotIn(other.candidate.name, decision.body.text)
                    self.assertIn(report.action, render_markdown(report))

    def test_conflicting_offers_and_secondary_prices_have_no_plan_or_rate(self):
        report = saved("asana-auto")
        assert report.baseline and report.baseline.pricing and report.profiles[0].pricing and report.routing
        first = report.baseline.pricing.source_ids[0]
        rival = report.profiles[0].pricing.source_ids[0]
        report.routing.conflict_ids = {"ASANA": [first, rival]}
        next(
            source for source in report.sources if source.id == rival
        ).url = "https://clickup.com/blog/pricing"
        data = workspace(BriefView(report))
        self.assertEqual(data.plans[:2], ("", ""))
        for cell in data.rows[0].cells[:2]:
            self.assertEqual((cell.text, cell.ids), ("Unverified", ()))
        self.assertIn("Conflicting", data.rows[-1].cells[0].text)

    def test_legacy_and_incomplete_views_retain_the_target_column(self):
        report = saved("asana-tavily")
        report.baseline = None
        report.routing = None
        report.profiles = report.profiles[:1]
        report.profiles[0].advantage = None
        for count in (1, 0):
            report.profiles = report.profiles[:count]
            view = BriefView(report)
            data = workspace(view)
            self.check_shape(view, data)
            self.assertEqual(data.plans[0], "")
            self.assertTrue(all(row.cells[0].text == "Unverified" for row in data.rows))
            self.assertEqual(len(data.advice), count)
            if count:
                self.assertEqual(data.advice[0].why.text, "Unverified")
                self.assertEqual(data.advice[0].act, "Check the shortlist")
