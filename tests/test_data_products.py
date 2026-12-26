"""Synthetic data-platform product names and shared-host evidence."""

from unittest import TestCase

from marketlens.models import Candidate, Source
from marketlens.products import ALIAS_TARGETS, attributed, canonical_product, product_pattern


class DataProductTests(TestCase):
    def test_aliases_link_both_directions_and_cannot_create_duplicate_products(self):
        variants = {
            "EDB": (
                "EnterpriseDB",
                "Enterprise DB",
                "EDB Postgres AI",
                "EDB Postgres",
                "EDB Postgres Advanced Server",
                "EnterpriseDB Postgres",
                "EDB (EnterpriseDB)",
                "EnterpriseDB (EDB)",
            ),
            "Google BigQuery": ("Google Cloud BigQuery", "BigQuery"),
            "Amazon Redshift": ("AWS Redshift", "Redshift"),
            "Crunchy Data": ("Crunchy Bridge",),
            "Amazon Aurora": ("Amazon Aurora PostgreSQL", "Aurora PostgreSQL"),
            "Amazon RDS for PostgreSQL": (
                "RDS for PostgreSQL",
                "Amazon RDS PostgreSQL",
                "AWS RDS for Postgres",
            ),
            "Azure Database for PostgreSQL": ("Azure PostgreSQL", "Microsoft Azure Database for PostgreSQL"),
            "Google Cloud SQL": ("Cloud SQL",),
        }
        for name, aliases in variants.items():
            self.assertIn(name, ALIAS_TARGETS)
            for alias in aliases:
                with self.subTest(alias=alias):
                    self.assertEqual(canonical_product(alias.swapcase()), name)
                    self.assertTrue(product_pattern(name).fullmatch(alias))
                    self.assertTrue(product_pattern(alias).search(f"Alternatives to {name}"))

    def test_bare_technologies_are_not_vendor_names(self):
        for name in (
            "EDB",
            "Amazon RDS for PostgreSQL",
            "Amazon Aurora",
            "Azure Database for PostgreSQL",
            "Microsoft Fabric",
            "Google Cloud SQL",
        ):
            with self.subTest(name=name):
                self.assertIsNone(product_pattern(name).search("SQL PostgreSQL Postgres Fabric Aurora RDS"))
        self.assertIsNone(product_pattern("EDB").search("SomeOtherEDB system"))
        self.assertIsNone(product_pattern("Databricks").search("DatabricksX"))

    def test_generic_vendor_pages_and_sibling_products_are_not_evidence(self):
        for domain, alias, path, sibling in (
            ("aws.amazon.com", "Redshift", "redshift", "Amazon Aurora"),
            ("aws.amazon.com", "RDS for PostgreSQL", "rds/postgresql", "Aurora PostgreSQL"),
            ("aws.amazon.com", "Amazon Aurora", "rds/aurora", "AWS RDS for PostgreSQL"),
            ("cloud.google.com", "BigQuery", "bigquery", "Cloud SQL"),
            ("cloud.google.com", "Google Cloud SQL", "sql", "Google Cloud BigQuery"),
            ("microsoft.com", "Microsoft Fabric", "microsoft-fabric", "Microsoft Project"),
            (
                "azure.microsoft.com",
                "Azure Database for PostgreSQL",
                "products/postgresql",
                "Microsoft Fabric",
            ),
        ):
            with self.subTest(alias=alias):
                target = Candidate(name=alias, domain=domain, reason="Synthetic comparison")
                generic = Source(
                    id="p",
                    kind="pricing",
                    url=f"https://{domain}/pricing",
                    title="Plans",
                    excerpt="Starter USD 8 per month.",
                )
                self.assertFalse(attributed(target, generic))
                own = generic.model_copy(update={"url": f"https://{domain}/{path}/pricing"})
                self.assertTrue(attributed(target, own, own.excerpt))
                self.assertFalse(attributed(target, own.model_copy(update={"title": f"{sibling} plans"})))
                mixed = own.model_copy(update={"excerpt": f"{alias} costs USD 8. {sibling} costs USD 20."})
                self.assertTrue(attributed(target, mixed, f"{alias} costs USD 8."))
                self.assertFalse(attributed(target, mixed, f"{sibling} costs USD 20."))
                self.assertFalse(attributed(target, mixed, "Starter USD 20."))
