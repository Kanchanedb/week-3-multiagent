# EDB and Databricks discovery check

**MarketLens 1.5.2 · 25 December 2026**

The earlier matcher returned no rivals for either target on the public excerpts below. Changing only the matcher and product rules returned one candidate for EDB and three for Databricks. These results show what MarketLens could extract from these particular excerpts. The original search responses and exact inputs from the reported failures were unavailable.

## Public excerpts replayed locally

Both requests used **Enterprise Customers** in the **United States**. The test took the first ten parsed results from each of two public web queries for each company, kept up to 2,200 characters per excerpt and deduplicated URLs with the application’s normal source parser. Both versions ranked the same excerpts. The search provider for this check was the Codex public web search tool. No account keys were used.

| Target and category | Unique results | V1.5.1 | V1.5.2 | Discovery sources cited in the export |
|---|---:|---|---|---:|
| EDB · enterprise PostgreSQL database | 15 | None | Percona | 3 |
| Databricks · data and AI platform | 17 | None | Snowflake, Google BigQuery, Microsoft Fabric | 8 |

**EDB.** [Percona’s comparison](https://experience.percona.com/postgresql/postgresql-feature-comparison/) explicitly presents its offering as an alternative to EDB. [AceMQ’s comparison](https://acemq.com/compare/postgresql-support-providers/) also discusses the providers. MarketLens treated both as vendor evidence. A third result from the Data & Analytics Map appeared in search excerpts, but its full page could not be reopened for verification. Removing this result kept Percona on the list and reduced confidence from moderate to weak. Independent corroboration remains a gap.

**Databricks.** [DB Pro’s comparison](https://www.dbpro.app/blog/databricks-alternatives) covers all three candidates. MarketLens rated each moderate. The excerpts did not establish US availability for all three, and the products cover different parts of a data platform. Verify the required workloads before treating any of them as a replacement.

### Queries

```text
best alternatives to EDB enterprise PostgreSQL database for Enterprise Customers in United States
"EDB" vs competitors EnterpriseDB Postgres managed PostgreSQL support comparison United States
best alternatives to Databricks data and AI platform for Enterprise Customers in United States
"Databricks" vs competitors data lakehouse cloud data warehouse comparison United States
```

## What was checked

The updated workflow replayed the public excerpts through a simulated Tavily client in Auto with Quick Scan as the ceiling. Pricing, feature and news requests returned empty fixtures. The Streamlit test runner displayed the expected target and rivals. The Markdown export included the rival names and links for every discovery citation. No live Tavily or model requests ran. This check establishes neither the ranking of live search results nor the accuracy of a complete vendor briefing.

The [synthetic discovery tests](../tests/test_data_discovery.py) exercise category variants, product lists, direct comparisons, invalid matches, duplicate sources and empty results. The [product tests](../tests/test_data_products.py) cover aliases and shared vendor domains. The [feature tests](../tests/test_data_features.py) check that a buyer task has supporting evidence. Run these offline from the repository root.

```sh
.venv/bin/python -m unittest discover -s tests -p 'test_data*.py'
```
