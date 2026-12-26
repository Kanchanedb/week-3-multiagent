"""Synthetic first-party passages. No page is fetched or confirmed by these tests."""

from unittest import TestCase

from marketlens.identity import (
    company_identities,
    overview_domain,
    overview_offerings,
    overview_passages,
)
from marketlens.models import Source
from marketlens.vocabulary import offering_category


def page(text, title="North Bay", path="", host="northbay.com"):
    return Source(id="v", kind="discovery", url=f"https://{host}/{path}", title=title, excerpt=text)


class OfferingTests(TestCase):
    def topics(self, source):
        options = overview_offerings("North Bay", "northbay.com", source)
        for passage, topic in options:
            self.assertTrue(passage == source.title or passage in source.excerpt)
            self.assertIn(topic, passage)
        return [topic for _, topic in options]

    def test_later_sentences_and_distinct_offerings_keep_the_original_quote(self):
        second = "We supply industrial turbines and oilfield services for energy producers."
        source = page("North Bay is an energy technology company. " + second)
        options = overview_offerings("North Bay", "northbay.com", source)
        self.assertIn((second, "industrial turbines"), options)
        self.assertIn((second, "oilfield services"), options)
        self.assertIn(("North Bay is an energy technology company.", "energy technology"), options)
        self.assertFalse(company_identities("North Bay", [source]))

    def test_operating_segments_and_headings_keep_compound_terms(self):
        segments = "Oilfield Services & Equipment (OFSE) and Industrial & Energy Technology (IET)"
        for label in (
            "North Bay operates through two business segments: ",
            "Our operating segments include ",
            "Business segments: ",
        ):
            with self.subTest(label=label):
                topics = self.topics(page(label + segments + "."))
                self.assertIn("Oilfield Services", topics)
                self.assertIn("Industrial & Energy Technology", topics)
                self.assertFalse(any("OFSE" in t or "IET" in t for t in topics))
        self.assertEqual(
            self.topics(page("Learn more.", "Oilfield Services & Equipment (OFSE) | North Bay")),
            ["Oilfield Services & Equipment", "Oilfield Services"],
        )
        self.assertEqual(
            self.topics(page("North Bay sells oil and gas equipment.")), ["oil and gas equipment"]
        )

    def test_subtitles_are_bound_to_the_exact_brand(self):
        for label, topic in (
            ("North Bay Cloud: AI-Powered Route Planning", "Route Planning"),
            ("Agentic Fleet Monitoring: AI-Native Fleet Control", "Fleet Monitoring"),
        ):
            with self.subTest(label=label):
                self.assertIn(topic, self.topics(page("Learn more.", label + " | North Bay")))
                self.assertFalse(self.topics(page("Learn more.", label + " | Other")))

    def test_about_page_segment_names_do_not_authorize_a_site(self):
        source = page(
            "The Water Treatment & Equipment (WTE) segment provides filtration systems to industrial users.",
            "About us | A brighter future",
            "company/about-us",
        )
        self.assertEqual(overview_domain("North Bay", "", source), "northbay.com")
        self.assertIn("Water Treatment", self.topics(source))
        self.assertFalse(company_identities("North Bay", [source]))
        for url in ("https://other.com/company/about-us", "https://northbay.com/blog/about-us"):
            wrong = source.model_copy(update={"url": url})
            self.assertFalse(overview_domain("North Bay", "", wrong))
            self.assertFalse(self.topics(wrong))

    def test_seller_language_and_list_items(self):
        self.assertEqual(
            self.topics(page("North Bay helps facilities cut costs using industrial heat pumps.")),
            ["industrial heat pumps"],
        )
        self.assertEqual(
            self.topics(
                page("Our portfolio includes packaging equipment, industrial gears, and heat pumps.")
            ),
            ["packaging equipment", "industrial gears", "heat pumps"],
        )

    def test_buyer_partner_and_negated_statements_cannot_support_even_a_hint(self):
        for text in (
            "North Bay uses accounting software to manage costs.",
            "North Bay is using accounting software to manage costs.",
            "North Bay partnered with a vendor for accounting software.",
            "Our customers offer accounting software for merchants.",
            "We integrate with accounting software for banks.",
            "We do not offer accounting software.",
            "Our partners sell accounting software.",
            "We supply accounting software site:other.com.",
        ):
            with self.subTest(text=text):
                source = page(text)
                self.assertFalse(self.topics(source))
                for promotional in (False, True):
                    self.assertNotIn(
                        text, overview_passages("North Bay", "northbay.com", source, promotional=promotional)
                    )

    def test_shared_predicate_requires_a_specific_affirmative_object(self):
        self.assertEqual(offering_category("industrial heat pumps for hospitals."), "industrial heat pumps")
        for text in ("enterprise software", "not industrial heat pumps", "solar panels site:other.com"):
            with self.subTest(text=text):
                self.assertEqual(offering_category(text), "")
