# Asana alternatives · Live Exa Deep Research

**26 December 2026 · MarketLens 1.12.0 · Partial briefing**

[Evaluation pipeline](../docs/evaluation-pipeline.md) · [Checks, scores and 111 events in JSON](asana-exa-deep-2026-12-26.json) · [Metric definitions](../docs/trajectory-evaluations.md#interpret-the-scores)

**Test ClickUp Core first and keep Wrike Team in the comparison.** The search found evidence for both. The final briefing missed Wrike’s Gantt support and misread a ClickUp feature value as pricing. It did not establish a ten-seat cost advantage. The monday.com worker returned no product evidence, so its third place reflects discovery evidence alone.

## Scope and provenance

This was one fresh, manual Deep Research run. The question specified Asana alternatives and Exa. To make the comparison concrete, the run used the repo’s example buyer scope of a US project team with ten seats needing Gantt charts. It used a 30-day news window and allowed one extra search per company for a material gap. No sample evidence or cached searches were used.

| Run record | Observation |
|---|---|
| Start and duration | 17:05:57 UTC · 37.18 seconds · 300-second deadline |
| Trace and briefing prefixes | `7e488a48369d` · `a95cd0ed6f32` |
| Requested and executed | Deep Research · Exa · OpenRouter `openai/gpt-4.1-mini` |
| Provider activity | 11/25 searches · 26/36 model calls · 32,491 input and 2,722 output tokens |
| Provider receipts | Exa $0.0770000 + OpenRouter $0.0134732 = **$0.0904732** |
| MarketLens accounting | $0.0943516 conservative estimate. The [ledger](../marketlens/runtime.py) uses the higher of the configured token estimate and receipt for each model call. |
| Local execution | 48/48 tool dispatches · 6 delegations · 111 trace events · no truncation |
| Assessment | 9 checks passed · 3 warnings · 0 failed checks · 2 interrupted assignments |

## Shortlist and evidence review

The first two columns preserve the original order and automated findings. The last column records a separate inspection of the retained passages. Source numbers refer to the original briefing. Vendor pages may change.

| Product | MarketLens result | Review of saved evidence |
|---|---|---|
| Asana · baseline | Gantt supported. No dated news verified. | The saved [Starter offer, #9](https://asana.com/pricing) includes Gantt views. The [project views guide, #12](https://asana.com/features/project-management/project-views) corroborates availability. |
| 1 · ClickUp | Moderate confidence. Gantt supported. Pricing field populated. | [Pricing, #13](https://clickup.com/pricing) lists Core with unlimited Gantt charts. The extracted **$20** describes the value of an automation allowance. Discard it as a seat price. The offer and regular rate differ, so confirm eligibility and renewal. See also [Gantt view, #14](https://clickup.com/features/gantt-chart-view). |
| 2 · Wrike | Moderate confidence. Gantt and price marked unverified. | The [Team plan, #20](https://help.wrike.com/hc/en-us/articles/9957874703767-Team) explicitly includes Gantt charts for teams of 2–15, covering this team size. [Product evidence, #21](https://www.wrike.com/features/gantt-chart/) corroborates the feature. Both pricing searches retained zero passages. |
| 3 · monday.com | Moderate confidence from comparisons. No verified product fields. | Discovery identified the rival. The worker never reached Exa. The run cannot establish plan fit or feature absence. |

The briefing populated price fields for 2/4 products and confirmed Gantt support for 2/4. Those are coverage counts. Review found one misleading price field and evidence of Gantt support for a third product. Wrike’s key sentence in #20 is 205 characters after cleaning, beyond the [passage filter’s](../marketlens/analysis.py) 200-character limit. The [capability rules](../marketlens/capabilities.py) also require an affirmative statement they recognize. These two cases are candidates for regression tests. The original briefing and its scores remain unchanged.

## Agent activity and retrieval scores

| Actor | Model calls | Tool calls | Rejected tools | Exa searches | Subject match | Retained |
|---|---:|---:|---:|---:|---:|---:|
| Supervisor | 7 | 7 | 0 | 0 | — | — |
| Discovery | 1 | 2 | 0 | 2 | 19/20 (95%) | 8/20 (40%) |
| Asana worker | 4 | 5 | 2 | 2 | 10/10 (100%) | 4/10 (40%) |
| ClickUp worker | 3 | 4 | 1 | 3 | 15/15 (100%) | 7/15 (46.7%) |
| Wrike worker | 2 | 3 | 0 | 3 | 15/15 (100%) | 4/15 (26.7%) |
| monday.com worker | 6 | 18 | 17 | 0 | — | — |
| Wrike follow-up¹ | 0 | 0 | 0 | 1 | 5/5 (100%) | 0/5 (0%) |
| Comparison | 3 | 9 | 1 | 0 | — | — |
| **All** | 26 | 48 | 21 | 11 | 64/65 (98.5%) | 23/65 (35.4%) |

¹ The graph made a direct Wrike pricing request inside `research` at event 70. The worker and the graph have separate rows. The later route decision scheduled zero additional investigations. The supervisor made one planning call to `write_todos` and six `task` delegations. Two of those tasks failed. The comparison specialist made eight local reads of six distinct sources and submitted a comparison that the system rejected. A dash means there was no retrieval to score.

Across all four `company-research` workers, 8 searches yielded 40/40 subject matches (100%) and 15/40 retained passages (37.5%). Only three workers contributed results. The overall subject-match percentage gives the missing fourth worker no weight.

**Subject match** counts appearances naming the subject in the title or excerpt after provider screening. **Retention** counts distinct returned passages present in the final register. No independent relevance labels exist for this live run. Neither percentage estimates precision, recall or claim correctness.

### Grouped by subject

The subject view includes both discovery searches under Asana and the direct follow-up under Wrike. This is a second grouping of the same results.

| Subject | Exa searches | Subject match | Retained |
|---|---:|---:|---:|
| Asana | 4 | 29/30 (96.7%) | 12/30 (40%) |
| ClickUp | 3 | 15/15 (100%) | 7/15 (46.7%) |
| Wrike | 4 | 20/20 (100%) | 4/20 (20%) |
| monday.com | 0 | — | — |

### Every Exa lookup

All eleven requests returned screened results. There were zero cache hits, page reads, empty responses, blocked or failed retrievals, unfinished lookups or capture errors. Rejected search tools stopped before contacting Exa.

| Event | Subject | Topic | Subject match | Retained | Briefing sources |
|---:|---|---|---:|---:|---|
| 11 | Asana | discovery | 9/10 (90%) | 4/10 (40%) | 1, 2, 5, 8 |
| 12 | Asana | discovery | 10/10 (100%) | 4/10 (40%) | 3, 4, 6, 7 |
| 36 | Asana | pricing | 5/5 (100%) | 1/5 (20%) | 9 |
| 37 | Asana | features | 5/5 (100%) | 3/5 (60%) | 10, 11, 12 |
| 41 | Wrike | news | 5/5 (100%) | 2/5 (40%) | 22, 23 |
| 42 | Wrike | features | 5/5 (100%) | 2/5 (40%) | 20, 21 |
| 43 | Wrike | pricing | 5/5 (100%) | 0/5 (0%) | — |
| 47 | ClickUp | features | 5/5 (100%) | 4/5 (80%) | 14, 15, 16, 17 |
| 48 | ClickUp | pricing | 5/5 (100%) | 1/5 (20%) | 13 |
| 70 | Wrike | pricing follow-up | 5/5 (100%) | 0/5 (0%) | — |
| 82 | ClickUp | news | 5/5 (100%) | 2/5 (40%) | 18, 19 |

## Trajectory checks

| Check | Outcome | Recorder detail |
|---|---|---|
| Input scope | Pass | Submitted scope preserved. |
| Tool permissions | Review | 48 dispatches · 0 unmatched · 0 unexecuted · 23 blocked actions or batches. |
| Assignment boundaries | Pass | 6 specialist assignments · 0 calls outside their assigned role or company. |
| Search topic overlap | Pass | 10 agent queries share terms with their topic or scope. |
| Interrupted steps | Review | Review events 22, 31, 96, 98. |
| Completion | Review | Partial briefing. |
| Graph order | Pass | discover → research → screen → analysis → verify → route → compile |
| Routing | Pass | Deep Research · 0 planned follow-ups · Deep Research ceiling. |
| Worker coverage | Pass | 4 workers for 4 expected subjects. |
| Evidence handoffs | Pass | 4 analysis packets match screened inputs. |
| Citation ownership | Pass | 0 product claims outside assigned evidence · 0 unresolved decision references. |
| Request limits | Pass | 11/25 search requests · 26/36 model calls · 48/48 tools. |

### Where the run lost evidence

1. **Discovery and delegation.** Events 2–12 produced three rivals. All four company workers started. Three reached Exa. The rejected searches included two Asana news calls, one ClickUp news call and 16 monday.com calls. ClickUp recovered with event 82.
2. **monday.com.** Events 22 and 31 are the assignment and delegated task for one failure. Its 18 tool dispatches included 16 invalid searches, one accepted follow-up proposal and one rejected proposal. Event 79 stopped further model turns after six. The trace omits rejected arguments. An offline [term validator](../marketlens/search.py) probe rejects `monday.com pricing` as a model phrase and accepts `pricing`. The graph already supplies the company. The dot is a plausible trigger, but the trace cannot establish the original text.
3. **Evidence handoff.** Event 84 sent 6 Asana, 9 ClickUp, 9 Wrike and 0 monday.com passages to analysis. Events 90–93 accepted 5, 7, 5 and 0 selections respectively, rejecting none. The verifier recorded six gaps. The empty monday.com packet still matched the screened inputs, so handoff and worker coverage passed.
4. **Comparison.** Events 96 and 98 describe the second interrupted assignment. Event 107 rejected an unsupported comparison. After two more reads the shared tool count reached 48 and event 111 blocked another model turn. The compiler returned the rules-based decision using 23 retained sources. The trace exposes no rejected comparison text.
5. **Accounting.** Of 48 tools, 25 succeeded, 21 were rejected and two delegated tasks failed. The 23 blocked actions combine the 21 rejections with two guard events outside the tool count. Only ten agent searches had recorded query terms for the overlap check. The eleventh search came from the graph.

## How to audit this result

The [portable JSON](asana-exa-deep-2026-12-26.json) preserves parent IDs, timings, actors, outcomes, selected counts and numbered references for all events. It excludes raw queries, excerpts, URLs and tool argument text. The original local trace and briefing are stored separately under the ignored `.marketlens/traces/` and `.marketlens/runs/` directories on the machine that ran the study. The briefing fingerprint matches the ID saved in the trace. Recomputing [checks](../marketlens/trajectory_checks.py) and [retrieval scores](../marketlens/retrieval.py) from those private records reproduced the reported results without additional requests.

For example, follow event 48 back to tool 46 and delegated task 29. One of five pricing passages survived as #13. The same reference appears in comparison reads 104 and 110. Ownership checks passed even though the extracted price was misleading.

The [pipeline guide](../docs/evaluation-pipeline.md) includes the live configuration and offline checks. No separate LLM judgment, structured end-user rating or blinded human assessment was collected for this run. The excerpt review above is a spot check. The [fixed replay scores](trajectory-1.12.0.json) use different evidence and cannot validate this live ranking.
