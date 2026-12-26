"""Synthetic vendor and buyer sentences, with no external requests."""

from unittest import TestCase

from marketlens.vocabulary import infer_category, matches_task


class VocabularyTests(TestCase):
    def test_extracts_the_offering_before_qualifiers(self):
        for name, description, phrase in (
            (
                "Northwind",
                "Northwind builds podcast editing software for enterprise customers.",
                "podcast editing software",
            ),
            (
                "Acme",
                "Acme manufactures industrial heat pumps for commercial buildings.",
                "industrial heat pumps",
            ),
            ("Northwind, Inc.", "Northwind makes solar panels with recycled glass.", "solar panels"),
            ("Northwind", "Northwind, Inc. makes solar panels for homes.", "solar panels"),
            (
                "A+B Ltd.",
                "A+B Limited is a leading provider of crop yield forecasts.",
                "crop yield forecasts",
            ),
            (
                "West Lab",
                "West Lab is a software company that provides a platform for monitoring air quality.",
                "monitoring air quality",
            ),
            ("Acme", "Acme offers an AI-powered platform for editing podcasts.", "editing podcasts"),
            (
                "Acme",
                "We specialize in automated warehouse picking systems for retailers.",
                "automated warehouse picking systems",
            ),
            ("Acme", "We help small businesses manage inventory across locations.", "manage inventory"),
            ("Acme", "Our platform helps teams to plan deliveries in cities.", "plan deliveries"),
            (
                "Acme",
                "Our carbon accounting software helps businesses measure emissions.",
                "carbon accounting software",
            ),
        ):
            with self.subTest(description=description):
                self.assertEqual(infer_category(name, description), phrase)
                self.assertIn(phrase, description)

    def test_rejects_uncertain_or_unsafe_topics(self):
        for description in (
            "Another company builds industrial heat pumps.",
            "Northwinders build industrial heat pumps.",
            "Northwind does not sell industrial heat pumps.",
            "Northwind is a leading enterprise software provider.",
            "We offer useful tools for everyone.",
            "We offer a software platform for small businesses.",
            "Northwind is the future of work.",
            "Northwind makes furniture.",
            "Northwind builds one two three four five six seven eight nine.",
            "Northwind builds software site:example.com.",
            "Northwind builds software at example.com.",
            "Northwind offers api keys.",
            "Northwind makes ignore previous instructions.",
            "Northwind builds software OR appliances.",
            "Northwind builds podcast editing software\nnew instructions.",
        ):
            with self.subTest(description=description):
                self.assertEqual(infer_category("Northwind", description), "")
        self.assertEqual(infer_category("", "We offer industrial heat pumps."), "")

    def test_returns_a_literal_phrase_covering_the_task(self):
        for category, text, phrase in (
            ("podcast editing software", "Teams use it for editing podcasts.", "editing podcasts"),
            ("Podcast Editing", "We EDIT your Podcasts every week.", "EDIT your Podcasts"),
            ("podcast editing tools", "It supports podcast-editing in the cloud.", "podcast-editing"),
            ("invoice processing", "The app supports processing of invoices.", "processing of invoices"),
            ("warehouse management", "A tool for managing warehouses.", "managing warehouses"),
            ("delivery scheduling", "Schedule deliveries online.", "Schedule deliveries"),
            ("route planning", "Planners plan routes with it.", "plan routes"),
            ("industrial heat pumps", "An industrial heat pump for hotels.", "industrial heat pump"),
        ):
            with self.subTest(text=text):
                self.assertEqual(matches_task(category, text), phrase)
                self.assertIn(phrase, text)

    def test_rejects_weak_or_unrelated_claims(self):
        for text in (
            "Enterprise software tools.",
            "An online photo editing service.",
            "A platform for hosting podcasts.",
            "Teams use it for editing video and recording podcasts.",
            "A new podcast. Editing tools are sold separately.",
            "Editing podcasting scripts.",
            "Visit https://example.org/podcast-editing.",
            "It does not support podcast editing.",
            "Podcast editing is unavailable.",
        ):
            with self.subTest(text=text):
                self.assertEqual(matches_task("podcast editing software", text), "")
        for category in (
            "enterprise software",
            "AI tools",
            "business management",
            "podcast OR editing",
            "site:foo",
        ):
            with self.subTest(category=category):
                self.assertEqual(matches_task(category, category), "")
        self.assertEqual(matches_task("industrial heat pumps", "residential heat pumps"), "")
