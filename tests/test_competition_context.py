"""Synthetic head-to-head titles must not override what the comparison says."""

from unittest import TestCase

from marketlens.discovery import DiscoveryPlan, Proposal
from marketlens.models import ResearchRequest, Source
from marketlens.search import _match, _rank, disqualified_context, valid_rival_name


def comparison(text, title="Northwind vs BlueSky"):
    return Source(id="c", kind="discovery", url="https://guide.test/pair", title=title, excerpt=text)


class CompetitionContextTests(TestCase):
    request = ResearchRequest(company="Northwind", industry="endpoint protection")

    def test_buyer_integration_and_partner_roles_are_not_competitors(self):
        for text in (
            "BlueSky integrates with Northwind for endpoint protection.",
            "BlueSky connects to Northwind for endpoint protection.",
            "Northwind works with BlueSky for endpoint protection.",
            "BlueSky uses Northwind for endpoint protection.",
            "BlueSky is a customer of Northwind for endpoint protection.",
            "Northwind is a client of BlueSky for endpoint protection.",
            "BlueSky and Northwind partner on endpoint protection.",
            "Northwind and BlueSky are strategic partners in endpoint protection.",
            "BlueSky is an integration partner for endpoint protection.",
        ):
            with self.subTest(text=text):
                self.assertTrue(disqualified_context("BlueSky", text))
                self.assertFalse(_rank(self.request, [comparison(text)]))
        self.assertFalse(_rank(self.request, [comparison("Northwind uses BlueSky for endpoint protection.")]))

    def test_negated_and_joint_statements_cannot_support_a_model_proposal(self):
        plan = DiscoveryPlan(
            topics=[],
            proposals=[
                Proposal(
                    name="BlueSky",
                    relationship="direct",
                    task_terms=["endpoint protection"],
                    source_ids=["c"],
                )
            ],
        )
        for text in (
            "BlueSky lacks endpoint protection.",
            "BlueSky offers no endpoint protection.",
            "BlueSky: endpoint protection is not supported.",
            "BlueSky can’t support endpoint protection.",
            "BlueSky is no longer a competitor for endpoint protection.",
            "BlueSky and Northwind do not compete in endpoint protection.",
            "Northwind and BlueSky are not rivals in endpoint protection.",
            "BlueSky and Northwind do not offer endpoint protection.",
            "Neither Northwind nor BlueSky provides endpoint protection.",
            "Both companies lack endpoint protection.",
            "BlueSky offers antivirus software without endpoint protection.",
        ):
            with self.subTest(text=text):
                self.assertFalse(_rank(self.request, [comparison(text)], plan))

    def test_preserve_positive_seller_claims_and_scoped_task_checks(self):
        for text in (
            "BlueSky and Northwind both provide endpoint protection.",
            "BlueSky offers endpoint protection without time tracking.",
            "BlueSky provides endpoint protection and integrates with ticketing tools.",
            "BlueSky uses machine learning to provide endpoint protection.",
            "Enterprise buyers use BlueSky for endpoint protection.",
            "BlueSky is a customer service platform for endpoint protection.",
            "BlueSky integrates with Northwind. BlueSky also provides endpoint protection.",
        ):
            with self.subTest(text=text):
                self.assertEqual([p.name for p in _rank(self.request, [comparison(text)])], ["BlueSky"])
        task = self.request.model_copy(update={"industry": "threat detection"})
        valid = comparison("BlueSky supplies threat detection software.")
        denied = comparison("BlueSky lacks threat detection software.")
        self.assertIsNotNone(_match(task, "BlueSky", valid, "other"))
        self.assertIsNone(_match(task, "BlueSky", denied, "other"))

    def test_distinct_products_survive_but_the_target_and_its_branded_extensions_do_not(self):
        for name, target in (
            ("CrowdStrike Falcon", "CrowdStrike"),
            ("Genesys Cloud", "Genesys, Inc."),
            ("Genesys", "Genesys Cloud"),
            ("EnterpriseDB", "EDB"),
            ("Northwind Inc.", "Northwind"),
            ("Pricing", "Northwind"),
            ("Software", "Northwind"),
        ):
            with self.subTest(name=name):
                self.assertFalse(valid_rival_name(name, target))
        for name, target in (
            ("Jira Service Management", "Jira"),
            ("Amazon Redshift", "Amazon Aurora"),
            ("Northwind", "North"),
            ("BlueSky", "Northwind"),
        ):
            with self.subTest(name=name):
                self.assertTrue(valid_rival_name(name, target))
        page = comparison("Northwind One offers endpoint protection.", "Northwind vs Northwind One")
        self.assertFalse(_rank(self.request, [page]))
