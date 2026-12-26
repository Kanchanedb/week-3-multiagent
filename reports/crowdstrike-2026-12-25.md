# CrowdStrike competitor discovery

**MarketLens 1.7.3 · 25 December 2026 · Offline replay of one authorized live search**

The corrected search identified **Bitdefender GravityZone** and **SentinelOne** as candidates for endpoint protection. Both earned moderate confidence for inclusion. The available evidence does not establish a preferred replacement, feature parity or pricing.

## Recovered shortlist

The market came from two independent publications. [SoftwareReviews](https://www.softwarereviews.com/categories/470/products/4130/alternatives) grouped CrowdStrike Falcon Platform alternatives under endpoint protection. [WP Sauce](https://wpsauce.com/the-best-alternatives-to-crowdstrike-for-endpoint-protection-8-security-platforms-for-threat-intelligence-detection-and-incident-response) named the same use case in its comparison title. MarketLens retained both citations.

| Candidate | Why it qualified | Evidence from the saved search |
|---|---|---|
| Bitdefender GravityZone | Multiple comparisons connected this product to endpoint protection. All cited occurrences of the shorter brand name referred to this same product. | [TechRepublic](https://www.techrepublic.com/article/crowdstrike-alternatives) and [SpotSaaS](https://www.spotsaas.com/blog/best-crowdstrike-alternatives) |
| SentinelOne | Two comparison excerpts linked SentinelOne to the same task for buyers evaluating CrowdStrike alternatives. | [DataStackHub](https://www.datastackhub.com/alternatives-to/crowdstrike-alternatives) and [Toxigon](https://toxigon.com/crowdstrike-competitors-top-alternatives-reviewed) |

The table lists selected search citations. These are discovery leads from excerpts. No independent product evaluation was performed.

## What happened

**Original app session.** The displayed report recorded six searches, one OpenRouter request, two proposed names and no category. It displayed two sources and only dated news. The notes identified CRWD as an alias of the requested company. The original raw search results and proposed names were unavailable.

**One live verification.** The user authorized one run with up to eight Tavily searches and two OpenRouter requests. The request contained only `crowdstrike` in Auto with a Standard ceiling. Tavily reported six credits across six searches. OpenRouter reported one GPT-4.1 Mini request costing USD 0.0029768. This run reproduced the empty shortlist even after an initial change to use proposed tasks. Three names had cited supporting text, but the resolver missed the shared category in two differently formatted headings. Ranking requires a category. The initial fix correctly labeled the result partial.

**Offline verification after the heading fix.** The graph issued the same four discovery queries against saved responses and reused the recorded model proposal. It recovered the two rivals above and eight cited discovery sources. The category changed subsequent product queries. Those queries received empty responses in the replay, so it cannot verify product details. Further checks used no paid calls. No second live run was made.

**Regression checks.** Streamlit's test runner displayed the partial result, accepted a retry and rendered both rivals from the replay. The [discovery tests](../tests/test_discovery_scope.py) include synthetic headings for a different company, unrelated or copied passages, and a missing model topic. The [ranking tests](../tests/test_rank_duplicates.py) check duplicate names and distinct products. All 430 offline tests and six archived or synthetic benchmark runs passed. The restarted local app returned HTTP 200 on the homepage and health endpoint.

Fresh searches may return different excerpts. A specific product category still takes priority when the buyer supplies one.
