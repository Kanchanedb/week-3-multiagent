# Adaptive search audit

**MarketLens 1.7.1 · 25 December 2026**

## Baker Hughes

A user reported seeing BKR as a competitor of Baker Hughes. [Baker Hughes investor relations](https://investors.bakerhughes.com/stock-info/default.aspx) identifies BKR as the company's Nasdaq symbol. This public reference verifies the identity. The original search payload was unavailable.

The failure was reproducible with synthetic evidence. A comparison named BKR and described oilfield services. A separate result tied BKR to Baker Hughes. The old ranking logic accepted the comparison because it checked for a matching task and a different name without resolving the stock symbol.

[Issuer matching](../marketlens/entities.py) now checks the relationship between a name and an exchange listing, ticker statement or adjacent short form. The evidence is local to one run. A later search can overturn an earlier candidate. The briefing cites the link in Discovery notes. A company represented by capital letters can still compete.

## What is fixed in the code

| Area | Current behavior |
|---|---|
| Companies and markets | The supplied category takes priority. Otherwise a public company description or corroborated outside descriptions can establish the category. Blitzy, EDB and Databricks no longer determine category selection by name. |
| Rival selection | There is no predefined shortlist or per-industry list of forbidden competitors. A competitor needs a shared task and comparison evidence. A potential peer needs two independent supplier descriptions. |
| Name and website hints | A directory helps recognize products in the text. Alias spellings such as EDB and EnterpriseDB, rules for several products on one site, known vendor publishers and some pricing paths remain configured. A conflicting confirmed business requires disambiguation. |
| Language | Local rules recognize common buying tasks, legal forms, exchanges, headings and negation. They favor English. Capitalization and phrasing can still cause missed matches. |
| Scope and cost | Reports have up to three rivals. Quick, Standard and Deep allow at most 8, 15 and 25 searches. The user can lower the cap. Checking an unexplained abbreviation can displace a broader discovery query. |
| Examples | The Asana example, its editorial presentation and offline replays remain fixed. The live form starts with blank scope fields. The zero-argument Python request retains example defaults. |

See [ranking and provider queries](../marketlens/search.py), [product attribution](../marketlens/products.py), [company resolution](../marketlens/target.py) and [the discovery workflow](../marketlens/intelligence.py).

## Verification

All 404 offline tests passed on 25 December 2026. Six archived or synthetic benchmark runs passed. Lint, formatting, type checking and the offline lockfile check passed. The local Streamlit server returned a healthy status. No live Tavily search or model request was made for this release.

| Evidence | Observed result |
|---|---|
| [Synthetic workflow and Streamlit submission](../tests/test_ticker_workflow.py) | The company-only form displayed SLB, Halliburton and Weatherford from simulated comparisons. BKR appeared in the explanation with an issuer citation. When the listing was available initially, no separate BKR query ran. A separate fixture needed a single identity lookup. |
| [Synthetic issuer and scope checks](../tests/test_entities.py) | A second issuer, legal suffixes, other companies’ exchange labels, duplicate URLs, model suggestions and evidence first returned during product research were checked. Generic suppliers ending in Services qualified with separate evidence of their work. |
| [Synthetic company profile checks](../tests/test_generic_profiles.py) | Recognized oil and gas offerings, rejected a company’s own site as independent corroboration and distinguished a verified namesake from a directory entry. |
| [Archived database and analytics excerpts](data-discovery-2026-12-25.md) | Replaying these excerpts returned Percona for EDB, and Snowflake, Google BigQuery and Microsoft Fabric for Databricks. |
| [Archived AI development excerpts](discovery-1.6.0.md) | Blitzy with AI SDLC and enterprise customers returned two weak indirect matches in the initial sample. Adding saved results from a related query produced three moderate direct matches. Streamlit, Markdown and JSON checks passed for both samples. |

The synthetic shortlists test software behavior. They do not establish that those firms are the best competitors for a buyer. The excerpt replays use saved results from earlier queries. Live retrieval coverage and independent buyer review remain open. When a source omits the relationship or uses an unfamiliar format, a ticker can still be ambiguous.
