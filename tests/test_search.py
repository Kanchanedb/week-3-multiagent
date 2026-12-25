"""Research agents replay synthetic Tavily replies, with all network I/O patched."""

from datetime import date, timedelta
from unittest import TestCase
from unittest.mock import patch

from marketlens.models import Candidate, ResearchRequest
from marketlens.search import TavilyResearch, domain_for


def result(url, text, title="Asana alternatives", published=None):
    return {"url": url, "title": title, "content": text, "published_date": published}


class SearchTests(TestCase):
    def setUp(self):
        self.search = self.enterContext(patch("marketlens.search.TavilyClient.search"))
        self.research = TavilyResearch("test-credential")
        self.addCleanup(self.research.close)
        self.request = ResearchRequest()
        self.candidate = Candidate(
            name="Trello", domain="trello.com", reason="Two comparisons", source_ids=["d1"]
        )

    def replies(self, *pages):
        # Requests can finish in any order. Bind fixtures to the intended
        # category rather than assuming a particular thread reaches Tavily first.
        def reply(query, topic, **_):
            if len(pages) == 1:
                index = 0
            elif len(pages) == 2:
                index = int("vs competitors" in query)
            elif topic == "news":
                index = 2
            elif "official " in query:
                index = 0
            elif "product features" in query:
                index = 1
            else:
                index = 3
            page = pages[index]
            if isinstance(page, Exception):
                raise page
            return {"results": page}

        self.search.side_effect = reply

    def test_rank_distinct_sites_and_remove_self(self):
        one = result(
            "https://www.one.org/a?utm_source=duplicate",
            "Trello and Jira offer Asana-style task boards. Trello Trello Trello.",
        )
        self.replies(
            [
                one,
                result("https://one.org/b", "Trello boards"),
                result("https://one.org/c", "Trello tasks"),
                result(
                    "https://two.org",
                    "Jira, Trello and ClickUp can manage projects with task boards like Asana.",
                ),
            ],
            [
                one,
                result("https://www.one.org/a#headline", "Duplicate"),
                result("https://three.org", "Asana, ClickUp and Jira support sprint planning."),
                result("https://four.org", "Wrike and ClickUp support task management."),
            ],
        )
        picks, sources = self.research.discover(self.request)
        self.assertEqual(self.search.call_count, 2)
        self.assertEqual(len(sources), 6)
        self.assertEqual([p.name for p in picks], ["ClickUp", "Jira", "Trello"])
        self.assertEqual([len(p.source_ids) for p in picks], [3, 3, 2])
        for pick in picks:
            self.assertLessEqual(set(pick.source_ids), {s.id for s in sources})

    def test_candidates_outside_domain_hints(self):
        self.replies(
            [
                result("https://review.test/a", "Both build widgets.", "NewCo vs Blue Sky"),
                result("https://guide.test/b", "Both build widgets.", "WidgetLab vs. NewCo"),
            ],
            [],
        )
        picks, _ = self.research.discover(ResearchRequest(company="NewCo", industry="widgets"))
        self.assertEqual([p.name for p in picks], ["Blue Sky", "WidgetLab"])
        self.assertTrue(all(p.domain == "" for p in picks))

    def test_reject_invalid_sources_and_do_not_fill_missing_slots(self):
        self.replies(
            [
                result("javascript:alert(1)", "ClickUp"),
                result("https://secret:pass@bad.test", "ClickUp"),
                result("https://nothing.test", " "),
                result("https://unrelated.test", "ClickUp", "Jira vs Trello"),
            ],
            [],
        )
        picks, sources = self.research.discover(self.request)
        self.assertEqual(picks, [])
        self.assertEqual(len(sources), 1)

    def test_vendor_scope_and_news_window(self):
        today = date.today()
        first_day = today - timedelta(days=29)
        vendor = result("https://trello.com/plans", "Trello makes boards.", "Trello")
        news = [
            result(
                "https://news.test/1",
                "Trello update",
                "Trello releases new boards",
                first_day.strftime("%a, %d %b %Y 12:00:00 GMT"),
            ),
            result("https://news.test/2", "Trello update", "Trello launches an update", today.isoformat()),
            result("https://news.test/3", "Trello", "Old", (first_day - timedelta(days=1)).isoformat()),
            result("https://news.test/4", "Trello", "Future", (today + timedelta(days=1)).isoformat()),
            result("https://news.test/5", "Something else", "No match", today.isoformat()),
            result("https://news.test/6", "Trello", "Missing date"),
            result("https://news.test/7", "Trello", "Invalid date", "Unknown"),
        ]
        self.replies([vendor, result("https://trello.com.fake.test", "Trello")], [vendor], news)
        sources = self.research.gather(self.request, self.candidate)
        self.assertEqual(len({s.id for s in sources}), 4)
        self.assertEqual([s.kind for s in sources], ["pricing", "features", "news", "news"])
        self.assertEqual([s.published for s in sources[2:]], [today, first_day])
        args = [c.kwargs for c in self.search.call_args_list]
        self.assertEqual(len(args), 3)
        products = [a for a in args if a["topic"] == "general"]
        self.assertEqual([a["include_domains"] for a in products], [["trello.com"], ["trello.com"]])
        news_query = next(a for a in args if a["topic"] == "news")
        self.assertEqual(news_query["start_date"], first_day.isoformat())
        self.assertTrue(news_query["filter_by_published_date"])
        self.assertTrue(all(a["search_depth"] == "basic" for a in args))

    def test_partial_failure_preserves_usable_evidence(self):
        self.replies(
            TimeoutError(),
            [result("https://trello.com", "Trello features task boards.", "Trello features")],
            [],
        )
        sources = self.research.gather(self.request, self.candidate)
        self.assertEqual([s.kind for s in sources], ["features"])

    def test_provider_error_cannot_echo_secret(self):
        self.search.side_effect = RuntimeError("credential: test-credential")
        with self.assertRaises(RuntimeError) as caught:
            self.research.discover(self.request)
        self.assertNotIn("test-credential", str(caught.exception))

    def test_no_keyless_fallback(self):
        with self.assertRaises(ValueError):
            TavilyResearch("  ")
        self.search.assert_not_called()

    def test_asana_evidence_beats_mentions_and_excludes_integrations(self):
        popular = [
            result(f"https://blog{i}.test", text)
            for i, text in enumerate(
                (
                    "Jira supports project workflows and integrates with Slack.",
                    "Jira connects Slack with project planning.",
                    "Jira has project management workflows.",
                    "Jira supports sprint planning.",
                )
            )
        ]
        fit = [
            result("https://guide.test", "Trello has Kanban task boards for small teams in the US."),
            result("https://review.test", "Trello has drag-and-drop task boards.", "Trello vs Asana"),
            result("https://niche.test", "Figma supports project workflows.", "Asana vs Figma"),
            result("https://plugins.test", "Trello integrates with Zoom for project planning."),
            result("https://community.test", "ClickUp, ClickUp, ClickUp!"),
        ]
        self.replies(popular, fit)
        picks, pages = self.research.discover(self.request)
        self.assertEqual([p.name for p in picks], ["Trello", "Jira"])
        self.assertEqual(picks[0].confidence, "strong")
        self.assertEqual(picks[1].confidence, "moderate")
        self.assertIn("Unconfirmed", picks[1].reason)
        relevant = {page.id for page in pages if "Trello" in page.excerpt}
        self.assertEqual(set(picks[0].source_ids), relevant)

    def test_shopify_geographic_evidence_outranks_popularity(self):
        req = ResearchRequest(
            company="Shopify", industry="ecommerce platforms", audience="small merchants", region="Canada"
        )
        vendors = [
            result(
                f"https://review{i}.test",
                f"Wix offers online stores for small merchants selling {category}.",
                "Alternatives to Shopify",
            )
            for i, category in enumerate(("books", "clothes", "shoes", "art"))
        ]
        self.replies(
            vendors,
            [
                result(
                    "https://one.test",
                    "BigCommerce provides checkout for small merchants across Canada.",
                    "BigCommerce vs Shopify",
                ),
                result(
                    "https://two.test", "BigCommerce builds ecommerce storefronts.", "Shopify alternatives"
                ),
                result(
                    "https://three.test",
                    "Ecwid supports online stores. Available only in the US.",
                    "Shopify vs Ecwid",
                ),
                result("https://four.test", "Stripe enables ecommerce checkout.", "Shopify vs Stripe"),
            ],
        )
        picks, _ = self.research.discover(req)
        self.assertEqual(picks[0].name, "BigCommerce")
        self.assertEqual(picks[0].confidence, "strong")
        self.assertEqual(picks[1].name, "Wix")
        self.assertEqual([p.name for p in picks], ["BigCommerce", "Wix"])
        self.assertIn("Canada", picks[0].reason)

    def test_airbnb_audience_fit_and_weak_comparisons(self):
        req = ResearchRequest(
            company="Airbnb",
            industry="short-term vacation rentals",
            region="United Kingdom",
            audience="families",
        )
        reviews = [
            result(
                f"https://review{i}.test",
                f"Agoda lists holiday homes across the UK including {place}.",
                "Airbnb alternatives",
            )
            for i, place in enumerate(("Glasgow", "London", "Durham", "Leeds"))
        ]
        self.replies(
            reviews,
            [
                result(
                    "https://family.test",
                    "Vrbo offers vacation rentals for families in Britain.",
                    "Airbnb vs Vrbo",
                ),
                result(
                    "https://guide.test", "Vrbo has private homes in the United Kingdom.", "Airbnb rivals"
                ),
                result(
                    "https://travel.test",
                    "Booking.com also offers vacation rentals.",
                    "Airbnb vs Booking.com",
                ),
                result("https://flights.test", "Expedia offers discounted flights.", "Airbnb vs Expedia"),
                result("https://deals.test", "Plum Guide, Expedia, Tripadvisor.", "Airbnb alternatives"),
            ],
        )
        picks, _ = self.research.discover(req)
        self.assertEqual([p.name for p in picks], ["Vrbo", "Agoda", "Booking.com"])
        self.assertEqual([p.confidence for p in picks], ["strong", "moderate", "weak"])
        self.assertIn("second comparison", picks[-1].reason)

    def test_required_capability_cannot_be_inferred_from_frequency(self):
        req = ResearchRequest(capability="time tracking")
        self.replies(
            [
                result(f"https://one{i}.test", f"Trello has {feature} without time tracking.")
                for i, feature in enumerate(
                    ("Kanban boards", "task management", "project tracking", "sprint planning")
                )
            ],
            [
                result("https://two.test", "Wrike supports tasks and time tracking.", "Wrike vs Asana"),
                result("https://three.test", "Wrike has task time tracking."),
            ],
        )
        picks, _ = self.research.discover(req)
        self.assertEqual([p.name for p in picks], ["Wrike", "Trello"])
        self.assertIn("time tracking", picks[1].reason.split("Unconfirmed")[-1])

    def test_domain_lookup_uses_known_names_only(self):
        self.assertEqual(domain_for("asana"), "asana.com")
        self.assertEqual(domain_for("SHOPIFY"), "shopify.com")
        self.assertEqual(domain_for("Airbnb"), "airbnb.com")
        self.assertEqual(domain_for("Unlisted Software Inc."), "")

    def test_price_order_and_product_news_relevance(self):
        today = date.today().isoformat()
        req = ResearchRequest(
            company="Shopify", industry="e-commerce", audience="small merchants", region="Canada"
        )
        company = Candidate(name="Shopify", domain="shopify.com", reason="Baseline")
        self.replies(
            [
                result("https://shopify.com/blog/ecommerce", "Shopify pricing", "What is ecommerce?"),
                result("https://shopify.com/ca/pricing", "Shopify plans", "Shopify pricing"),
            ],
            [],
            [
                result("https://news.test/a", "Works with Shopify", "Google launches a checkout", today),
                result("https://news.test/b", "Shopify", "Shopify shares increase", today),
                result("https://news.test/c", "Shopify checkout", "Shopify launches new checkout", today),
            ],
        )
        pages = self.research.gather(req, company)
        self.assertTrue(pages[0].url.endswith("/ca/pricing"))
        self.assertEqual([p.title for p in pages if p.kind == "news"], ["Shopify launches new checkout"])
        price_query = next(
            c.kwargs["query"] for c in self.search.call_args_list if "max_age_hours" in c.kwargs
        )
        self.assertIn("per store", price_query)
        self.assertIn("shopify.com/pricing", price_query)
        self.assertEqual(self.search.call_count, 3)

    def test_marketplace_fees_and_single_query_follow_up(self):
        req = ResearchRequest(
            company="Airbnb", industry="vacation rentals", audience="hosts", region="Canada", follow_up=True
        )
        candidate = Candidate(name="Vrbo", domain="vrbo.com", reason="Vacation homes")
        self.replies([], [], [], [result("https://help.vrbo.com/fees", "Fees per booking", "Vrbo host fees")])
        self.research.gather(req, candidate)
        self.assertEqual(self.search.call_count, 3)
        initial = next(c.kwargs["query"] for c in self.search.call_args_list if "max_age_hours" in c.kwargs)
        self.assertIn("host service fee", initial)
        self.assertNotIn("per user", initial)
        follow_up = self.research.follow_up(req, candidate, "pricing")
        self.assertEqual(self.search.call_count, 4)
        self.assertNotEqual(initial, self.search.call_args.kwargs["query"])
        self.assertEqual(self.search.call_args.kwargs["search_depth"], "basic")
        self.assertEqual([s.kind for s in follow_up], ["pricing"])

    def test_news_followup_is_dated_vendor_search(self):
        self.replies([])
        self.research.follow_up(self.request, self.candidate, "news")
        self.assertEqual(self.search.call_count, 1)
        self.assertEqual(self.search.call_args.kwargs["topic"], "general")
        self.assertTrue(self.search.call_args.kwargs["filter_by_published_date"])
        self.assertEqual(self.search.call_args.kwargs["include_domains"], ["trello.com"])
