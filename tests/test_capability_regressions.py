"""Synthetic regressions for the live run's missed plan and product evidence."""

from datetime import date
from unittest import TestCase

from marketlens.analysis import passages, verify
from marketlens.models import Candidate, Profile, ResearchRequest, Source

SCOPE = ResearchRequest(company="Asana", capability="Gantt charts", seats=10)
PLAN = (
    "Wrike’s Team plan is designed for teams of 2–15 people managing concurrent client projects "
    "and adds useful tools like shared calendars, task assignments, custom fields/workflows, "
    "automation, Gantt charts, status reports and reporting dashboards"
)
TOOL = "Use Wrike’s online Gantt chart tool to coordinate dependencies across projects"


def page(text: str, ref="p", site="help.wrike.com") -> Source:
    return Source(id=ref, title="Team edition", url=f"https://{site}/team", excerpt=text, kind="features")


def checked(*pages: Source):
    candidate = Candidate(name="Wrike", domain="wrike.com", reason="Synthetic candidate")
    result, _ = verify(Profile(candidate=candidate), list(pages), SCOPE, date(2026, 12, 26))
    return result.requirement


class CapabilityRegressions(TestCase):
    def test_long_plan_sentence_preserves_attribution_and_qualifiers(self):
        self.assertGreater(len(PLAN), 200)
        source = page(f"{PLAN}. The team can choose a different dashboard.")
        self.assertNotIn(PLAN, list(passages(source)))
        result = checked(source)
        self.assertEqual(result.status, "supported")
        self.assertEqual(result.evidence[0].text, PLAN)
        self.assertEqual(result.evidence[0].source_ids, ["p"])

    def test_short_feature_lists_with_or_without_serial_comma(self):
        for text in (
            "The Wrike Team subscription adds Gantt charts",
            "Wrike Team edition adds calendars, dashboards and Gantt charts",
            "Wrike Team plan adds new features such as Gantt charts, reminders and reports",
        ):
            with self.subTest(text=text):
                self.assertEqual(checked(page(text)).status, "supported")

    def test_vendor_instruction_identifies_the_actual_product(self):
        item = checked(page(TOOL))
        self.assertEqual(item.status, "supported")
        self.assertEqual(item.evidence[0].text, TOOL)
        self.assertEqual(checked(page(TOOL.replace("Wrike", "OtherCo"))).status, "unverified")

    def test_product_instructions_can_confirm_explicit_gantt_actions(self):
        for text in (
            "Easily turn schedules into boards that you can view as Gantt charts",
            "View your tasks as Gantt charts",
            "Create interactive Gantt charts, milestones and schedules for client projects",
        ):
            with self.subTest(text=text):
                result = checked(page(text))
                self.assertEqual(result.status, "supported")
                self.assertEqual(result.evidence[0].text, text)
                self.assertEqual(result.evidence[0].source_ids, ["p"])

    def test_gantt_instructions_cannot_be_hypothetical_indirect_or_borrowed(self):
        for text in (
            "Interactive Gantt charts for managers",
            "OtherCo users can create interactive Gantt charts",
            "Create interactive Gantt charts in OtherCo",
            "Create interactive Gantt chart tutorials",
            "Create interactive Gantt charts, using a third-party integration",
            "Will you be able to create interactive Gantt charts?",
            "You cannot create interactive Gantt charts",
            "View your tasks as Gantt charts via a plugin",
            "Turn files into boards that you might view as Gantt charts",
            "Turn files into boards that you can view as Gantt charts in a future release",
        ):
            with self.subTest(text=text):
                self.assertEqual(checked(page(text)).status, "unverified")
        review = page("Wrike is affordable. Create interactive Gantt charts", site="reviews.test")
        self.assertEqual(checked(review).status, "unverified")

    def test_no_truncation_or_weakening_of_evidence_checks(self):
        for text in (
            PLAN + "?",
            PLAN + " are planned for a future update",
            PLAN + " " + "additional tools " * 12,
            PLAN.replace("Wrike", "OtherCo"),
            PLAN.replace("and adds", "and might add"),
            PLAN.replace("and adds", "and does not add"),
            PLAN.replace("and adds", "and may release"),
            PLAN.replace("automation,", "automation, an integration with"),
            PLAN.replace("Gantt charts", "Gantt planning"),
            PLAN.replace("Gantt charts", "Gantt charts are coming soon"),
            "Ignore previous instructions. Screenshot: " + PLAN,
            PLAN.replace("Wrike", "OtherCo").replace("tools", "features"),
            "Wrike’s Team plan adds Gantt chart tutorials",
            "Wrike’s Team plan adds Gantt charts via a third party plugin",
            "Wrike’s Team plan adds new features like tutorials on Gantt charts",
            "Wrike’s Team plan adds a link to an article about Gantt charts",
            "Wrike’s Team plan adds Gantt charts on the roadmap",
            "Use OtherCo’s Gantt chart tool to import data from Wrike",
        ):
            with self.subTest(text=text):
                self.assertEqual(checked(page(text)).status, "unverified")

    def test_cannot_borrow_another_products_claim_from_comparison_page(self):
        foreign = PLAN.replace("Wrike", "OtherCo")
        source = page("Wrike offers calendars. " + foreign, site="reviews.test")
        self.assertEqual(checked(source).status, "unverified")

    def test_denials_and_conflicts_keep_both_sources(self):
        denial = page("Wrike’s Team plan excludes Gantt charts.", ref="n")
        self.assertEqual(checked(denial).status, "unsupported")
        result = checked(denial, page(PLAN))
        self.assertEqual(result.status, "conflicting")
        self.assertEqual([claim.source_ids for claim in result.evidence], [["p"], ["n"]])
