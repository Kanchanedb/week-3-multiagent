# Asana Deep Research · before and after

**26 December 2026 · Exa · OpenRouter `openai/gpt-4.1-mini`**

[Evaluation pipeline](../docs/evaluation-pipeline.md) · [Original study](asana-exa-deep-2026-12-26.md) · [Portable results and events](asana-exa-rerun-2026-12-26.json)

**All four company workers supplied usable evidence and the comparison specialist selected monday.com.** The final run passed 13 applicable trajectory checks with no warnings. Model calls fell from 26 to 17 and tools from 48 to 22. Exa requests increased from 11 to 16. The run finished about 11 seconds sooner and reported $0.0337 more in provider charges than the original.

## What the buyer can conclude

The original ranking was ClickUp, Wrike, monday.com. The final ranking was **monday.com, Smartsheet, Wrike**. Discovery was live each time. Smartsheet replaced ClickUp, so a missing company has no directly comparable final worker score. The result supports a product trial. It gives no verified ten-seat savings estimate.

| Finding | Baseline | Final | Evidence and limits |
|---|---|---|---|
| Workers with screened product evidence | 3/4 | 4/4 | All four workers had started in both runs. |
| Product-level Gantt support | 2/4 | 4/4 | [Asana](https://asana.com/features/project-management), [monday.com](https://monday.com/features/gantt), [Smartsheet](https://www.smartsheet.com/project-management) and [Wrike](https://www.wrike.com/features/gantt-chart/). Confirm the particular plan separately. |
| Pricing field populated | 2/4 | 3/4 | One original field mistook a feature value for a price. Final evidence includes [Asana Starter](https://asana.com/pricing), [monday.com Basic](https://monday.com/pricing) and [Wrike Team](https://www.wrike.com/project-management-office/pricing/). Smartsheet’s rate remains unverified. |
| Features / positioning / dated news | 3/4 · 3/4 · 2/4 | 4/4 · 3/4 · 4/4 | monday.com’s buyer positioning remains unverified. |
| Accepted autonomous comparison | 0 | 1 | The original rules-based fallback favored ClickUp. The final specialist submitted verified feature references for monday.com and Asana. |

The [monday.com product page](https://monday.com/features/gantt) establishes the feature at product level. The [published pricing page](https://monday.com/pricing) supplied a Basic seat rate. Those two facts alone cannot establish that Basic includes Gantt. Confirm plan eligibility, currency, renewal and the ten-seat quote before switching.

## Every live attempt

MarketLens used the same public request, provider, model, 30-day news window and limits for each run. The buyer was a US team of ten needing Gantt charts. The request allowed gap searches. Each run started without a cache and had a 300-second deadline, 25 searches, 36 model calls and 48 tools available. Intermediate builds were evaluated during the repair. Only the last run used all released fixes.

| Briefing | Trace prefix | Status | Checks under current rules | Models | Tools | Exa | Seconds | Receipts (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline | `7e488a48369d` | partial | 9 pass · 5 review | 26 | 48 | 11 | 37.18 | 0.0904732 |
| First rerun | `a8fedc6e9206` | partial | 11 pass · 2 review | 16 | 24 | 14 | 29.84 | 0.1062552 |
| Second rerun | `c2501f23bd71` | partial | 10 pass · 4 review | 15 | 19 | 11 | 22.08 | 0.0861512 |
| Final rerun | `456b31bae83c` | complete | 13 pass · 0 review | 17 | 22 | 16 | 26.19 | 0.1241388 |

- **First rerun.** All four company workers retrieved results. Two requested duplicate features and news calls in parallel. The comparison was accepted, but four tools were rejected. The next revision limited each task to one subject and combined same-topic proposals before dispatch.
- **Second rerun.** The original three rivals reappeared. ClickUp’s real plan price and Wrike’s Gantt support were recovered. The supervisor proposed a batch of three calls for monday.com and the original delegation guard rejected it. The trace excluded the arguments, so the exact role strings are unknown.
- **Failed start between the second and final briefings.** Trace `85b6a62dc75c` stopped on the first OpenRouter model step before any Exa search. There was no briefing or cost receipt. The next build removed the provider-specific parallel-call option and enforced one delegation locally. The trace cannot establish the exact provider failure.
- **Final rerun.** The guard removed 11 redundant supervisor proposals before dispatching the four company assignments. There were no rejected or failed dispatches. The 16 successful Exa lookups included two graph-owned gap searches.

The three new briefings reported **$0.3165452** in total. The failed start has unknown billing and is excluded. The final run alone reported $0.112 from Exa and $0.0121388 from OpenRouter. These sums use provider receipts. The app’s conservative budget ledger is separate.

## Agent activity

Values run from baseline to final. A dot means the step was absent. A zero means it ran without that activity. A failed supervisor tool is a delegated task that ended unsuccessfully. The baseline also had two model guard stops outside the count of 21 rejected tools.

| Actor or step | Model calls | Tools | Rejected tools | Failed tools | Exa calls |
| --- | --- | --- | --- | --- | --- |
| Supervisor | 7 → 7 | 7 → 7 | 0 → 0 | 2 → 0 | 0 → 0 |
| Discovery | 1 → 1 | 2 → 2 | 0 → 0 | 0 → 0 | 2 → 2 |
| Asana | 4 → 2 | 5 → 3 | 2 → 0 | 0 → 0 | 2 → 3 |
| ClickUp | 3 → · | 4 → · | 1 → · | 0 → · | 3 → · |
| Wrike | 2 → 2 | 3 → 3 | 0 → 0 | 0 → 0 | 3 → 3 |
| monday.com | 6 → 2 | 18 → 3 | 17 → 0 | 0 → 0 | 0 → 3 |
| Smartsheet | · → 2 | · → 3 | · → 0 | · → 0 | · → 3 |
| Comparison | 3 → 1 | 9 → 1 | 1 → 0 | 0 → 0 | 0 → 0 |
| Wrike gap | 0 → · | 0 → · | 0 → · | 0 → · | 1 → · |
| monday.com gap | · → 0 | · → 0 | · → 0 | · → 0 | · → 1 |
| Smartsheet gap | · → 0 | · → 0 | · → 0 | · → 0 | · → 1 |
| **All** | 26 → 17 | 48 → 22 | 21 → 0 | 2 → 0 | 11 → 16 |

Company rows are the delegated workers. Gap rows are direct graph searches inside the research stage. They consume search capacity independently of agent tools. The subsequent routing stage had no further investigations to schedule.

## Retrieval quality across agents

Subject match is the share of screened result appearances naming the assigned company. Retention is the share of distinct passages found in the final source register. A dash means there was no retrieval denominator. Neither percentage measures relevance precision, recall or claim correctness.

| Actor or step | Match before | Match after | Retention before | Retention after |
| --- | --- | --- | --- | --- |
| Supervisor | — | — | — | — |
| Discovery | 19/20 (95%) | 20/20 (100%) | 8/20 (40%) | 4/20 (20%) |
| Asana | 10/10 (100%) | 15/15 (100%) | 4/10 (40%) | 7/15 (46.7%) |
| ClickUp | 15/15 (100%) | Absent | 7/15 (46.7%) | Absent |
| Wrike | 15/15 (100%) | 15/15 (100%) | 4/15 (26.7%) | 6/15 (40%) |
| monday.com | — | 15/15 (100%) | — | 4/15 (26.7%) |
| Smartsheet | Absent | 15/15 (100%) | Absent | 4/15 (26.7%) |
| Comparison | — | — | — | — |
| Wrike gap | 5/5 (100%) | Absent | 0/5 (0%) | Absent |
| monday.com gap | Absent | 5/5 (100%) | Absent | 0/5 (0%) |
| Smartsheet gap | Absent | 5/5 (100%) | Absent | 0/5 (0%) |
| **All** | 64/65 (98.5%) | 90/90 (100%) | 23/65 (35.4%) | 25/90 (27.8%) |

**Retention fell by 7.6 percentage points.** Discovery retained four fewer passages. The company workers retained six more, rising from 15/40 to 21/60. Direct gap searches retained none in either run. Across all steps, the register gained two passages while Exa returned 25 more. The final discovery query at event 12 and gap searches at 61 and 62 contributed no retained passages. Evaluate those queries against labeled evidence before drawing conclusions about relevance.

## Trajectory checks on the same rubric

The original recorder reported **9 passes and 3 warnings**. Applying V1.12.1 to the untouched baseline also flags the empty monday.com handoff and missing validated comparison. This gives **9 passes and 5 warnings**. The final run passed every check that applied. Interrupted steps only appear when an incident occurs. No check failed on either briefing.

| Check | Before | After | Final observation |
| --- | --- | --- | --- |
| Input scope | pass | pass | Submitted scope preserved. |
| Tool permissions | warn | pass | 22 dispatches · 0 unmatched · 0 unexecuted · 0 blocked actions or batches. |
| Assignment boundaries | pass | pass | 6 specialist assignments · 0 calls outside their assigned role or company. |
| Search topic overlap | pass | pass | 14 agent queries share terms with their topic or scope. |
| Interrupted steps | warn | No incident | No failed, blocked or unfinished step triggered this check. |
| Completion | warn | pass | Briefing produced. |
| Graph order | pass | pass | discover → research → screen → analysis → verify → route → compile |
| Routing | pass | pass | Deep Research · 0 planned follow-ups · Deep Research ceiling. |
| Worker coverage | pass | pass | 4 workers for 4 expected subjects. |
| Evidence handoffs | pass | pass | 4 analysis packets match screened inputs. |
| Screened evidence | warn | pass | 4/4 initial analysis packets contain evidence. |
| Comparison evidence | warn | pass | One supported comparison submitted. |
| Citation ownership | pass | pass | 0 product claims outside assigned evidence · 0 unresolved decision references. |
| Request limits | pass | pass | 16/25 search requests · 17/36 model calls · 22/48 tools. |

## What changed and how it was tested

- [Query validation](../marketlens/search.py) removes only an exact assigned curated dotted brand and a matching relative news window before strict term validation. Credential, operator, host, length and date restrictions remain in place. The original declined phrases were redacted. The regression inputs are synthetic.
- [Delegation](../marketlens/autonomous.py) gives a worker one subject and a seven-tool allowance. Invalid ordinary searches have one correction opportunity. A targeted gap still has one attempt. The [guard](../marketlens/guard.py) inspects the full batch before combining multiple proposals for the same authorized specialist or company topic. Unauthorized roles reject the batch. The comparison specialist receives eligible product-reference pairs and every submission still passes citation validation.
- [Pricing](../marketlens/pricing.py) rejects quota values, keeps an offer next to its labeled regular price and checks seat bands. Reprocessing the original retained [ClickUp evidence](https://clickup.com/pricing) recovered Core at $9 and a regular $12 per user per month billed yearly. The $20 automation value was excluded. The second live rerun also recovered this offer.
- [Requirement checks](../marketlens/analysis.py) retain whole eligible sentences through 300 characters. [Capability rules](../marketlens/capabilities.py) check ownership and qualifiers. Reprocessing only the original retained passages moved Gantt support from 2/4 to 3/4 through the [Wrike Team description](https://help.wrike.com/hc/en-us/articles/9957874703767-Team). The baseline lacked monday.com product evidence. Rechecking the first rerun’s retained passages raised support from 2/4 to 4/4.
- [Runtime checks](../marketlens/trajectory_checks.py) distinguish started workers, intact transfers and nonempty evidence. [Retrieval scoring](../marketlens/retrieval.py) and the [inspection panel](../marketlens/trace_panel.py) include actors with no lookups and separate graph calls.

## Offline regression results

The same 30 incident test methods ran against the original source snapshot and the final code. A method passes only when all its assertions and subtests pass. These are development regressions, including negative controls and checks for features absent from the original version.

| Test module | V1.12.0 | V1.12.1 |
| --- | --- | --- |
| [test_capability_regressions](../tests/test_capability_regressions.py) | 2/8 | 8/8 |
| [test_deep_regressions](../tests/test_deep_regressions.py) | 3/10 | 10/10 |
| [test_price_regressions](../tests/test_price_regressions.py) | 2/7 | 7/7 |
| [test_search_phrase_regressions](../tests/test_search_phrase_regressions.py) | 1/5 | 5/5 |

**8/30 → 30/30.** The complete test suite passed 618/618. All six golden runs, six trajectory replays, the off-topic search control and six simulated operating scenarios passed. Both routes retained the earlier labeled precision of 39/43 and recall of 39/39 on fixed cases. The [reproduction commands](../docs/evaluation-pipeline.md#asana-regressions) run offline. No separate paid LLM judge, end-user rating or independent human score was collected.

## Query audit

The numbers in the last column refer to the source register of that run. The [portable record](asana-exa-rerun-2026-12-26.json) contains all four briefings’ event summaries and the failed start. It omits provider bodies, query text and raw tool arguments. Full traces and briefings stay in the local Git-ignored archive.

### Before

| Event | Owner | Subject | Topic | Match | Retained | Source numbers |
| --- | --- | --- | --- | --- | --- | --- |
| 11 | competitor-discovery | Asana | discovery | 9/10 (90%) | 4/10 (40%) | 1, 2, 5, 8 |
| 12 | competitor-discovery | Asana | discovery | 10/10 (100%) | 4/10 (40%) | 3, 4, 6, 7 |
| 36 | company-research | Asana | pricing | 5/5 (100%) | 1/5 (20%) | 9 |
| 37 | company-research | Asana | features | 5/5 (100%) | 3/5 (60%) | 10, 11, 12 |
| 41 | company-research | Wrike | news | 5/5 (100%) | 2/5 (40%) | 22, 23 |
| 42 | company-research | Wrike | features | 5/5 (100%) | 2/5 (40%) | 20, 21 |
| 43 | company-research | Wrike | pricing | 5/5 (100%) | 0/5 (0%) | — |
| 47 | company-research | ClickUp | features | 5/5 (100%) | 4/5 (80%) | 14, 15, 16, 17 |
| 48 | company-research | ClickUp | pricing | 5/5 (100%) | 1/5 (20%) | 13 |
| 70 | research | Wrike | pricing | 5/5 (100%) | 0/5 (0%) | — |
| 82 | company-research | ClickUp | news | 5/5 (100%) | 2/5 (40%) | 18, 19 |

### After

| Event | Owner | Subject | Topic | Match | Retained | Source numbers |
| --- | --- | --- | --- | --- | --- | --- |
| 11 | competitor-discovery | Asana | discovery | 10/10 (100%) | 4/10 (40%) | 1, 2, 3, 4 |
| 12 | competitor-discovery | Asana | discovery | 10/10 (100%) | 0/10 (0%) | — |
| 36 | company-research | Asana | features | 5/5 (100%) | 3/5 (60%) | 6, 7, 8 |
| 37 | company-research | Asana | pricing | 5/5 (100%) | 1/5 (20%) | 5 |
| 38 | company-research | Asana | news | 5/5 (100%) | 3/5 (60%) | 9, 10, 25 |
| 42 | company-research | Smartsheet | features | 5/5 (100%) | 2/5 (40%) | 15, 16 |
| 46 | company-research | Smartsheet | pricing | 5/5 (100%) | 0/5 (0%) | — |
| 50 | company-research | Smartsheet | news | 5/5 (100%) | 2/5 (40%) | 17, 18 |
| 51 | company-research | monday.com | features | 5/5 (100%) | 2/5 (40%) | 12, 13 |
| 52 | company-research | monday.com | news | 5/5 (100%) | 1/5 (20%) | 14 |
| 53 | company-research | monday.com | pricing | 5/5 (100%) | 1/5 (20%) | 11 |
| 54 | company-research | Wrike | news | 5/5 (100%) | 2/5 (40%) | 23, 24 |
| 55 | company-research | Wrike | pricing | 5/5 (100%) | 1/5 (20%) | 19 |
| 57 | company-research | Wrike | features | 5/5 (100%) | 3/5 (60%) | 20, 21, 22 |
| 61 | research | Smartsheet | pricing | 5/5 (100%) | 0/5 (0%) | — |
| 62 | research | monday.com | features | 5/5 (100%) | 0/5 (0%) | — |
