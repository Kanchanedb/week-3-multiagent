# Inspect an agent trajectory

[Evaluation pipeline](evaluation-pipeline.md) · [Live Asana run with agent and query scores](../reports/asana-exa-deep-2026-12-26.md) · [Offline results](../reports/trajectory-1.12.0.json)

A trajectory records how MarketLens reached a briefing. Every new research run starts a local trace, including Quick Scan, Standard Research, Deep Research and Auto. Tracing uses no extra provider requests. The existing [briefing evaluations](briefing-evaluations.md) separately collect user feedback and an optional model judgment.

## Walk through the Asana example

1. In the [developer workspace](../README.md#developer-workspace), choose **Offline runs · Asana → Replay Deep Agents**. This uses archived excerpts and scripted decisions. It exercises the installed agent framework without keys or charges.
2. Open **Evaluations → Agent evals**. The header identifies the run and whether it used replay data. An old sample or saved report has no reconstructed trace.
3. In **Trajectory checks**, inspect scope, routing, worker coverage, tool permissions, evidence handoffs, citation ownership and budgets. A warning warrants inspection. A failed check leaves the original research outcome intact.
4. In **Retrieval quality**, compare the discovery specialist and company workers. Review each company separately. A worker that only reads supplied evidence has no retrieval denominator.
5. In **Event timeline**, select the input event to see validated scope. Select **tool** and inspect ClickUp's **search_features** call, including the topic “workflow dependencies”. Select the corresponding **retrieval** step to see the returned IDs, its parent tool ID and the final briefing IDs for retained passages. Review **submit_comparison** for the chosen rival and cited references.
6. Use **Download trajectory** for the JSON, including all the steps. The briefing exports and the judge prompt exclude the trace.

## Live runs and storage

Open **New research** in either view and check the [research limits](setup.md#research-limits-and-billing-settings) before submitting. Both views show time remaining, request counts and estimated spend when available. The developer workspace also shows the stage history, tool and lookup counts and latest recorded step. Once research ends, use **Developer workspace → Evaluations → Agent evals** to inspect the trace. **Back to briefing** returns to the same report.

The completed timeline lists events by start time. Parallel workers overlap. A child event references its parent within that run. Individual tool receipts also identify the approving actor and model turn. The graph checks a whole batch before dispatch, so a refused batch can appear as one guard event with no dispatched tools. For a missing shortlist, [inspect the discovery and screening events](evaluation-pipeline.md#check-a-partial-briefing) before drawing conclusions from the final depth.

A reused briefing displays its original trace. A refresh starts a new run. New runs can reuse individual cached lookups, which are marked separately. A failed run that reached the graph has its own trace on the stopped screen. If the deadline expires during a request, unfinished steps are marked at the cutoff. Late callbacks cannot rewrite the captured result. The recorder flags truncation at 800 events.

Traces stay in the Streamlit session by default. To archive future live submissions on this machine, enable **Developer workspace → New research → Advanced research settings → Save new traces on this computer** before submitting. This writes one private JSON file per run to `.marketlens/traces/<run_id>.json`. A run with a report also carries the briefing fingerprint used by the feedback store. Trace IDs and timestamps stay outside the report fingerprint. The archive uses local POSIX file permissions. If a private file cannot be created, the session download remains available.

**Treat trace files as private research data.** They contain validated inputs, company names, query terms, tool arguments selected by the recorder and evidence IDs. The recorder omits raw prompts, private notes, source bodies, provider diagnostics and credentials. Input rejected at scope validation contributes a status without the original text. Only submit public research terms. The local archive is unencrypted and persists until removed by the owner. Keep `.marketlens/` out of shared packages. Traces are not sent to a remote tracing service.

## Inspect an empty or interrupted assignment

The [live comparison](../reports/asana-exa-rerun-2026-12-26.md) illustrates why starting a worker and matching its handoff are separate from finding evidence. In V1.12.1, **Screened evidence** warns on an empty initial analysis packet. **Comparison evidence** validates exactly one accepted comparison when the specialist ran. Missing submissions warn, while duplicate or invalid accepted submissions fail. A rejected proposal stays visible even when a later attempt succeeds.

The `retrieval.workers` list breaks down model calls, dispatched tools, tool rejections, failed tools, lookups and passage scores by actor and subject. Supervisors are grouped across subjects. Graph-owned follow-ups appear separately. Zero lookups have no percentage. The compact `by_agent` map still aggregates only lookup owners. The subject view includes companies that started research but never retrieved results.

The guard validates a proposed batch's size, tool names, role and argument structure before combining redundant company searches for the same topic or multiple supervisor proposals for the same authorized specialist. If any requested role is unauthorized, the whole batch is rejected. The first proposal for that topic is kept in order. Its text still has to pass the provider's term checks. `model.details.coalesced` records how many extra proposals were removed before dispatch. They consume no tool or search slots. Discovery still has two angles. In manual Deep Exa discovery the second tool can record `skipped`, a reason and `corroborated_rivals`. The validated dispatch counts as a tool. It creates no retrieval event and spends no search slot. A failed or empty first search cannot satisfy this rule. See the [search efficiency conditions](evaluation-pipeline.md#search-efficiency). Later attempts at an already used slot are rejected. Each company assignment has a seven-tool allowance inside the shared run ceiling. An invalid query has at most one correction in ordinary research. A targeted gap has no retry.

## Inspect a repeated lookup

For each subject and topic, visit retrieval events in trace start order and track the exact registered passage identities already observed. A cache hit can populate that set. Only events with `attempted` enter the denominator, including failed or empty attempts. Cached and blocked requests add no attempts. A URL with a changed excerpt can count again. A follow-up repeating the first agent’s identical excerpt receives no additional credit. The system records `contributing_attempts` and `contribution_pct` per query, worker, agent, subject and run. The percentage is unavailable without a briefing or attempts. Check capture errors and truncation before comparing runs. Older traces lack the new fields. The [Asana comparison](../reports/asana-exa-efficiency-2026-12-26.md) rescored the saved events and briefings without changing the archive.

## Interpret the scores

| Measure | Definition | Limitation |
|---|---|---|
| Subject match | Percentage of assessed result appearances that name the assigned company in the title or excerpt. | A mention can be incidental. An otherwise useful page can omit the name. |
| Retention | Percentage of distinct retrieved passages that appear in the final source register. | A low value can reflect correct withholding, duplicate evidence or a better excerpt from a page read. |
| Contributing attempts | Percentage of provider attempts that first surfaced at least one retained passage within a company and topic. | Trace order breaks ties. A retained passage can be an identity reference. This score does not certify that a gap closed. |
| Search topic overlap | Compares specialist search terms with the assigned topic and submitted scope. | A vocabulary check can flag synonyms or miss a misleading request. It never triggers an extra search. |
| Labeled precision | Relevant results divided by judged results for the expected subject and topic on fixed cases. | An unknown ID is counted separately and causes a fixture failure. |
| Labeled recall | Relevant results retrieved divided by relevant results in the fixed labels. | The live web has no known denominator here. |

The live measurements cover search results after provider screening, before downstream evidence selection. A lookup can be a search, page read, replay lookup or cache hit. Coalesced requests count once. Subject match counts repeated appearances. Retention counts each distinct passage once within the displayed group. The match uses source type, URL, title, passage and publication date, so IDs can change across workers. The original snippet and an enriched passage can differ at one URL. A dash indicates missing data. See [retrieval implementation](../marketlens/retrieval.py).

## Reproduce the regression checks

Run from the project root with the locked environment installed.

```sh
.venv/bin/python -m benchmarks.trajectory
.venv/bin/python -m benchmarks.trajectory --json
.venv/bin/python -m benchmarks.evaluate --check
.venv/bin/python -m benchmarks.offline --runs 1 --delay-ms 0
```

The [trajectory benchmark](../benchmarks/trajectory.py) checks both Auto and Deep Agents on the same three [fixed cases](../benchmarks/cases.py). An unexpected mismatch exits nonzero. The deliberately wrong ClickUp query changes to “office furniture”. The archive chooses sources by subject and type, so the usual briefing check still passes. Success requires the runtime topic warning and the exact fixture query check to catch the error. This extra run is excluded from the scores.

### V1.12.0 offline results

The [saved results](../reports/trajectory-1.12.0.json) contain the checks and labeled retrieval scores by subject and topic. Both routes produced the following counts independently.

| Case | Evidence | Labeled precision | Labeled recall |
|---|---|---:|---:|
| Asana | Curated archive | 14/14 | 14/14 |
| Shopify | Synthetic | 12/15 | 12/12 |
| Airbnb | Synthetic | 13/14 | 13/13 |
| Each route | Shared cases | 39/43 (90.7%) | 39/39 (100%) |

Each unique combination of subject, topic and source ID counts once. Both conflicting offers count as relevant because exposing a discrepancy requires both. Three unusable updates and a promotional blog offer count against retrieval precision even though the final report withholds them. These development labels do not measure production search accuracy. The two routes share evidence and cannot be combined as independent cases.

The separate performance benchmark simulates request delays. Its pinned Quick Scan checks eight searches, four product feature fields, four positioning fields, two prices and no news. The other five scenarios expect richer coverage. This reflects the configured prioritization of features under the smaller budget.

## Python integration

Use a fresh collector for each run. A supplied `RunControl` also exposes its own `control.trajectory` when no explicit collector is active. Poll `snapshot()` from an observer thread to inspect progress without submitting another request.

```python
from marketlens.replay import run_demo
from marketlens.trajectory import Trajectory

with Trajectory() as trace:
    briefing = run_demo()

snapshot = trace.snapshot()
print(snapshot["checks"])
print(snapshot["retrieval"]["by_agent"])
```

The [workflow checks](../marketlens/trajectory_checks.py) use recorded boundaries and validated references. They cannot independently decide whether the user's intent was interpreted correctly or whether a passage proves a claim. Use human review for those judgments.
