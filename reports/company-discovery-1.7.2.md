# Company discovery checks

**MarketLens 1.7.2 · 25 December 2026**

The three user reports involved CrowdStrike, Baker Hughes and Genesys. The original request settings, returned excerpts and activity records were unavailable. The cases below demonstrate mechanisms that can produce an empty shortlist. The tests cannot establish which path each original run took.

## When the model runs

Tavily retrieves search results. Quick Scan uses local analysis only. With Auto and a Standard or Deep ceiling, discovery can ask the configured model once for search topics and potential competitors. A separate decision step may use the model later. It is possible for an Auto run to use a model for discovery and finish with a Quick Scan comparison.

Previously, a missing local category could prevent discovery from sending the model any company evidence. A broad homepage heading could also become the model’s assumed buyer requirement. MarketLens now passes the original request, considers a named result even when local category extraction fails, and compares cited offerings against the available evidence. A typed category takes priority. Search hints can guide a query. An inferred category needs its own source. A company’s own stock symbols remain excluded.

## Offline checks

The [graph and transport tests](../tests/test_discovery_scope.py) use invented descriptions and simulated network replies. In three company-only Quick Scan cases, the old logic preferred broad homepage headings and returned empty shortlists. The updated ranking recovered an offering and the two comparison citations for each fixture. A separate test exercised the OpenRouter client using simulated HTTP responses. Each of the three runs made one structured discovery request, kept the original blank category and stayed within eight simulated searches. No model provider was contacted.

Other tests check explicit buyer categories, unrelated results, missing company evidence, product page paths, publisher exclusions and pricing authority. All 411 offline tests and six archived or synthetic benchmark runs passed. Lint, formatting, static type checking and offline lockfile validation passed.

## Public excerpt replay

The following is a targeted test of evidence processing. Web searches explicitly named the company, category and comparison pair. The local graph then received selected public search excerpts, manually supplied topic hints and no proposed rival names. It selected the rivals from the excerpts. These were not fresh Tavily searches or live OpenRouter responses. The test does not estimate how reliably the provider finds these competitors from just a name.

| Company and category source | Candidate and comparison evidence | Reported confidence |
|---|---|---|
| [CrowdStrike endpoint security](https://www.crowdstrike.com/en-us/platform/endpoint-security/) | SentinelOne appeared in [TechTarget](https://www.techtarget.com/news/SentinelOne-vs-CrowdStrike-EPP-tools-for-the-enterprise/836529/) and [Cynet](https://www.cynet.com/security-foundations/endpoint-security/sentinelone-vs-crowdstrike-how-to-choose/) | Moderate |
| [Baker Hughes oilfield services](https://www.bakerhughes.com/oilfield-services-and-equipment-ofse) | Halliburton appeared in [Houston Oil Companies](https://houstonoilcompanies.com/compare/halliburton-vs-baker-hughes) | Weak |
| [Genesys contact center](https://www.genesys.com/genesys-cloud) | Five9 appeared in [Alium](https://www.alium.io/research/compare/genesys-vs-five9) and [Nextiva](https://www.nextiva.com/blog/five9-vs-genesys.html) | Moderate |

The first replay recognized CrowdStrike. The Baker Hughes and Genesys pages had product paths outside the former list of overview paths. Allowing branded product headings on a matching site recovered both categories. A single branded product page still cannot confirm a website for price research. One comparison alone leaves the Baker Hughes candidate weak. Publisher bias, incomplete snippets, ambiguous companies and multiple business lines remain limitations.
