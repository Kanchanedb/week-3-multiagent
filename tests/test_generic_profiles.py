"""Synthetic company profiles. Domains and descriptions are test data only."""

from unittest import TestCase

from marketlens.discovery import DiscoveryPlan, validate_plan
from marketlens.identity import brand_host, company_identities, company_overviews, compatible_domains
from marketlens.models import Candidate, ResearchRequest, Source
from marketlens.search import TavilyResearch
from marketlens.target import AmbiguousCompany, resolve_target
from marketlens.vocabulary import infer_category, matches_task, task_phrase, title_category


def page(ref, host, text, path="products", title="Bowline"):
    return Source(id=ref, url=f"https://{host}/{path}", title=title, excerpt=text, kind="discovery")


class GenericProfileTests(TestCase):
    def setUp(self):
        self.provider = TavilyResearch("offline-only")
        self.addCleanup(self.provider.close)
        self.request = ResearchRequest(company="Bowline")
        self.company = Candidate(name="Bowline", reason="Synthetic target")

    def test_company_screening_and_category_extraction_agree_across_sectors(self):
        for phrase, category in (
            ("supplies drilling equipment", "drilling equipment"),
            ("operates passenger ferries", "passenger ferries"),
            ("produces food packaging", "food packaging"),
            ("distributes medical devices", "medical devices"),
            ("repairs commercial ships", "commercial ships"),
            ("is a supplier of industrial pumps", "industrial pumps"),
            ("is an energy technology company", "energy technology"),
            ("manufactures solar panels and commercial batteries", "solar panels"),
            ("provides oil and gas equipment", "oil and gas equipment"),
            ("designs food & beverage machinery", "food & beverage machinery"),
        ):
            with self.subTest(phrase=phrase):
                line = f"Bowline {phrase} for commercial buyers."
                (overview,) = company_overviews("Bowline", [page("f", "bowline.com", line)])
                self.assertEqual(overview.description, line)
                self.assertEqual(infer_category("Bowline", overview.description), category)
                self.assertIn(category, line)

    def test_coordinated_terms_keep_the_source_spelling_and_require_both_parts(self):
        title = "Oil & Gas Equipment | Bowline"
        self.assertEqual(title_category("Bowline", title), "Oil & Gas Equipment")
        self.assertEqual(
            title_category("Bowline", "Bowline | Energy Technology Company"), "Energy Technology"
        )
        self.assertEqual(task_phrase("oil and gas equipment", title), "Oil & Gas Equipment")
        self.assertEqual(
            matches_task("oil & gas equipment", "New oil and gas equipment"), "oil and gas equipment"
        )
        for line in (
            "Bowline supplies gas equipment.",
            "Bowline sells oil filters and gas equipment.",
            "Bowline no longer produces oil & gas equipment.",
            "Oil and gas equipment is unavailable.",
        ):
            with self.subTest(line=line):
                self.assertEqual(task_phrase("oil and gas equipment", line), "")

    def test_operator_safety_and_model_topic_rules_are_unchanged(self):
        for topic in (
            "business and services",
            "oil && gas",
            "oil & site:bad.test",
            "oil AND gas",
            "oil OR gas",
        ):
            with self.subTest(topic=topic):
                self.assertEqual(infer_category("Bowline", f"Bowline offers {topic}."), "")
        plan = DiscoveryPlan(proposals=[], topics=["oil & gas equipment", "oil and gas equipment"])
        self.assertEqual(validate_plan(plan, self.request, []).topics, ["oil and gas equipment"])

    def test_hint_can_select_only_the_literal_offering_in_the_vendor_description(self):
        overview = page("f", "bowline.com", "Bowline helps suppliers ship Oil & Gas Equipment safely.")
        result = resolve_target(
            self.provider, self.request, self.company, [overview], ("car insurance", "oil and gas equipment")
        )
        self.assertEqual(result.category, "Oil & Gas Equipment")
        self.assertIn(result.category, result.description)
        self.assertEqual(result.company.source_ids, ["f"])
        self.assertFalse(result.company.domain)

    def test_brand_hosts_and_syndicated_copies_are_not_outside_votes(self):
        self.assertTrue(brand_host("Café Maritime, Inc.", "cafe-maritime.co.uk"))
        self.assertFalse(brand_host("Café Maritime", "maritime-review.co.uk"))
        vendor = page("v", "news.bowline.co.uk", "Bowline supplies industrial gears to builders.", "blog")
        reprint = page("c", "syndicated.test", vendor.excerpt)
        guide = page("g", "guide.test", "Bowline produces industrial gears for mining.")
        trade = page("t", "trade.test", "Bowline manufactures industrial gears for ships.")
        for pages in ([guide, vendor], [vendor, reprint, guide], [guide, reprint, vendor]):
            self.assertFalse(resolve_target(self.provider, self.request, self.company, pages).category)
        result = resolve_target(self.provider, self.request, self.company, [guide, vendor, reprint, trade])
        self.assertEqual(result.category, "industrial gears")
        self.assertCountEqual(result.company.source_ids, ["g", "t"])
        self.assertFalse(result.company.domain)

    def test_nested_topic_does_not_cancel_two_agreeing_descriptions(self):
        pages = [
            page("one", "one.test", "Bowline offers industrial cleaning equipment for factories."),
            page("two", "two.test", "Bowline provides industrial cleaning equipment in Spain."),
        ]
        result = resolve_target(self.provider, self.request, self.company, pages, ("industrial cleaning",))
        self.assertEqual(result.category, "industrial cleaning equipment")
        self.assertCountEqual(result.company.source_ids, ["one", "two"])
        for item in pages:
            item.excerpt += " Bowline offers airport taxi services for passengers."
        self.assertFalse(resolve_target(self.provider, self.request, self.company, pages).category)

    def test_conflicting_directory_name_can_have_a_distinct_verified_business(self):
        pages = [
            page("p", "linear.com", "Linear manufactures industrial gears for factories.", title="Linear"),
            page("a", "linear.com", "Linear opened in 1998.", "about", "About Linear"),
        ]
        (match,) = company_identities("Linear", pages)
        self.assertEqual((match.domain, match.source_ids), ("linear.com", ["p", "a"]))
        original = Candidate(name="Linear", domain="linear.app", reason="Directory hint")
        for industry in ("", "project management software"):
            with self.subTest(industry=industry), self.assertRaises(AmbiguousCompany):
                resolve_target(
                    self.provider,
                    ResearchRequest(company="Linear", industry=industry),
                    original,
                    pages,
                    ("industrial gears",),
                )
        req = ResearchRequest(company="Linear", industry="industrial gears")
        target = resolve_target(self.provider, req, original, pages)
        self.assertEqual(target.company.domain, "linear.com")
        self.assertEqual(target.company.domain_source_ids, ["p", "a"])
        self.assertEqual(target.description, pages[0].excerpt)

    def test_a_directory_subdomain_and_parent_are_compatible_but_lookalikes_are_not(self):
        for host in ("vendor.com", "WWW.vendor.com", "docs.vendor.com"):
            self.assertTrue(compatible_domains(host, "vendor.com"))
            self.assertTrue(compatible_domains("vendor.com", host))
        for host in ("", "myvendor.com", "vendor.com.bad.net", "vendor.io"):
            self.assertFalse(compatible_domains("vendor.com", host))
