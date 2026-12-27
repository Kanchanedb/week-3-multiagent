# MarketLens V1.4.1 review

This page preserves the findings and pending checks from V1.4.1 and earlier releases. For current controls, see [setup and research limits](setup.md#research-limits-and-billing-settings). For later live studies and offline checks, see the [evaluation pipeline](evaluation-pipeline.md) and [implementation notes](plan.md).

The [curated briefing](../samples/asana.md), Auto and Deep replays now agree on two explicit Gantt offers and zero verified buyer-positioning statements. Analyst interpretations have their own field and citations. The archived plan text does not establish unlimited ClickUp chart or form usage. Comparable annual totals require positive evidence on the quoted offer. For dated release notes, preserve the change and qualifiers from the saved passage.

The [regression tests](../tests/test_release_141.py) cover incorrect plan evidence, speculative or generic release notes, ranking order and blinded reviewer packets. The [scorecard](../reports/index.html) separates synthetic from archived evidence. See the [method](evaluation.md) and [pending human assessment](../reports/human-evaluation.md) for the limits of these development cases. Live retrieval, real model choices, billing and latency remain unmeasured.

## Earlier reviews

## MarketLens V1.3 quality review

## Cost, latency and reliability

[Runtime regression tests](../tests/test_runtime.py) use simulated Tavily and OpenAI responses with the installed clients. They exercise concurrent reservations, missing and invalid usage, rate and token limits, timeouts, cancellation, refresh failure, cache isolation and the Streamlit controls. The [Deep transport checks](../tests/test_deep_openai.py) also exercise provider-reported tokens on delegated requests. Saved replays retain deterministic activity and omit live billing data.

The [offline benchmark](../benchmarks/offline.py) uses one target, three competitors and four verified fields per product. The two reuse scenarios prefill the session cache outside the timed interval. Both rerun verification. All requests and model turns are simulated with a 75 ms delay. The medians below use three measured runs per scenario after a warm-up.

| Scenario | New searches | Reused searches | Model calls | Covered fields | Median |
|---|---:|---:|---:|---:|---:|
| Auto, initial scan | 14 | 0 | 0 | 16 | 327 ms |
| Quick Scan | 14 | 0 | 0 | 16 | 333 ms |
| Auto, update news | 4 | 10 | 0 | 16 | 91 ms |
| Auto, verify all cached results again | 0 | 14 | 0 | 16 | 14 ms |
| Auto, one missing price | 15 | 0 | 4 | 16 | 759 ms |
| Deep Research | 14 | 0 | 17 | 16 | 1,147 ms |

The targeted investigation added one verified pricing field. Deep Research and the full Auto scan had equal field coverage in this fixture. Results describe local orchestration overhead and simulated work. Live timing, prices and the value of model interpretation still need a funded evaluation.

Run `uv run --locked python -m benchmarks.offline --delay-ms 75 --runs 3` to reproduce the comparison. Use the [operator guide](../README.md#time-and-spending-limits) for deadlines, cache lifetimes and pricing assumptions.

### Reporting boundaries

- The spending ledger belongs to one live graph. It uses Decimal amounts and user-entered rates. It charges search attempts at the configured rate and treats all input tokens at the full input rate. Unreported model usage stays unconfirmed. Provider discounts, taxes and account-wide traffic are outside the estimate.
- The deadline covers new provider dispatch and waiting for replies. Already dispatched work may finish after cancellation. Late responses cannot add citations or overwrite the report. Local verification, SDK initialization and UI rendering can add time. The recorded stage timings cover graph execution through briefing assembly.
- Evidence gain compares verified fields before and after the optional post-verification work. The initial manual pass includes any worker-level retry. Coverage is separate from research accuracy, market ranking and the quality of strategic recommendations.

## V1.2 quality review

## Research accuracy and trust

The [regression suite](../tests/test_trust.py) exercises synthetic failures found during an independent review. All checks run locally before publication and use existing search results. Search and model ceilings are unchanged.

| Failure | V1.2 behavior | Remaining boundary |
|---|---|---|
| A sibling product on an official domain supplied the wrong price, feature or news | Check approved aliases, product paths, subdomains, titles and passages. A conflicting sibling name can invalidate a vendor heading. Unregistered products on known shared domains require a matching name. | The [product families](../marketlens/products.py) are explicit. Extend them for additional shared hosts and aliases. |
| A negated capability plus an unrelated affirmative feature could qualify a rival | Check complete passages for the requested capability across eligible product and plan sources, including after follow-up. Apply the same [clause checks](../marketlens/capabilities.py) across modes. Supported products qualify for consideration, unsupported products are excluded, and unverified products receive conditional guidance only. Investigate conflicting assertions with citations to both. | Conservative English phrase matching can miss synonyms and complex qualifiers. Product support still needs confirmation on the requested plan. |
| Minor wording changes concealed conflicting rates | Match product and tier, currency and region, unit and quantity, quoted period and billing terms, promotion, effective date, URL scope and remaining restrictions. Withhold disputed prices and totals. Link both offers in the comparison and exports. | Ambiguous rates, multi-price passages and unmatched terms can escape comparison. No currency conversion or inferred savings. |
| Sibling hosts and syndicated snippets inflated confidence | Group related hosts and normalized copies, including chains of republication. Label known vendor evidence separately. Vendor claims and their copies cannot corroborate an independent source. | Publisher grouping uses common country-code suffixes. It cannot identify every ownership relationship, custom domain or paraphrased copy. |

Positioning now accepts short, explicit audience statements and rejects feature lists that omit a buyer or value proposition. Both archived replays still lack sufficient positioning evidence for all four products. They establish explicit support for the requested wording “Gantt charts” for two products. Related terms such as “Gantt planning” remain unverified. The editor-reviewed sample and earlier Tavily capture are preserved separately.

The coverage line describes the entire report, including the target. It counts current citations within the reporting window for news. Capability findings in new JSON reports include the supporting passages and source IDs under each profile’s `requirement`. The added checks require no new provider calls. Funded quality, latency and cost evaluation remains open.

## Earlier V1.1 review

## Competitive Workspace checks

The workspace tests exercise all four saved briefings, including the two graph replays. The [data tests](../tests/test_workspace_data.py) check offer arithmetic, the baseline, the identity of the selected rival, rejected price sources and the original exports. The [markup tests](../tests/test_workspace.py) check that source buttons resolve, malicious snippets remain inert and missing evidence stays visible. [Control tests](../tests/test_controls.py) cover copying scope without extending spending permissions. The twelve [industry and mode combinations](../tests/test_sectors.py) also render the workspace from the actual graph result.

For browser acceptance, toggle both prices, choose each rival, inspect a profile and a source, dismiss them with Escape, switch recommendations and review the decision criteria. Verify two visible products on phones. Load each archive and replay, then compare both downloads with its original Markdown and schema-normalized JSON. Test the zero-model ceiling and **Use this scope** without submitting a paid run.

## Auto routing and cost controls

The V1 review below addressed repeated queries, redundant model turns, weak evidence checks and lost results. V1.1 adds an evidence-based depth decision. [ADR 002](ADR-002-auto-research.md) sets an outer allowance of five Standard model calls. In Auto, the initial local extraction makes four of those calls unnecessary. V1.1 enforces one comparison request at most on this path. Pinned Standard retains its separate five-call allowance.

The [offline benchmark](../benchmarks/offline.py) uses real LangGraph orchestration, scripted SDK responses and local search fixtures. Each case ran once to warm up and five more times with a 75 ms simulated delay per provider attempt. These medians describe this test environment. They do not estimate live charges or network latency.

| Scenario | Searches | Model calls | Elapsed time |
|---|---:|---:|---:|
| Auto, ordinary landscape | 14 | 0 | 364 ms |
| Manual Quick, same landscape | 14 | 0 | 364 ms |
| Auto, strategic decision with one missing target offer | 15 | 4 | 850 ms |
| Manual Deep, ordinary landscape | 14 | 17 | 1,057 ms |

The third case intentionally withholds one verified price on the first pass. It uses one company specialist and one comparison specialist. It exercises different evidence and a different objective from the fourth case. The measurements do not support a percentage savings claim across those two scenarios.

| Review finding | Change and evidence |
|---|---|
| Repeating discovery or extraction on escalation wastes provider calls. | [Auto graph tests](../tests/test_auto.py) assert a single shortlist, stable target feature references, one new query for one missing offer, and zero Standard calls before Deep. |
| A score can recommend more work than the facts justify. | [Routing tests](../tests/test_routing.py) distinguish explicit complexity, useful interpretation, missing sources, insufficient product evidence and objective-specific gaps. The graph skips a final model comparison when no useful interpretation remains. |
| A rate could be chosen from competing official pages. A US dollar prefix could imply a market. | The verified conflict references stay in the register and beside the gap. The price and its terms are withheld. [Pricing tests](../tests/test_evidence_review.py) check that currency prefixes do not prove geography. |
| A failed promotion could lose verified work or misreport cost. | Both paid paths face simulated HTTP 429 errors. One failed request is counted and the graph returns the checked evidence without a restart. [Delegation tests](../tests/test_targeted.py) cover concurrent duplicate requests, malicious tool arguments, source scope and exhausted budgets. |
| A cached Auto result could be mistaken for a manual choice. | [Streamlit tests](../tests/test_app.py) cover requested mode, objective, ceiling, session isolation, explicit refresh, historical reports and both offline replays. Browser checks compare downloaded Markdown and JSON to the saved examples and inspect 1,420-pixel desktop and 390-pixel mobile layouts. |

The test fixtures measure adherence to the routing rules. They cannot determine how often those decisions match an analyst's judgment in the real market. The score bands remain provisional. For a future funded evaluation, independently label scopes where additional investigation could change the decision. Record unnecessary escalations, missed material gaps, citation accuracy, request and token counts, elapsed time and charges.

## Historical V1 measurements

The [offline benchmark](../benchmarks/offline.py) ran on the same machine before and after the changes. Each configuration used one warm-up and five measured runs. Every simulated model or search request took 75 ms, in addition to local processing. The synthetic data covers an Asana baseline and three competing products, with prices and features on all four.

| Measurement | Previous V1 | Reviewed V1 | Change |
|---|---:|---:|---:|
| Tavily-only median elapsed time | 421 ms | 361 ms | 14% lower |
| Deep Agents median elapsed time | 1,406 ms | 1,180 ms | 16% lower |
| Deep Agents model requests | 29 | 17 | 41% fewer |
| Deep Agents message content | 57,732 characters | 18,021 characters | 69% less |
| Basic searches per full run | 14 | 14 | Same coverage |
| Specialist assignments in the replay | 6 | 6 | Same delegation |

Message length counts the string representation of message content sent to the scripted model. It excludes tool schemas, response tokens and billing details. Timings depend on the simulated delay, machine and scheduler. These results do not establish live speed, model accuracy or dollar savings. Real model behavior can take more or fewer turns.

Run the current benchmark from the extracted project with `uv run --locked python -m benchmarks.offline --delay-ms 75 --runs 5`. It uses the actual graphs with local model and Tavily responses. Compare counts first. Timing variations of a few milliseconds are expected.

## Historical evidence check

The revised Tavily-only workflow was also exercised against the 14 previously captured responses behind the [saved Asana report](../samples/asana-tavily.md). All 14 queries matched the earlier request set. The replay produced the same three rivals in the same order, the same 28 cited sources, the same executive recommendation and the same gaps for ClickUp pricing and Trello news. No raw provider payloads are in the submission.

## Findings and fixes

| Original behavior | Change | Evidence |
|---|---|---|
| The supervisor and specialists could pay for closing messages after tool receipts had already determined completion. The planner instructions were repeated across company jobs. | LangChain hooks end completed loops. Only discovery exposes planning. Workers see short previews and can retrieve complete returned excerpts by ID. | [Agent tests](../tests/test_autonomous.py) and [transport tests](../tests/test_deep_openai.py) |
| Repeated submission could trigger another paid run, even with identical settings. | The current session may reuse its latest successful live report for ten minutes. Same-day scope and mode must match. A separate Refresh control explicitly starts a new run. Partial provider failures remain eligible for retry. | [Interface tests](../tests/test_app.py) |
| Independent searches waited on each other and each request created a new HTTP session. | A pool of up to four workers reuses connections. Identical requests in one run share results. Unrecognized vendor domains skip price searches that cannot pass the official-page rule. | [Provider tests](../tests/test_provider.py) |
| A second discovery failure could discard the first result. A quota error could leave more requests queued. | Retain each successful response, count failed attempts, stop queued calls on a terminal provider error and distinguish partial runs from missing facts. Already dispatched requests may finish. | [Provider tests](../tests/test_provider.py) and [workflow review](../tests/test_review.py) |
| A fragment could hide a negation, promotion condition or the product being discussed. A discount could be misread as a price. | Require complete supported passages, matched products, official offer pages and relevant dated headlines. Check quantity limits, unit and cadence. Only verified affirmative features can support a switch. | [Evidence regression tests](../tests/test_evidence_review.py) |
| A bad OpenAI selection could erase valid source evidence. | Recheck absent fields locally and disclose recoveries. Skip unsupported synthesis. Keep provider diagnostics and credentials outside reports. | [Workflow review](../tests/test_review.py) |
| Provider counts were absent outside Deep Agents. | Show counts and limits in Streamlit, Markdown and JSON for new live runs. Saved reports without activity remain readable. | [Interface tests](../tests/test_app.py) |
| Coding checks were manual. | The locked quality dependency group includes Ruff and mypy. See the [repeatable commands](../README.md#interpret-and-verify). | The original V1 suite passed 125 tests. Ruff lint, formatting, mypy and dependency compatibility checks passed. |

## Operational choices

- Start with **Auto**. Set a Quick ceiling for zero model calls. Pin **Standard Research** for model-assisted selection within each profile. Use **Deep Research** for a delegated investigation. Follow-up is always opt-in.
- The limits apply to one run. Separate sessions can spend against the same provider account. A shared deployment would need a central account budget and access controls.
- The product vocabulary is strongest for project management, online stores and vacation rentals. Unknown brands can qualify through comparison evidence. Missing official domain mapping keeps their prices unverified. A cited passage supports the report's wording, but may still be incomplete or out of date.
- The price and capability filters favor precision. Review flagged offers manually before using them in a procurement or pricing decision.

## Remaining live acceptance check

The project includes a captioned recording, a ZIP, curated and saved Tavily examples, and Auto and scripted Deep Agents replays. The [industry tests](../tests/test_sectors.py) exercise all four modes for Asana, Shopify and Airbnb with simulated responses. No live API credits were spent on this review.

After API quota is available, follow the [connection guide](setup.md). Start with an Auto run capped at Standard. Record wall time, actual searches and model turns, token consumption and provider charges. Inspect the target and rival citations, offer conditions, dates, switching rationale, counterargument and proposed customer test. Compare like-for-like scopes in a separately budgeted Deep run if needed. Confirm the exported JSON and Markdown agree before calling live validation complete.
