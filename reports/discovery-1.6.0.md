# MarketLens 1.6.0 discovery checks

**25 December 2026 · Offline verification**

A Blitzy run originally reported 17 comparison-like results among 19 pages and no eligible competitors. We did not have the original Tavily responses. We checked whether the updated workflow can recover additional candidates when useful evidence is available and whether it still withholds unsupported claims.

## Previously collected public excerpts

We replayed saved public web search excerpts through the Tavily adapter with its network calls replaced. Each run used **Auto with a Quick Scan ceiling**, eight simulated searches and zero model calls. We used **enterprise customers** and assumed **United States**. Each shortlist appeared under the correct target in the Streamlit test runner. The Markdown included all rival citation links and the JSON round-tripped through the briefing schema.

| Scope | Evidence supplied | Returned shortlist | Remaining uncertainty |
|---|---|---|---|
| EDB · enterprise PostgreSQL database | [Earlier comparison excerpts](data-discovery-2026-12-25.md), additional lookup empty | Percona · moderate, direct | Only one outside comparison supported the match. The excerpts left enterprise buyer fit unconfirmed. |
| Databricks · data and AI platform | [Earlier comparison excerpts](data-discovery-2026-12-25.md) | Snowflake, Google BigQuery, Microsoft Fabric · moderate, direct | The sources left US availability unconfirmed. |
| blitzy · AI SDLC | [Earlier expanded search](blitzy-2026-12-25.md), additional lookup empty | Claude Code, OpenAI Codex · weak, indirect | One comparison described a different approach. Neither was eligible to lead a switching recommendation. |
| blitzy · AI SDLC | Same initial excerpts plus a saved search about AI coding assistants and agents | Devin, Factory.ai, Cursor · moderate, direct | The comparisons establish task overlap. Full lifecycle coverage and US applicability still need review. |

The fourth replay supplied a result set collected with **different wording** for the additional search. The application generated the query below. The replay demonstrates how new evidence changes the ranking. A live provider might return different pages.

```text
"blitzy" competitors AI coding assistants and agents United States enterprise customers alternative comparison
```

The additional sample included excerpts from [AI Tech Scene](https://www.aitechscene.com/companies/blitzy), [Sacra](https://sacra.com/c/blitzy/) and [Akta](https://akta.pro/company-profiles/00008v8/blitzy). The [earlier Blitzy check](blitzy-2026-12-25.md) describes the original samples. These pages were not independently rechecked for this release. The replay used saved Blitzy product excerpts and empty fixtures for the other product searches. No price or purchasing recommendation was validated. Raw search responses are excluded from the repository.

## Synthetic tests

The following tests run locally with invented evidence and simulated provider responses. They exercise separate parts of the workflow.

| Check | Observed result |
|---|---|
| [Unfamiliar product and company identity](../tests/test_adaptive.py) | Local parsing alone missed the synthetic product soundloop. A planner proposal plus two comparison sites recovered it. The graph used ten search attempts and one discovery request. A conflicting host in a separate test suppressed pricing. |
| [Sparse markets](../tests/test_adaptive.py) | An empty Blitzy result set triggered a new query. Only returned excerpts qualified a candidate. In a separate EDB fixture the additional source supplied missing audience evidence. |
| [Proposal validation](../tests/test_discovery.py) and [domain checks](../tests/test_identity.py) | Invented citations, unrelated tasks, untrusted operators, duplicate claims and conflicting domains failed the corresponding checks. |
| [Provider paths](../tests/test_planner_transport.py) | For the two-product fixture both simulated providers used two requests in Auto and four in manual Standard. A simulated 429 during discovery stopped further model requests, including Deep escalation. |
| [Search allocation](../tests/test_sectors.py) | Four-company Quick runs used eight searches including all four feature requests. Standard and Deep fixtures used 14 of 15 and 14 of 25. Opt-in follow-up uses any remaining allowance. |

To reproduce the automated checks, run these commands from the project root. The earlier public samples and the six archived or synthetic benchmark runs are separate evaluations.

```sh
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m benchmarks.evaluate --check
python3 docs/history/check.py
```

No Tavily account requests, model generation, new authentication checks or independent buyer reviews were performed for this release.
