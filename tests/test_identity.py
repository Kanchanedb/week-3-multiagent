"""Offline, synthetic search results. No host in this file is contacted."""

from unittest import TestCase

from marketlens.identity import (
    Identity,
    company_description,
    company_identities,
    company_overviews,
    identify_company,
)
from marketlens.models import Source
from marketlens.products import brand_name

DESCRIPTION = "North Bay builds maintenance software for small shipyards."


def page(url, title="North Bay", text=DESCRIPTION, ref="product"):
    return Source(id=ref, kind="discovery", url=url, title=title, excerpt=text)


def vendor(host="northbay.io"):
    return [
        page(f"https://www.{host}/product", text=f"Sign up today. {DESCRIPTION} See our plans."),
        page(f"https://{host}/pricing", "North Bay Pricing", "Compare annual subscriptions.", "plans"),
    ]


def publisher(text="North Bay’s official website is https://www.northbay.io/.", host="industry-news.com"):
    return page(f"https://{host}/north-bay", "North Bay company profile", text, "news")


class IdentityTests(TestCase):
    def test_legal_forms_are_removed_only_at_the_end(self):
        for name in ("North Bay, Inc.", "North Bay L.L.C.", "North Bay Limited", "North Bay GmbH & Co. KG"):
            self.assertEqual(brand_name(name), "North Bay")
        for name in ("North Bay AI", "North Bay Group", "AB", "Inc Studio", "Tide & Co."):
            self.assertEqual(brand_name(name), name)

    def test_single_page_overviews_supply_provisional_context_only(self):
        product, _ = vendor()
        self.assertEqual(
            company_overviews("North Bay, Inc.", [product]),
            [Identity("northbay.io", ["product"], DESCRIPTION)],
        )
        self.assertEqual(company_identities("North Bay", [product]), [])
        self.assertIsNone(identify_company("North Bay", [product]))
        for name, source in (
            ("AB", page("https://ab.co/", "AB", "AB manufactures instruments for laboratories.")),
            ("North Bay", vendor("harborworks.com")[0]),
            ("North Bay", vendor("northbay.github.io")[0]),
            ("North Bay", vendor("northbay.test")[0]),
            ("North Bay", page("http://northbay.io/")),
            ("North Bay", page("https://northbay.io/blog")),
            ("North Bay", page("https://northbay.io/", title="Another company")),
            ("North Bay", page("https://northbay.io/", text="The future is here.")),
        ):
            with self.subTest(source=source):
                self.assertEqual(company_overviews(name, [source]), [])

    def test_physical_products_services_and_legal_suffixes_preserve_the_original_quote(self):
        for name, title, host, path, description in (
            (
                "North Bay, Inc.",
                "North Bay",
                "northbay.ca",
                "services",
                "North Bay Inc. repairs commercial ships.",
            ),
            (
                "Café Azul S.A.",
                "Cafe Azul",
                "cafeazul.com.mx",
                "shop",
                "Café Azul roasts specialty coffee in Oaxaca.",
            ),
            (
                "Müller & Sohn GmbH",
                "Muller and Sohn",
                "mullersohn.de",
                "catalogue",
                "Müller & Sohn supplies hospital furniture.",
            ),
            (
                "D’Arcy Ltd.",
                "D'Arcy",
                "darcy.ie",
                "our-products",
                "D’Arcy produces linen for local retailers.",
            ),
            (
                "Wave+Works LLC",
                "Wave+Works",
                "waveplusworks.com",
                "store",
                "Wave+Works distributes radio equipment.",
            ),
            ("Kibo Pvt. Ltd.", "Kibo", "kibo.co.in", "about", "Kibo transports food in refrigerated trucks."),
            ("Pebble Ltd", "Pebble", "pebble.co.uk", "", "Pebble is a maritime insurance brokerage firm."),
        ):
            with self.subTest(name=name):
                pages = [
                    page(f"https://{host}/{path}", title, description),
                    page(
                        f"https://{host}/contact", f"Contact {title}", "Find your nearest office.", "contact"
                    ),
                ]
                self.assertEqual(
                    identify_company(name, pages), Identity(host, ["product", "contact"], description)
                )
                self.assertEqual(company_description(name, host, pages), description)

    def test_a_short_brand_needs_exact_naming_and_an_independent_official_reference(self):
        description = "AB manufactures instruments for laboratories."
        product = page("https://ab.co/products", "AB", description)
        about = page("https://ab.co/about", "About AB", "AB was founded in 1980.", "about")
        news = publisher("AB's official website is https://ab.co/")
        self.assertEqual(company_identities("AB", [product, about]), [])
        self.assertEqual(
            identify_company("AB", [product, about, news]),
            Identity("ab.co", ["product", "news"], description),
        )
        self.assertIsNone(identify_company("AB", [product, publisher("ABC's official site is ab.co")]))
        other = page("https://ab.co/", "AB", "ABC manufactures instruments for laboratories.")
        self.assertIsNone(identify_company("AB", [other, news]))

    def test_an_unrelated_domain_needs_explicit_vendor_and_independent_publisher_evidence(self):
        product, pricing = vendor("harborworks.com")
        news = publisher("The official website of North Bay, Inc. is https://www.harborworks.com/")
        self.assertEqual(
            identify_company("North Bay, Inc.", [pricing, product, news]),
            Identity("harborworks.com", ["product", "news"], DESCRIPTION),
        )
        self.assertIsNone(identify_company("North Bay", [pricing, product]))
        self.assertIsNone(identify_company("North Bay", [pricing, news]))
        unnamed = page("https://harborworks.com/", text="We build navigation tools for boats.")
        self.assertIsNone(identify_company("North Bay", [unnamed, news]))
        for other in (
            publisher("North Bay partners with harborworks.com"),
            publisher("North Bay official website: harborworks.com.evil.com"),
            publisher("North Bay official website: harborworks.com", "northbay.io"),
            publisher("North Bay official website: harborworks.com", "harborworks.net"),
            publisher("North Bay official website: harborworks.com", "medium.com"),
            publisher("North Bay official website: harborworks.com", "reviews.test"),
        ):
            with self.subTest(source=other):
                self.assertIsNone(identify_company("North Bay", [product, other]))

    def test_external_endorsement_cannot_turn_a_tenant_or_lookalike_into_a_vendor(self):
        for host in (
            "northbay.github.io",
            "northbay.test",
            "northbay.com.bad.io",
            "northbay.invalid",
            "g2.com",
            "com.au",
        ):
            with self.subTest(host=host):
                product, _ = vendor(host)
                news = publisher(f"North Bay's official site is {host}")
                self.assertEqual(company_identities("North Bay", [product, news]), [])

    def test_all_confirmed_domains_remain_available_for_disambiguation(self):
        original = vendor()
        second = page(
            "https://www.farmtable.com/menu",
            "North Bay",
            "North Bay serves seasonal produce for lunch.",
            "menu",
        )
        news = publisher("North Bay’s official site is farmtable.com")
        pages = [*original, second, news]
        expected = [
            Identity("farmtable.com", ["menu", "news"], second.excerpt),
            Identity("northbay.io", ["product", "plans"], DESCRIPTION),
        ]
        self.assertEqual(company_identities("North Bay", pages), expected)
        self.assertEqual(company_identities("North Bay", pages[::-1]), expected)
        self.assertIsNone(identify_company("North Bay", pages))
        self.assertEqual(company_identities("", pages), [])

    def test_distinct_branded_company_pages_and_verbatim_description(self):
        for host in ("northbay.io", "north-bay.com", "northbay.co.uk", "northbay.ai"):
            with self.subTest(host=host):
                product, plans = vendor(host)
                expected = Identity(host, ["product", "plans"], DESCRIPTION)
                self.assertEqual(identify_company("North Bay", [plans, product]), expected)
                about = page(
                    f"https://{host}/about-us", "About North Bay", "North Bay was founded in 2011.", "about"
                )
                self.assertEqual(
                    identify_company("North Bay", [product, about]).source_ids, ["product", "about"]
                )

    def test_explicit_independent_publisher_confirmation(self):
        product, _ = vendor()
        for text in (
            "North Bay’s official website is https://www.northbay.io/.",
            "North Bay | Official site: northbay.io",
            "Official website: https://northbay.io.",
            "Official website for North Bay: northbay.io",
        ):
            with self.subTest(text=text):
                result = identify_company("North Bay", [publisher(text), product])
                self.assertEqual(result, Identity("northbay.io", ["product", "news"], DESCRIPTION))

    def test_distinct_vendor_imprint_and_explicit_brand_suffix(self):
        product, _ = vendor()
        for url, accepted in (
            ("https://northbay.io/", True),
            ("https://northbay.io/product?q=second", False),
            ("https://northbay.io/en-us/product/", False),
            ("https://northbay.io/blog", False),
        ):
            with self.subTest(url=url):
                imprint = page(url, "Home", "Copyright 2026 North Bay Inc.", "owner")
                self.assertEqual(bool(identify_company("North Bay", [product, imprint])), accepted)
        for host, accepted in (("3river.ai", True), ("3riverai.com", True), ("3river.com", False)):
            with self.subTest(host=host):
                pages = [
                    page(f"https://{host}/", "3River AI", "3River AI automates warehouse scheduling."),
                    page(f"https://{host}/about", "3River AI", "About the founders", "about"),
                ]
                self.assertEqual(bool(identify_company("3River AI", pages)), accepted)

    def test_reject_lone_duplicate_misleading_or_unconfirmed_evidence(self):
        product, plans = vendor()
        self.assertIsNone(identify_company("North Bay", [publisher(), plans]))
        self.assertIsNone(identify_company("North Bay", [product]))
        for other in (
            page(
                "https://northbay.io/product?utm_source=other",
                text="North Bay develops products.",
                ref="other",
            ),
            page("https://northbay.io/about", text=product.excerpt, ref="copy"),
            page("https://northbay.io/about", "About Other", "Other sells boats.", "other"),
            page("https://northbay.io/blog/pricing", text="North Bay sells software.", ref="blog"),
            page("https://northbay.io/pricing", text="North Bay plans.", ref=product.id),
            publisher("North Bay is a great tool. Compare North Bay at northbay.io."),
            publisher("Other's official site: northbay.io"),
            publisher("North Bay’s official website is not northbay.io."),
            publisher("Official site: northbay.io.unrelated.com"),
            publisher("Official site: northbay.io@unrelated.com"),
            publisher("Official site: unrelated.com/northbay.io"),
            publisher(host="blog.northbay.io"),
            publisher(host="medium.com"),
            publisher(host="g2.com"),
        ):
            with self.subTest(other=other):
                self.assertIsNone(identify_company("North Bay", [product, other]))

    def test_reject_lookalikes_shared_hosts_and_ambiguous_domains(self):
        for host in (
            "northbay.com.attacker.com",
            "northbay.io.evil",
            "northbay.github.io",
            "northbay.pages.dev",
            "northbay.test",
            "northbay.invalid",
            "northbay.example",
            "getnorthbay.com",
            "northbay-software.com",
            "northbay.co.uk.com",
            "n-orthbay.com",
            "northbay.io:4000",
        ):
            with self.subTest(host=host):
                self.assertIsNone(identify_company("North Bay", vendor(host)))
        first, second = vendor("northbay.com")
        first.id, second.id = "product2", "plans2"
        self.assertIsNone(identify_company("North Bay", [*vendor(), first, second]))

    def test_vendor_blog_comparison_and_third_party_text_are_not_product_pages(self):
        _, plans = vendor()
        for source in (
            page("http://northbay.io"),
            page("https://northbay.io/blog/overview"),
            page("https://northbay.io/community/post"),
            page("https://northbay.io/product/%2e%2e/pricing"),
            page("https://northbay.io", "North Bay alternatives"),
            page("https://northbay.io", "Another brand"),
            page("https://northbay.io", text="Another brand provides marine software."),
            page("https://northbay.io", text="North Bay is the future of the world."),
            page("https://northbay.io", text="North Bay software domain is for sale."),
        ):
            with self.subTest(source=source):
                self.assertIsNone(identify_company("North Bay", [source, plans, publisher()]))

    def test_known_vendor_requires_exact_host_and_product_attribution(self):
        description = "BigQuery provides cloud data warehousing for analytics."
        wrong = [
            page("https://cloud.google.com.evil.com/bigquery", "BigQuery", description),
            page("https://cloud.google.com/sql", "Cloud SQL", description),
            page("https://cloud.google.com/blog/post", "BigQuery", description),
        ]
        self.assertEqual(company_description("Google BigQuery", "cloud.google.com", wrong), "")
        product = page("https://cloud.google.com/bigquery", "BigQuery", description)
        self.assertEqual(
            company_description("Google BigQuery", "cloud.google.com", [*wrong, product]), description
        )
        self.assertEqual(company_description("North Bay", "", vendor()), "")
