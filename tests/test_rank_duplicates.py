"""Synthetic comparisons and proposals for the discovery shortlist."""

from unittest import TestCase
from unittest.mock import patch

from marketlens.discovery import DiscoveryPlan, Proposal
from marketlens.models import ResearchRequest, Source
from marketlens.search import _rank


def comparison(name, index, extra=""):
    return Source(
        id=f"s{index}",
        kind="discovery",
        url=f"https://review{index}.test/compare",
        title=f"CrowdStrike vs {name}",
        excerpt=f"{name} offers endpoint protection for enterprise group {index}. {extra}",
    )


def proposal(name, relationship="direct"):
    return Proposal(
        name=name,
        task_terms=["endpoint protection"],
        relationship=relationship,
        source_ids=["s0", "s1"],
    )


def rank(pages, *proposals):
    request = ResearchRequest(company="CrowdStrike", industry="endpoint protection")
    return _rank(request, pages, DiscoveryPlan(topics=[], proposals=list(proposals)))


class RankDuplicateTests(TestCase):
    def test_prefix_only_mentions_leave_room_for_two_other_rivals(self):
        for brand, product, rival in (
            ("Bitdefender", "Bitdefender GravityZone", "SentinelOne"),
            ("SentinelOne", "SentinelOne Singularity", "Bitdefender"),
            ("North Star", "North Star Nova", "BlueSky"),
        ):
            with self.subTest(product=product):
                pages = [comparison(product, i) for i in range(2)]
                pages.extend([comparison(rival, 2), comparison("MoonShield", 3)])
                picks = rank(pages, proposal(brand))
                self.assertEqual([p.name for p in picks], [product, rival, "MoonShield"])
                self.assertEqual(picks[0].source_ids, ["s0", "s1"])
                self.assertIn(product, picks[0].reason)

    def test_standalone_brand_on_one_shared_page_keeps_both(self):
        pages = [
            comparison("North Star", 0),
            comparison("North Star", 1, "North also offers endpoint protection independently."),
        ]
        picks = rank(pages, proposal("North"))
        self.assertEqual({p.name for p in picks}, {"North", "North Star"})
        self.assertTrue(all(p.source_ids == ["s0", "s1"] for p in picks))

    def test_distinct_provenance_keeps_both(self):
        pages = [comparison("North Star", i) for i in range(2)] + [comparison("North", 2)]
        picks = rank(pages, proposal("North"))
        self.assertEqual(
            {p.name: p.source_ids for p in picks},
            {"North": ["s0", "s1", "s2"], "North Star": ["s0", "s1"]},
        )

    def test_sibling_products_remain_distinct(self):
        pages = [
            comparison("North Star Pro", i, "North Star Lite offers endpoint protection.") for i in range(2)
        ]
        picks = rank(pages, proposal("North Star Pro"), proposal("North Star Lite"))
        self.assertEqual({p.name for p in picks}, {"North Star Pro", "North Star Lite"})

    def test_stronger_evidence_takes_priority_over_specificity(self):
        pages = [comparison("North Star", i) for i in range(2)]
        picks = rank(pages, proposal("North"), proposal("North Star", "indirect"))
        self.assertEqual([(p.name, p.relationship) for p in picks], [("North", "direct")])

    def test_known_site_stays_with_its_own_name(self):
        pages = [comparison("Asana Secure", i) for i in range(2)]
        picks = rank(pages, proposal("Asana"))
        self.assertEqual([(p.name, p.domain) for p in picks], [("Asana", "asana.com")])

    def test_distinct_known_sites_keep_both_names(self):
        pages = [comparison("North Star", i) for i in range(2)]
        sites = {"North": "north.test", "North Star": "northstar.test"}
        with patch("marketlens.search.domain_for", side_effect=sites.get):
            picks = rank(pages, proposal("North"))
        self.assertEqual({p.name: p.domain for p in picks}, sites)
