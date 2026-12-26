# Company-only search checks

**MarketLens 1.7.0 · 25 December 2026 · Offline**

The live form now requires only the company name. These checks examine how the workflow responds to available evidence. They do not establish how often a search provider will find a particular company.

## Synthetic companies

The [company search suite](../tests/test_company_search.py) uses invented businesses and simulated search replies. It exercises the real research graph, Streamlit form, Markdown export and JSON validation.

| Input or condition | Observed behavior |
|---|---|
| Windglass alone, with a manufacturer’s product page and an about page | The briefing inferred industrial heat pumps and cited the target. It carried no sample company, buyer or geographic assumptions. |
| Two outside publishers described Eastbend making the same product | Eastbend appeared as a potential competitor. The recommendation check excluded it. One source, a syndicated copy, a second page from the same publisher and a vendor claim each failed to establish independent support. |
| Windglass shared by a manufacturer and a Canadian fleet service | The ambiguous request stopped after two simulated searches. A new request specifying Canada selected the service provider and excluded the manufacturer’s evidence. |
| One matching overview with a three-search limit | The description supplied a provisional category. The site remained unconfirmed for pricing. |
| Two independent articles described an airport shuttle service | Both sources supported the category. An additional comparison identified Orbital. No official website was assumed. |
| Planner suggested two topics, one absent from the company’s description | Only the source-backed phrase guided category selection and subsequent searches. |
| No usable target evidence | The workflow requested a product category or market. It did not invent a result. |

Additional tests cover [website identity and legal names](../tests/test_identity.py), [extractive category matching](../tests/test_vocabulary.py) and [form defaults and reuse](../tests/test_app.py).

## Saved public excerpt replay

A separate Auto replay with a Quick Scan ceiling supplied **Blitzy** alone. The simulated adapter mapped the identity query to previously collected [Blitzy product excerpts](blitzy-2026-12-25.md). The comparison queries received the [saved alternative and coding assistant samples](discovery-1.6.0.md), which had been collected with different wording. The branded homepage title supplied the category **AI-Powered Autonomous Software Development Platform**. The workflow returned Devin, Cursor and Factory.ai with moderate evidence. The run used eight simulated searches and zero model requests. Markdown included the category and JSON passed briefing validation.

The saved EDB and Databricks samples were also replayed with explicit US enterprise scopes. EDB retained Percona. Databricks retained Snowflake, Google BigQuery and Microsoft Fabric. The test runner checked the target, shortlist, Markdown links and JSON for these replays.

These results measure extraction on saved text. No live provider requests or independent buyer evaluations were made for this release. English-language evidence is best supported. Sparse, conflicting, multilingual or ambiguous descriptions may require additional user context.

## Reproduce the automated checks

Run these commands from the project root. The raw public search samples are excluded from the repository. The six archived and synthetic benchmarks are separate from the public excerpt replays.

```sh
.venv/bin/python -m unittest tests.test_company_search tests.test_vocabulary tests.test_identity
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m benchmarks.evaluate --check
python3 docs/history/check.py
```
