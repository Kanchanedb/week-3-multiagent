# Context.dev search and page reading

25 December 2026 · MarketLens 1.10.0

**Both approved requests succeeded.** Context.dev reported three credits. The two calls tested access and evidence handling. A full live competitor briefing would need additional research.

## Live measurement

The user approved a single Zscaler search and a single public Zscaler product page read. The checks used the local Context.dev key through [the client](../marketlens/context_dev.py). There were no retries, Exa, Tavily or model calls.

| Operation | Response | Provider-reported credits |
|---|---|---:|
| Web search with highlights for `Zscaler security platform alternatives for enterprise customers` | HTTP 200. All eight results passed public link and excerpt checks. | 2 |
| Markdown read of [Zscaler’s Security Service Edge page](https://www.zscaler.com/products-and-solutions/security-service-edge-sse) | HTTP 200. The requested URL passed the destination checks and returned 7,736 characters of Markdown. | 1 |

The product URL was supplied separately for the authorized check. It was outside this search’s eight results. An app run can read only a screened result from a matching search. [Provider pricing](https://docs.context.dev/account/credits) explains the difference between requests and credits. Actual billing depends on the account.

## Offline replay of the live responses

The replay used `zscaler`, category `security platform` and audience `enterprise`. With further searches and model calls disabled, the local ranker found no verified competitor in the eight excerpts. Adding the separately retrieved product page identified Security Service Edge as an offering. It still left the shortlist empty. The page did not establish an official domain for pricing. A rival’s appearance on a list alone cannot verify that it performs the same task for the buyer.

This check used different evidence from the [earlier Exa replay](zscaler-2026-12-25.md). It does not compare provider quality. Neither raw responses nor account details are included in the repository.

## Simulated workflows and local validation

- [Synthetic research tests](../tests/test_context_research.py) cover an invented supplier, Windglass. Two independent comparisons refer to a product abbreviation. Reading a matching company page supplies the context to rank FleetPath. Other tests check opt-in, shared limits, failures, ticker preservation, category drift and cache reuse.
- [Transport fixtures](../tests/test_context_transport.py) check endpoint selection, date and domain filters, unusable content, destination changes and redacted errors. [Budget tests](../tests/test_context_budget.py) exercise concurrent admissions, charged failures, credit receipts and spending limits. [Streamlit tests](../tests/test_context_controls.py) check opt-in and provider switches using a simulated worker.
- The offline suite passed all 539 tests. Six existing benchmark runs across Auto and Deep passed. Those benchmarks use archived fixtures and scripted models. Ruff checks, formatting, mypy and the offline dependency lock check passed.
- The running local Streamlit server returned HTTP 200 for its homepage and health endpoint. A new session exposed all three providers. Selecting Context.dev displayed the unchecked page-read option. The session did not submit research.
