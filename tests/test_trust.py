"""V1.2 release cases. All quotes, offers and product situations are synthetic."""

from datetime import date
from unittest import TestCase

from marketlens.analysis import extract, verify
from marketlens.comparison import Decision, comparisons, validate_decision
from marketlens.models import Briefing, Candidate, Claim, Profile, ResearchRequest, Source
from marketlens.report import BriefView, render_markdown
from marketlens.routing import price_conflict_ids
from marketlens.search import _rank, domain_for
from marketlens.workflow import load_sample, run_research
from marketlens.workspace import Reader
from marketlens.workspace_data import workspace

DAY = date(2026, 12, 24)
SCOPE = ResearchRequest(capability="Gantt charts", max_depth="tavily", follow_up=True)


def company(name):
    return Candidate(name=name, domain=domain_for(name), reason="Fixture", confidence="strong")


def page(kind, url, title, text, ref="s"):
    return Source(
        id=ref,
        kind=kind,
        title=title,
        excerpt=text,
        url="https://" + url,
        published=DAY if kind == "news" else None,
    )


def checked(name, sources, request=SCOPE):
    candidate = company(name)
    return verify(extract(candidate, sources, request, DAY), sources, request, DAY)[0]


class ProductIdentityTests(TestCase):
    def test_sibling_product_cannot_supply_facts_even_on_official_host(self):
        for target, host, path, other in (
            ("Microsoft Project", "microsoft.com", "teams", "Microsoft Teams"),
            ("Zoho Projects", "zoho.com", "crm", "Zoho CRM"),
            ("Google Meet", "workspace.google.com", "products/chat", "Google Chat"),
            ("Jira", "atlassian.com", "software/confluence", "Confluence"),
        ):
            with self.subTest(product=target):
                base = f"{host}/{path}"
                pages = [
                    page(
                        "pricing",
                        base + "/pricing",
                        other + " plans",
                        "Starter USD 8 per user per month.",
                        "p",
                    ),
                    page(
                        "features",
                        base + "/features",
                        other + " features",
                        other + " includes dashboards for small businesses.",
                        "f",
                    ),
                    page("news", base + "/news", other + " launches new dashboards", other + " update.", "n"),
                ]
                profile = checked(target, pages)
                self.assertEqual(
                    (profile.pricing, profile.features, profile.news, profile.positioning),
                    (None, [], [], None),
                )
                guessed = Profile(
                    candidate=company(target),
                    pricing=Claim(text=pages[0].excerpt, source_ids=["p"]),
                    features=[Claim(text=pages[1].excerpt, source_ids=["f"])],
                    news=[Claim(text=pages[2].title, source_ids=["n"])],
                )
                self.assertEqual(verify(guessed, pages, SCOPE, DAY)[1], 3)

    def test_product_specific_paths_and_named_passages_still_work(self):
        pages = [
            page(
                "pricing",
                "microsoft.com/project/pricing",
                "Microsoft Project pricing",
                "Starter USD 8 per seat per month.",
                "p",
            ),
            page(
                "features",
                "microsoft.com/features",
                "Product features",
                "Microsoft Project supports Gantt charts.\nMicrosoft Teams supports team dashboards.",
                "f",
            ),
            page("news", "microsoft.com/news", "Microsoft Project launches new dashboards", "Update", "n"),
        ]
        p = checked("Microsoft Project", pages)
        self.assertTrue(p.pricing and p.news)
        self.assertEqual([c.text for c in p.features], ["Microsoft Project supports Gantt charts"])

    def test_wrong_named_product_rejected_on_right_path(self):
        wrong = page(
            "pricing",
            "microsoft.com/project/pricing",
            "Microsoft Project plans",
            "Microsoft Teams Starter USD 8 per user per month.",
        )
        self.assertIsNone(checked("Microsoft Project", [wrong]).pricing)


class DiscoveryTests(TestCase):
    def rank(self, left, right, first, second):
        pages = [
            page("discovery", domain, "Asana vs ClickUp", content, ref)
            for ref, domain, content in (("a", left, first), ("b", right, second))
        ]
        return _rank(ResearchRequest(), pages)[0]

    def test_same_publisher_or_syndicated_copy_is_one_vote(self):
        a = "ClickUp offers project management for small teams in the United States."
        b = "ClickUp has task boards for small teams in the United States."
        for left, right, text in (
            ("blog.publisher.test", "reviews.publisher.test", a),
            ("blog.publisher.co.uk", "reviews.publisher.co.uk", b),
            ("publisher.test", "syndication.test", a.upper().rstrip(".") + "!"),
        ):
            with self.subTest(host=right):
                candidate = self.rank(left, right, a, text)
                self.assertEqual(candidate.confidence, "moderate")
                self.assertEqual(len(candidate.source_ids), 1)
        independent = self.rank("one.co.uk", "two.co.uk", a, b)
        self.assertEqual(independent.confidence, "strong")
        self.assertEqual(len(independent.source_ids), 2)


class PricingTests(TestCase):
    def test_comparable_rates_survive_wording_variation(self):
        def quote(value, ref):
            path = "pricing" if ref == "a" else "plans"
            return page("pricing", "clickup.com/" + path, "ClickUp", value, ref)

        base = quote("Starter USD 9 per user per month billed annually.", "a")
        for line in (
            "Starter costs USD 12 per user per month billed annually.",
            "Starter plan lists USD 12 per seat per month with annual billing.",
            "Starter costs 12 USD per user per month billed yearly.",
            "Starter plan is priced at USD 12/user/month (billed yearly).",
        ):
            with self.subTest(line=line):
                self.assertEqual(
                    price_conflict_ids(company("ClickUp"), [base, quote(line, "b")], SCOPE, DAY), {"a", "b"}
                )
        for line in (
            "Starter starts at USD 12 per seat per month billed annually.",
            "Starter USD 12 per seat per month billed annually for 50 seats.",
            "Starter USD 12 per seat per month billed annually from April 2026.",
            "Starter USD 12 per seat per month billed annually in Canada.",
        ):
            self.assertFalse(price_conflict_ids(company("ClickUp"), [base, quote(line, "b")], SCOPE, DAY))


class ResearchFixture:
    offline_only = True

    def __init__(self, capability):
        self.capability = capability
        self.extra = []

    def discover(self, req):
        sources = [
            page(
                "discovery",
                "guide.test",
                "Asana vs ClickUp",
                "ClickUp offers project management for small teams in the United States.",
                "d1",
            ),
            page(
                "discovery",
                "reviews.test",
                "ClickUp vs Asana",
                "ClickUp has project tracking for small teams in the US.",
                "d2",
            ),
        ]
        return _rank(req, sources), sources

    def gather(self, req, c):
        name = c.name
        line = self.capability if name == "ClickUp" else "Asana supports Gantt charts."
        return [
            page(
                "pricing",
                c.domain + "/pricing",
                name + " pricing",
                "Starter USD 9 per user per month billed annually.",
                "p",
            ),
            page(
                "features",
                c.domain + "/tasks",
                name,
                f"{name} supports tasks, Kanban boards and dashboards.",
                "f",
            ),
            page("features", c.domain + "/audience", name, f"{name} is built for small teams.", "a"),
            page("features", c.domain + "/gantt", name, line, "g"),
        ]

    def follow_up(self, req, c, kind):
        self.extra.append((c.name, kind))
        return []


class RequirementTests(TestCase):
    def test_required_feature_denial_with_unrelated_positive_cannot_win(self):
        fixture = ResearchFixture("ClickUp does not support Gantt charts.")
        result = run_research(SCOPE, as_of=DAY, research=fixture)
        self.assertNotIn("Start with ClickUp", result.summary)
        self.assertIn("rules out ClickUp", result.summary)
        self.assertIn("Gantt charts", result.summary)
        self.assertTrue(any("unsupported" in g.lower() and "ClickUp" in g for g in result.routing.gaps))
        self.assertNotIn("trial ClickUp", result.profiles[0].advantage.text)
        self.assertNotIn("Run a side-by-side trial", workspace(BriefView(result)).advice[0].act)
        self.assertEqual(Briefing.model_validate_json(result.model_dump_json()), result)
        self.assertIn("Evidence coverage", render_markdown(result))
        self.assertIn("Unsupported", render_markdown(result))
        html = Reader(BriefView(result)).render("Fixture")
        self.assertIn("Required feature supported 1/2", html)
        self.assertIn("Verify the requirement first", html)
        self.assertNotIn("Run a side-by-side trial", html)
        self.assertEqual(fixture.extra, [("ClickUp", "features")])

    def test_model_cannot_override_a_denial_or_hide_conflicting_support(self):
        fixtures = ResearchFixture("ClickUp does not support Gantt charts.\nClickUp supports Gantt charts.")
        sources = fixtures.gather(SCOPE, company("ClickUp"))
        guess = Profile(
            candidate=company("ClickUp"), features=[Claim(text=sources[1].excerpt, source_ids=["f"])]
        )
        rival = verify(guess, sources, SCOPE, DAY)[0]
        baseline = checked("Asana", fixtures.gather(SCOPE, company("Asana")))
        decision = Decision(lead="ClickUp", rival_feature_id="f", baseline_feature_id="f", news_id=None)
        with self.assertRaises(ValueError):
            validate_decision(decision, baseline, [rival])
        self.assertEqual(rival.requirement.status, "conflicting")
        self.assertEqual(len(rival.requirement.evidence), 2)
        self.assertNotIn("Start with ClickUp", comparisons(SCOPE, baseline, [rival])["summary"])

    def test_supported_rival_outranks_unknown_and_unsupported(self):
        fixture = ResearchFixture("ClickUp does not support Gantt charts.")

        def test_profile(name, line):
            pages = fixture.gather(SCOPE, company(name))
            pages[-1].excerpt = line
            return checked(name, pages)

        baseline = test_profile("Asana", "Asana supports Gantt charts.")
        rivals = [
            test_profile("ClickUp", fixture.capability),
            test_profile("Wrike", "Wrike provides multiple Kanban boards."),
            test_profile("Trello", "Trello supports Gantt charts."),
        ]
        self.assertIn("Start with Trello", comparisons(SCOPE, baseline, rivals)["summary"])
        self.assertNotIn("Start with Wrike", comparisons(SCOPE, baseline, [rivals[1]])["summary"])

    def test_negated_capabilities_and_plan_conditions(self):
        for line in (
            "ClickUp has no native support for Gantt charts.",
            "ClickUp supports dashboards but not Gantt charts.",
            "ClickUp doesn't yet support Gantt charts.",
            "Gantt charts are no longer available in ClickUp.",
            "ClickUp includes dashboards and excludes Gantt charts.",
        ):
            with self.subTest(line=line):
                pages = ResearchFixture(line).gather(SCOPE, company("ClickUp"))
                check = checked("ClickUp", pages).requirement
                self.assertEqual(check.status, "unsupported")
                self.assertEqual(check.evidence[0].source_ids, ["g"])

    def test_graph_skips_a_paid_comparison_when_nobody_qualifies(self):
        from unittest.mock import Mock

        provider = ResearchFixture("ClickUp lacks Gantt charts.")
        req = ResearchRequest(capability="Gantt charts", objective="strategy", detailed_recommendations=True)
        analyst = Mock()
        report = run_research(req, as_of=DAY, research=provider, analyst=analyst)
        self.assertEqual(report.routing.executed, "tavily")
        self.assertEqual(analyst.mock_calls, [])
        self.assertNotIn("Start with", report.summary)

    def test_positioning_needs_a_buyer_or_value_proposition(self):
        pages = ResearchFixture("ClickUp supports Gantt charts.").gather(SCOPE, company("ClickUp"))
        profile = checked("ClickUp", pages)
        self.assertEqual(profile.positioning.text, "ClickUp is built for small teams")
        guessed = Profile(
            candidate=company("ClickUp"), positioning=Claim(text=pages[1].excerpt, source_ids=["f"])
        )
        self.assertIsNone(verify(guessed, pages, SCOPE, DAY)[0].positioning)

    def test_follow_up_cannot_silently_reverse_a_denial(self):
        class MoreEvidence(ResearchFixture):
            def follow_up(self, req, c, kind):
                super().follow_up(req, c, kind)
                return [
                    page("features", "clickup.com/docs", "ClickUp", "ClickUp includes Gantt charts.", "new")
                ]

        provider = MoreEvidence("ClickUp does not offer Gantt charts.")
        brief = run_research(SCOPE, research=provider, as_of=DAY)
        self.assertEqual(provider.extra, [("ClickUp", "features")])
        check = brief.profiles[0].requirement
        self.assertEqual(check.status, "conflicting")
        self.assertEqual(len(check.evidence), 2)
        self.assertTrue(any("conflicting" in g for g in brief.routing.gaps))
        self.assertNotIn("Start with", brief.summary)
        markdown = render_markdown(brief)
        self.assertIn("https://clickup.com/docs", markdown)
        self.assertIn("https://clickup.com/gantt", markdown)
        self.assertIn("Conflicting", markdown)

    def test_future_mentions_and_questions_do_not_prove_support(self):
        for line in (
            "Will ClickUp support Gantt charts?",
            "ClickUp may offer Gantt charts soon.",
            "Gantt charts are on the roadmap.",
            "ClickUp supports Gantt charts in beta.",
        ):
            with self.subTest(line=line):
                pages = ResearchFixture(line).gather(SCOPE, company("ClickUp"))
                self.assertEqual(checked("ClickUp", pages).requirement.status, "unverified")

    def test_same_plan_conflict_reaches_export_and_no_cost_is_inferred(self):
        class ConflictingPrice(ResearchFixture):
            def gather(self, req, c):
                pages = super().gather(req, c)
                if c.name == "ClickUp":
                    pages.append(
                        page(
                            "pricing",
                            "clickup.com/plans",
                            "ClickUp plans",
                            "Starter costs USD 12 per user per month billed annually.",
                            "other",
                        )
                    )
                return pages

        fixture = ConflictingPrice("ClickUp supports Gantt charts.")
        result = run_research(SCOPE, as_of=DAY, research=fixture)
        self.assertEqual(len(result.routing.conflict_ids["ClickUp"]), 2)
        self.assertIsNone(result.profiles[0].pricing)
        self.assertFalse(result.annual_costs)
        self.assertEqual(fixture.extra, [("ClickUp", "pricing")])
        markdown = render_markdown(result)
        self.assertIn("Pricing 1/2", markdown)
        self.assertIn("https://clickup.com/plans", markdown)
        self.assertIn("https://clickup.com/pricing", markdown)
        self.assertIn("Conflicting offers", markdown)
        rows = workspace(BriefView(result)).rows
        check = next(row for row in rows if row.label == "Check first")
        self.assertEqual(set(check.cells[1].ids), set(result.routing.conflict_ids["ClickUp"]))
        # A previously saved cost must not survive a newly disputed rate.
        stale = load_sample()
        self.assertTrue(BriefView(stale).costs())
        stale.routing = result.routing
        self.assertFalse(BriefView(stale).costs())


class AttributionBoundaryTests(TestCase):
    def test_approved_aliases_identify_the_target_and_third_party_updates(self):
        for alias, target, host in (
            ("MS Project", "Microsoft Project", "microsoft.com"),
            ("Jira Software", "Jira", "atlassian.com"),
            ("Atlassian Confluence", "Confluence", "atlassian.com"),
            ("Google Drive", "Google Drive", "workspace.google.com"),
            ("Zoho Desk", "Zoho Desk", "zoho.com"),
        ):
            with self.subTest(alias=alias):
                self.assertEqual(domain_for(alias), host)
                pages = [
                    page(
                        "pricing",
                        host + "/pricing",
                        target + " pricing",
                        "Starter USD 9 per seat per month.",
                        "p",
                    ),
                    page(
                        "news", "news.test/release", alias + " launches dashboards", alias + " update.", "n"
                    ),
                ]
                report = checked(target, pages)
                self.assertTrue(report.pricing and report.news)
                self.assertTrue(checked(alias, pages).pricing)

    def test_alias_cannot_bypass_sibling_filter(self):
        for name, host, wrong in (
            ("MS Project", "microsoft.com", "Microsoft Teams"),
            ("Jira Software", "atlassian.com", "Jira Service Management"),
            ("Google Drive", "workspace.google.com", "Google Meet"),
            ("Zoho Desk", "zoho.com", "Zoho Projects"),
        ):
            with self.subTest(name=name):
                vendor = Candidate(name=name, domain=host, reason="Alias check")
                pages = [
                    page(
                        "pricing",
                        host + "/pricing",
                        wrong + " pricing",
                        "Starter USD 9 per user per month.",
                        "p",
                    ),
                    page(
                        "features",
                        host + "/features",
                        wrong + " features",
                        wrong + " supports Gantt charts.",
                        "f",
                    ),
                    page("news", host + "/news", wrong + " launches dashboards", wrong + " update.", "n"),
                ]
                profile, _ = verify(extract(vendor, pages, SCOPE, DAY), pages, SCOPE, DAY)
                self.assertEqual((profile.pricing, profile.features, profile.news), (None, [], []))
                self.assertEqual(profile.requirement.status, "unverified")

    def test_shared_vendor_needs_evidence_for_an_unregistered_product(self):
        product = Candidate(name="Microsoft Outlook", domain="microsoft.com", reason="Fixture")
        for subject, expected in (("Microsoft Teams", False), ("Microsoft Outlook", True)):
            with self.subTest(product=subject):
                source = page(
                    "pricing",
                    "microsoft.com/pricing",
                    subject + " pricing",
                    "Basic USD 12 per user per month.",
                )
                self.assertEqual(bool(extract(product, [source], SCOPE, DAY).pricing), expected)

    def test_distinct_jira_service_management_path_is_not_a_jira_alias(self):
        source = page(
            "pricing",
            "atlassian.com/software/jira/service-management/pricing",
            "Jira Service Management pricing",
            "Starter USD 20 per seat per month.",
        )
        self.assertTrue(checked("Jira Service Management", [source]).pricing)
        self.assertIsNone(checked("Jira", [source]).pricing)

    def test_product_heading_cannot_authorize_sibling_cards_or_misleading_news(self):
        pages = [
            page(
                "pricing",
                "microsoft.com/project/pricing",
                "MS Project plans",
                "Microsoft Teams\nStarter USD 12 per user per month.",
                "p",
            ),
            page(
                "features",
                "teams.microsoft.com/updates",
                "Microsoft Project",
                "Includes dashboards and Gantt charts.",
                "f",
            ),
            page(
                "news",
                "microsoft.com/project/news",
                "MS Project announces new capabilities",
                "Microsoft Teams introduces new meeting features.",
                "n",
            ),
        ]
        result = checked("Microsoft Project", pages)
        self.assertEqual((result.pricing, result.features, result.news), (None, [], []))
        self.assertEqual(result.requirement.status, "unverified")


class CapabilityBoundaryTests(TestCase):
    def test_denial_is_local_to_the_required_feature(self):
        for line, expected in (
            ("ClickUp supports reports, but Gantt charts aren't included.", "unsupported"),
            ("ClickUp supports dashboards and doesn't currently provide Gantt charts.", "unsupported"),
            ("ClickUp supports dashboards and has no built-in Gantt charts.", "unsupported"),
            ("ClickUp has dashboards. Gantt charts: unavailable.", "unsupported"),
            ("ClickUp includes dashboards without support for Gantt charts.", "unsupported"),
            ("ClickUp lacks reports but supports Gantt charts.", "supported"),
            ("ClickUp supports dashboards, but Gantt charts will be added next year.", "unverified"),
            ("ClickUp supports reports. Will it support Gantt charts?", "unverified"),
            ("ClickUp offers dashboards, with Gantt charts explicitly not supported.", "unsupported"),
            (
                "ClickUp supports dashboards, but does not include native support for Gantt charts.",
                "unsupported",
            ),
            ("ClickUp offers dashboards. Gantt charts are not available.", "unsupported"),
            ("ClickUp supports dashboards, but not Gantt charts.", "unsupported"),
            ("ClickUp includes Gantt charts without a seat cap.", "supported"),
            ("ClickUp supports Gantt charts on Pro but excludes Gantt charts on Starter.", "conflicting"),
        ):
            with self.subTest(line=line):
                report = checked("ClickUp", ResearchFixture(line).gather(SCOPE, company("ClickUp")))
                self.assertEqual(report.requirement.status, expected)

    def test_another_products_support_cannot_be_borrowed(self):
        for text in (
            "Asana supports Gantt charts but ClickUp supports dashboards.",
            "ClickUp supports dashboards whereas Asana supports Gantt charts.",
        ):
            with self.subTest(line=text):
                source = page("features", "reviews.test/comparison", "Comparison", text)
                self.assertEqual(checked("ClickUp", [source]).requirement.status, "unverified")

    def test_unknown_can_only_receive_a_conditional_recommendation(self):
        fixture = ResearchFixture("ClickUp offers project dashboards.")
        result = run_research(SCOPE, as_of=DAY, research=fixture)
        self.assertEqual(result.profiles[0].requirement.status, "unverified")
        self.assertIn("only if", result.summary)
        self.assertIn("Gantt charts", result.summary)
        self.assertNotIn("Start with", result.summary)
        self.assertIn("only if", result.profiles[0].advantage.text)
        self.assertIn("only if", workspace(BriefView(result)).advice[0].body.text)

    def test_mandatory_denial_blocks_the_lead_in_every_mode(self):
        from unittest.mock import Mock

        from marketlens.replay import ArchivedSearch, ScriptedModel

        sample = load_sample()
        price = next(source for source in sample.sources if source.id == "clickup-price")
        price.excerpt = (
            "Core USD 9 per user per month billed annually. ClickUp does not support Gantt charts."
        )
        for mode in ("auto", "tavily", "openai", "deepagents"):
            with self.subTest(mode=mode):
                analyst = Mock()
                analyst.analyze.side_effect = lambda c, pages, req: extract(c, pages, req, sample.as_of)
                brief = run_research(
                    sample.request,
                    mode=mode,
                    as_of=sample.as_of,
                    research=ArchivedSearch(sample),
                    analyst=analyst if mode == "openai" else None,
                    deep_model=ScriptedModel() if mode == "deepagents" else None,
                )
                rival = next(p for p in brief.profiles if p.candidate.name == "ClickUp")
                self.assertEqual(rival.requirement.status, "unsupported")
                self.assertTrue(
                    any("ClickUp" in g and "unsupported" in g.lower() for g in brief.routing.gaps)
                )
                self.assertNotIn("Start with ClickUp", brief.summary)
                self.assertIn("Exclude", rival.advantage.text)
                if mode == "deepagents":
                    self.assertGreater(brief.usage.delegations.get("company-research", 0), 0)
                if mode == "openai":
                    self.assertTrue(analyst.analyze.called)

    def test_disputed_capability_requires_investigation_with_both_passages(self):
        report = run_research(
            SCOPE,
            as_of=DAY,
            research=ResearchFixture("ClickUp offers Gantt charts.\nClickUp excludes Gantt charts."),
        )
        self.assertIn("conflict", report.action.lower())
        self.assertNotIn("Start with", report.summary)
        self.assertEqual(report.profiles[0].requirement.status, "conflicting")
        self.assertIn("conflict", workspace(BriefView(report)).advice[0].body.text.lower())


class StructuredOfferTests(TestCase):
    def conflicts(self, a, b):
        pages = [
            page("pricing", "clickup.com/" + path, "ClickUp pricing", line, ref)
            for ref, path, line in [("a", "pricing", a), ("b", "plans", b)]
        ]
        return price_conflict_ids(company("ClickUp"), pages, SCOPE, DAY)

    def test_same_terms_in_a_different_order(self):
        a = "ClickUp Starter USD 9 per user per month billed annually in the United States for 10 seats effective 2026-04-01."
        b = "Starter plan costs USD 12/seat/mo for 10 users in the US, effective April 1, 2026 with annual billing."
        self.assertEqual(self.conflicts(a, b), {"a", "b"})
        for first, second in [
            ("April 1", "May 1"),
            ("10 users", "11 users"),
            ("for 10 users", "up to 10 users"),
            ("the US", "Canada"),
            ("annual", "monthly"),
            ("USD", "CAD"),
            ("seat", "store"),
            ("Starter", "Plus"),
            ("/mo", "/year"),
            ("annual billing", "annual billing for new customers"),
        ]:
            with self.subTest(term=second):
                self.assertFalse(self.conflicts(a, b.replace(first, second)))

    def test_promotion_and_eligibility_are_preserved(self):
        a = "Starter USD 9 per seat per month billed annually for new customers."
        b = "Starter plan is priced at USD 12 per user per month for new customers, billed yearly."
        self.assertEqual(self.conflicts(a, b), {"a", "b"})
        self.assertFalse(self.conflicts(a, b.replace("new customers", "existing customers")))
        self.assertFalse(self.conflicts(a, b.replace("new customers", "the first 3 months")))

    def test_currency_prefix_and_explicit_region_are_separate_terms(self):
        quote = "Starter US$9 per user per month billed annually."
        other = "Starter costs USD 12 per seat per month billed yearly."
        self.assertEqual(self.conflicts(quote, other), {"a", "b"})
        self.assertFalse(self.conflicts(quote, other.replace("USD ", "$")))
        self.assertFalse(self.conflicts(quote, other + " in the US"))


class PublisherBoundaryTests(TestCase):
    @staticmethod
    def ranked(hosts_and_copy):
        pages = [
            page(
                "discovery",
                host,
                "Asana vs ClickUp",
                "ClickUp supports project management for small teams in the United States. " + copy,
                "source" + str(i),
            )
            for i, (host, copy) in enumerate(hosts_and_copy)
        ]
        return _rank(ResearchRequest(), pages)[0]

    def test_vendor_comparisons_are_disclosed_and_cannot_corroborate(self):
        for vendor in ("blog.clickup.com", "asana.com", "reviews.atlassian.com"):
            with self.subTest(vendor=vendor):
                result = self.ranked([(vendor, "Vendor."), ("guide.test", "Review.")])
                self.assertNotEqual(result.confidence, "strong")
                self.assertIn("vendor", result.reason.lower())
                self.assertIn("One comparison site", result.reason)
        vendors = self.ranked([("clickup.com", "Vendor."), ("asana.com", "Marketing.")])
        self.assertEqual(vendors.confidence, "weak")
        self.assertIn("vendor", vendors.reason.lower())

    def test_republishing_a_vendor_claim_cannot_make_it_independent(self):
        for rows in (
            [("clickup.com", "Claim."), ("reviews.test", "Claim.")],
            [("reviews.test", "Claim!"), ("compare.clickup.com", "Claim.")],
        ):
            result = self.ranked(rows)
            self.assertEqual(result.confidence, "weak")
            self.assertIn("Only vendor", result.reason)
            self.assertEqual(len(result.source_ids), 1)

    def test_duplicate_chain_is_order_independent(self):
        pages = [("publisher.test", "A."), ("blog.publisher.test", "B."), ("syndicate.test", "B.")]
        for permutation in (pages, pages[::-1], pages[1:] + pages[:1]):
            result = self.ranked(permutation)
            self.assertNotEqual(result.confidence, "strong")
            self.assertEqual(len(result.source_ids), 1)
