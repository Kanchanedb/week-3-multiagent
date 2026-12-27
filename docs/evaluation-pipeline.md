# MarketLens evaluation pipeline

Start with the [Asana Deep Research run using Exa](../reports/asana-exa-deep-2026-12-26.md) for a live example. For a free walkthrough, open the [developer workspace](../README.md#developer-workspace), choose **Offline runs · Asana → Replay Deep Agents**, then open **Evaluations → Agent evals**. Inspect **Trajectory checks**, **Retrieval quality** and **Event timeline** to see how the agents produced the briefing.

MarketLens evaluates the **path through the system** on each new run. It also tests **retrieval and final answers** against fixed evidence offline. A user, an optional LLM judge and an independent reviewer can assess the resulting briefing from different perspectives. Keep these results separate. A workflow can pass all its checks and still miss the best alternative.

| Question | Evaluation | When it runs | Evidence |
|---|---|---|---|
| Did the agents follow the requested scope and stay within limits? | Code checks on the trajectory | Each new run, including interrupted runs | [Live checks](../reports/asana-exa-deep-2026-12-26.md#trajectory-checks) |
| Did the search tools reach the right companies and supply usable evidence? | Retrieval counts, subject mentions and passage retention | Each captured lookup, summarized at completion | [Agent and query results](../reports/asana-exa-deep-2026-12-26.md#agent-activity-and-retrieval-scores) |
| Did a change break known behavior? | Labeled retrieval, tool expectations and briefing regression tests | Offline benchmark commands | [Golden cases](../benchmarks/cases.py) and [expected retrievals](../benchmarks/trajectory.py) |
| Does the report support a decision? | User feedback and a separate LLM rubric | Optional after a briefing | [Review guide](briefing-evaluations.md) |
| Do independent reviewers agree? | Blinded evidence review followed by scoring | Manual, pending | [Human evaluation protocol](../reports/human-evaluation.md) |

## How a request moves through the system

```mermaid
flowchart TD
    I[Validate public buyer scope] --> D[Discover target and rivals]
    D --> R[Research each company in parallel]
    R --> S[Screen sources and separate evidence]
    S --> A[Analyze each company in parallel]
    A --> V[Verify claims]
    V --> T{Route}
    T -->|Selected gaps| G[Investigate and reconcile]
    T -->|Ready| C[Compile comparison and citations]
    G --> C
    C --> B[Briefing and source register]
    I -.-> E[Events from all stages]
    R -.-> E
    V -.-> E
    C -.-> E
    E --> X[Trajectory checks and retrieval metrics]
    B --> X
    B --> U[Optional user rating]
    B --> J[Optional LLM judge]
    F[Fixed evidence and scripted decisions] -. Offline replay .-> I
    F --> L[Developer labels and expected calls]
    L --> O[Offline regression checks]
    B -. Replays only .-> O
    X -. Replays only .-> O
    H[Independent answers frozen before disclosure] --> W[Manual review and adjudication]
    B --> W
```

The [workflow](../marketlens/workflow.py) runs the graph. The [recorder](../marketlens/trajectory.py) observes every stage, including interrupted runs. Only fixed replays enter the offline regression checks. A failed run still has a trace if recording began, even when there is no briefing to review.

| Stage or actor | What to inspect in the trace |
|---|---|
| Input and routing | Compare the accepted scope, requested mode, depth ceiling and executed mode. A rejected scope should stop before research. |
| Deep supervisor | Match each assignment to a `task` delegation, authorized tools, actor, company and turn. The [guard](../marketlens/guard.py) can reject an entire batch before dispatch. |
| Discovery | Inspect `competitor-discovery` searches and any direct `discover` lookups. The optional `discovery-planner` and `competitor-verification` model calls work from existing evidence. Check the shortlist and baseline separately. |
| Company research | Expect a `research` worker for the target and each selected rival. Inspect `company-research` tools, queries, empty responses and source IDs by subject. With follow-up enabled, a manually selected mode can make a direct lookup inside `research` to fill a gap. |
| Screening and profile analysis | Compare `screen.kept` by company with each `analysis` input packet and output subject. Check aliases, missing evidence, optional `profile-analysis` calls and local fallback. |
| Verification and follow-up | Review accepted and rejected selections per company. Local recovery can fill a gap after the initial count. Check planned Auto targets against `investigate` subjects and topics, then inspect `reconcile`. |
| Comparison and compilation | Inspect `comparative-analysis` and `submit_comparison` when delegated, or the Standard `comparison` call when used. Check decision references, product citation ownership, warnings, completion and usage. Local rules can finish the comparison. |

Quick Scan uses local rules without model calls. Standard can use structured model calls. Deep can use the [supervisor and specialists](../marketlens/autonomous.py). Auto can finish at Quick even after using a discovery model. Its depth score guides routing and says nothing about answer accuracy. See [mode limits and routing](../README.md#run-new-research).

### Check a partial briefing

Start with **Supporting evidence → Methods and assumptions**. Verify the inferred category and missing facts against the source register. Then switch to **Developer workspace → Evaluations → Agent evals → Event timeline** for the same report. The two runs below used different scopes, providers and ceilings.

- **Empty shortlist with a Deep ceiling.** In the [Auto discovery study](../reports/auto-discovery-1.14.1.md), the initial shortlist was empty. Inspect the `discover` event for `initial_rivals`, `searches_remaining`, `searches_required` and `deep_discovery`. Auto can delegate one extra discovery pass when the remaining budget covers the queries and product reservations. This is separate from **Search once more for gaps**, which controls later product searches.
- **Target evidence with a Standard ceiling.** In the [live Exa check](../reports/gen-academy-exa-standard-2026-12-27.md), one company profile supplied the target offering. The same statement supported positioning. Count it as one self-report. Inspect `profile_origin` on the screening event and the cited passage. The run left rivals, the official site, prices and news unverified.

Under **Run details**, compare **Research decision and remaining gaps**, **Run activity** and **Discovery notes** when available. Check the recorded request counts even if the final comparison used local rules. The [offline discovery tests](../tests/test_auto_discovery.py) cover the budget boundary and mismatched company pages.

## Read a live evaluation

1. Check `status`, `simulated`, `truncated` and `usage` first. Partial results, unfinished work, measurement errors and the 800-event cap can limit interpretation. Concurrent worker times overlap.
2. Read [trajectory checks](../marketlens/trajectory_checks.py). **Pass** means the observed condition held. **Review** (`warn`) flags issues such as an off-topic query, a blocked tool or a ledger discrepancy. **Failed** means an invariant broke or no briefing was produced. **Skipped** means there was no applicable observation. Some checks appear only when triggered. These diagnostics leave the original outcome intact.
3. In **Retrieval quality**, compare the overall, agent and company rows. In **Event timeline**, follow `parent` IDs back from a lookup to its tool or graph node. Join `retrieval.by_query[].event_id` to `events[].id` and check `briefing_source_ids` against the final source register.
4. Inspect the actual passages for disputed claims. The checks can establish which worker owned a citation. A reviewer must still decide whether it proves the statement and fits the buyer.

| Live measure | Denominator and interpretation |
|---|---|
| Lookup activity | Count attempted requests, cache hits, page reads, empty, blocked, failed and unfinished lookups separately. A local `read_source` tool reads an existing passage. Consult the request ledger for provider usage. |
| Subject match | `subject_matches / subject_assessed` across result appearances after provider screening. A mention in the title or excerpt can be incidental. Repeated appearances count. |
| Retention | `used / unique` counts distinct retrieved passages found anywhere in the final register. Matching uses source type, URL, title, excerpt and publication date. A retained source may have no cited claim. |
| Search topic overlap | A vocabulary check on specialist queries against recognized topic or scope terms. Inspect flagged event IDs for synonyms and genuine drift. |

[Retrieval scoring](../marketlens/retrieval.py) assigns lookups to the tool actor or the calling graph node. An agent that only uses supplied evidence has no retrieval denominator. A dash means unavailable. The same passage can appear in several groups, so use the overall counts directly. Neither percentage measures live relevance precision or recall. Those metrics require relevance judgments and recall also requires a known relevant set.

### Example of a passing check with missing evidence

In the [live Exa run](../reports/asana-exa-deep-2026-12-26.md#where-the-run-lost-evidence), four expected workers started, so coverage passed. One had zero successful lookups. Its empty screened packet arrived unchanged, so handoff passed too. The worker is absent from the retrieval breakdown because it contributed no results. Always compare the worker list with the retrieval list. Then check that accepted passages actually support the claims.

A `tool` event records a dispatch. A tool can reject its arguments before a provider sees a request. A `guard` event can also stop the model or a batch before any tools are dispatched. The blocked-action count combines rejected tools with guard events. An interrupted task and its enclosing assignment can describe the same failure. Follow parent IDs before counting incidents.

### Inspect the recorded run without charges

From the project root, read the [portable event record](../reports/asana-exa-deep-2026-12-26.json). The following example lists all warnings and includes workers that returned no evidence. This file contains selected event fields and numbered source references. The full local trace has nested `details` and query text.

```sh
.venv/bin/python - <<'PYTHON'
import json
from pathlib import Path

run = json.loads(Path("reports/asana-exa-deep-2026-12-26.json").read_text())
for check in run["checks"]:
    if check["status"] != "pass":
        print(check["name"], check["detail"])
for actor in run["actors"]:
    scores = actor["retrieval"] or {}
    print(actor["actor"], actor["subject"] or "all", actor["lookups"],
          scores.get("subject_match_pct", "—"), scores.get("retention_pct", "—"))
PYTHON
```

## Run a new Exa evaluation

Follow [provider setup](setup.md). To reproduce the example’s settings in the app, open **New research** and keep **Who are my competitors?**. Enter the scope below, including the capability in **Refine your research (optional)** and team size under its **Advanced settings**. Set **Research depth → Deep Research**. Choose **Exa** and the model under **Advanced research settings**. Under **Research limits → Edit limits**, change the default 120 seconds to 300 and enable **Search once more for gaps**. Review the limits before choosing **Run live research**.

The following Python example starts a **billable** run from the project root using the configured model. The recorded study used OpenRouter with `openai/gpt-4.1-mini`. The example uses no evidence cache and leaves the trace in memory. It allows up to 25 searches including follow-ups, 36 model requests and 48 tool calls, with a 300-second deadline. The example has no dollar cap. It builds its own `RunPolicy` independently of [rates and limits in the app](setup.md#research-limits-and-billing-settings).

```python
from marketlens.models import ResearchRequest, RunPolicy
from marketlens.runtime import RunControl
from marketlens.workflow import run_research

request = ResearchRequest(
    company="Asana",
    industry="project management software",
    audience="small project teams",
    region="United States",
    seats=10,
    capability="Gantt charts",
    news_days=30,
    max_depth="deepagents",
    follow_up=True,
)
control = RunControl(RunPolicy(search_provider="exa", search_limit=25, deadline_seconds=300))
try:
    briefing = run_research(request, mode="deepagents", control=control)
finally:
    trace = control.trajectory.snapshot()
    print(trace["status"], trace["checks"])
    for group in ("by_agent", "by_subject", "by_query"):
        print(group, trace.get("retrieval", {}).get(group))
```

Tracing and retrieval scoring add no provider calls. Exa receives search terms. The configured model provider receives public scope and selected evidence. OpenRouter forwards model inputs upstream. Results can change between runs. See the [trajectory guide](trajectory-evaluations.md) for polling, replay and export.

## Reproduce the offline checks

The [walkthrough notebook](../notebooks/marketlens.ipynb) includes saved outputs and [local launch instructions](../README.md#try-the-offline-walkthrough).

- **Sections 1–2** inspect the actual supervisor configuration and merged graph state. Compare the [execution plan](../notebooks/images/parallel-work.png) with the measured node intervals. The one-worker control checks whether the recommendation and its citation IDs stay the same. The [handoff example](../notebooks/images/source-handoff.png) follows two distinct ClickUp claims.
- **Sections 3–5** remove evidence, compare worker traces with briefing scores and send a deliberately unrelated query to a scripted provider.
- **Sections 6–7** vary the objective and remaining search count. A separate synthetic run exercises investigation and reconciliation. The final comparisons keep synthetic checks and recorded live results separate.

Run from the project root with the locked environment installed. These commands require no API keys. They are separate from the checks that run automatically during research.

```sh
.venv/bin/python -m benchmarks.trajectory --json
.venv/bin/python -m benchmarks.retrieval
.venv/bin/python -m benchmarks.evaluate --check
.venv/bin/python -m benchmarks.offline --runs 1 --delay-ms 0
.venv/bin/python -m benchmarks.positioning
.venv/bin/python -m unittest discover -s tests
```

- **Trajectory and retrieval.** [Fixed cases](../benchmarks/cases.py) contain 14 archived Asana excerpts and 29 synthetic Shopify and Airbnb excerpts. The [trajectory benchmark](../benchmarks/trajectory.py) compares inputs, roles, calls, queries, returned IDs, handoffs and decisions. It exits nonzero for a mismatch or missed negative control. The control replaces a ClickUp feature query with “office furniture”. The briefing still passes, so the exact query check and runtime warning must catch it.
- **Labeled scores.** Count unique subject, topic and source ID combinations. Precision divides relevant hits by judged results. Recall divides hits by known relevant results. Unexpected unknown IDs fail the fixture separately. The [saved trajectory results](../reports/trajectory-1.12.0.json) show 39/43 precision and 39/39 recall per route. Auto and scripted Deep share the same evidence. The negative control is excluded. These development cases have been used to tune the system. They do not provide an independent estimate of live accuracy.
- **Final answers.** [Briefing regression](evaluation.md) checks shortlist, rank where labeled, claim passages, dates, capability, correct withholding and decision references. `--check` fails on scoring issues or stale generated reports. Inspect the [scorecard](../reports/evaluation.md) and [claim ledger](../reports/evaluation.json) before updating expected results.
- **Operations.** [Simulated runs](../benchmarks/offline.py) check request counts, cache reuse, gap handling and field coverage. [Positioning](../benchmarks/positioning.py) compares archived evidence with a dated supplement. Keep simulated timing separate from [historical public web checks](../reports/public-web.md) and current provider runs.

### Asana regressions

Run the incident cases without accounts or fresh searches. The default test discovery command above includes these tests too.

```sh
.venv/bin/python -m unittest discover -s tests -p 'test_*regressions.py' -v
```

| Risk | Regression suite and expected behavior |
|---|---|
| Invalid searches or provider leakage | [Search phrases](../tests/test_search_phrase_regressions.py) strips the assigned dotted name and matching news window. Foreign domains, operators, credentials and mismatched dates still stop before transport. A vendor pricing hint never invents a result. |
| Exhausted budgets and empty workers | [Deep Research](../tests/test_deep_regressions.py) exercises real SDK dispatch with scripted decisions. It checks safe correction, parallel duplicates, malformed batches, local budgets, empty packets and accepted comparison references. |
| A feature value presented as the subscription price | [Pricing](../tests/test_price_regressions.py) preserves a labeled offer and regular rate, checks seat bands and withholds unsupported amounts. |
| Missed or misattributed capability | [Capability evidence](../tests/test_capability_regressions.py) checks longer plan statements and direct product instructions, explicit denials, conflicts, foreign products, integrations and unsupported claims. |

Read the [live comparison](../reports/asana-exa-rerun-2026-12-26.md) alongside the [machine-readable results](../reports/asana-exa-rerun-2026-12-26.json). Compare the same subjects and scope wherever possible. Inspect `retrieval.workers` for missing evidence, `recorded_checks` for each original evaluation and `rescored_checks` for the common rubric. Reprocessing retained evidence isolates some extraction changes. It cannot reconstruct discarded passages or establish what a different search would have returned.

### Retrieval regressions

Use the [Asana before and after study](../reports/asana-exa-retrieval-2026-12-26.md) and [score record](../reports/asana-exa-retrieval-2026-12-26.json) to compare retrieval under the same policy. The host keeps the existing search and model limits. It records results before product screening and ranking. The live subject-mention and exact-passage retention formulas are unchanged.

| Stage | What the code does | What to inspect |
|---|---|---|
| Query planning | Validate raw public topic words, then remove repeated scope phrases. Plan separate substitute and switching searches for delegated discovery. Check whether the second Exa call is still needed. The topic vocabulary groups common synonyms and detects subsets or at least 80% intersection over union. | Look for `intent` on retrieval events and `rewritten` on applicable tool events. Check URL overlap separately from passage identity. |
| Follow-up | Select one permitted missing field per subject. Use the prior queries, the observed pricing path and the missing fact to choose an angle. Skip a redundant plan before provider dispatch. | The manual research node records the field, reason and counts. Check `verify.followups` in node details for the outcome. Auto uses the delegated tool or investigation node and `reconcile`. A new excerpt alone cannot resolve a field. |
| Shared evidence | At the join, index discovery and eligible product evidence by canonical URL, normalized excerpt fingerprint and publication date. Keep each subject and topic’s ownership separate. Preserve new excerpts and conflicting claims. | Compare the registry’s `duplicates`, `shared` and `cited` counts at the relevant join. A compiler-added identity citation can increase the final register. The index starts empty in every graph. |
| Ranking | Rank eligible product passages in subject order. Give up to 30 points for topic and subject, 25 for direct evidence, 20 for official authority, 10 for audience and market, 10 for freshness and 5 for novelty. Both affirmative and negative capability statements can supply direct evidence. | See `screen` and `reconcile` scores by scoped source ID. Ties retain input order. No score cutoff hides contradictory evidence. The 100-point ordering score is a heuristic, separate from live retention. |

The [eleven regression tests](../tests/test_retrieval_regressions.py) include an end-to-end scripted Deep run with a mocked Exa transport. The [ranking benchmark](../benchmarks/retrieval.py) checks eight developer-labeled pairs, each in both input orders. It covers direct statements, denial, audience, workflow, price, authority, recency and future dates. Run `.venv/bin/python -m benchmarks.retrieval` to reproduce [the 16 top-result checks](../reports/retrieval-1.13.0.json). Both orders share the same labels. Neither this fixture nor live citation retention estimates relevance on unseen searches.

## Search efficiency

Read the [live before and after study](../reports/asana-exa-efficiency-2026-12-26.md), [scores for all workers](../reports/asana-exa-efficiency-2026-12-26.json) and [fixed offline results](../reports/efficiency-1.13.1.json). The [trajectory guide](trajectory-evaluations.md#inspect-a-repeated-lookup) explains `contribution_pct`. Compare attempts, retained passages and confirmed repairs alongside the shortlist, field coverage, costs and elapsed time. A drop in requests can reflect different companies or missing work.

1. The [host](../marketlens/retrieval_plan.py) validates and deduplicates discovery terms while keeping new criteria. Only manual Deep discovery with Exa serializes its two proposals. After validating the second query, [search](../marketlens/search.py) can skip dispatch for a landscape request when each of three ranked direct rivals has a domain, at least two independent publishers and an explicit independent comparison. Related hosts, vendor claims and duplicate content cannot provide extra votes. Emerging or multiple markets, complex pricing, detailed recommendations and other objectives retain the second lookup. Tool order can vary. This decision covers rival identity and corroboration. Product claims still require company research.
2. [Extraction and verification](../marketlens/analysis.py) check complete rate cards and explicit buyer statements before spending a follow-up. The [router](../marketlens/routing.py) selects one permitted gap per company. A positioning search requests up to three results after at least three distinct official feature URLs. Sparse and disputed evidence keeps the full window.
3. For a missing amount after an eligible official plan page, the [Exa adapter](../marketlens/exa.py) requests one contiguous text view capped at 2,200 characters instead of highlights. See [Exa content options](https://exa.ai/docs/contents/quickstart). The domain filter, freshness limit and price checks still apply. Membership and currency cues guide search only. Neither a hint nor a returned URL can supply an amount. Check `content_view` on the retrieval and `followups` on verification.
4. Use the [offline benchmark](../benchmarks/efficiency.py) to hold company names and evidence constant. It checks the real graph and tool dispatch against synthetic HTTP replies. Pass requires a complete run, all trajectory checks passing, 20 fields on the four specified products, exactly one discovery lookup, 12 company searches and one verified price repair. The [existing ranking benchmark](../benchmarks/retrieval.py) tests passage order separately.

```sh
.venv/bin/python -m benchmarks.efficiency
.venv/bin/python -m unittest tests.test_discovery_efficiency tests.test_followup_efficiency tests.test_search_efficiency tests.test_positioning_efficiency tests.test_price_retrieval
```

| New regression methods | V1.13.0 | V1.13.1 |
|---|---:|---:|
| [Discovery scope and distinct buying criteria](../tests/test_discovery_efficiency.py) | 0/3 | 3/3 |
| [Official pricing hints and positioning limits](../tests/test_followup_efficiency.py) | 1/6 | 6/6 |
| [Split cards and conflicting rates](../tests/test_price_retrieval.py) | 1/3 | 3/3 |
| [Buyer evidence and negative controls](../tests/test_positioning_efficiency.py) | 2/4 | 4/4 |
| [Whole graph, concurrent discovery, text retrieval and measurement](../tests/test_search_efficiency.py) | 3/8 | 8/8 |
| **Total** | **7/24** | **24/24** |

The historical comparison ran these same test files and the fixture against a copy of the prior implementation. A method counts once regardless of its subcases. The previous version lacked the contribution field, which accounts for one baseline failure. These are code-based checks. The synthetic pricing result cannot establish a live vendor rate.

## Assess the briefing and close the loop

| Evaluator | How to collect and interpret the result |
|---|---|
| User | Answer **Did this help you decide what to do next?** below the evidence. Optionally add a usefulness score from 1–5, issue flags and a comment. Choose **Save feedback**. Only the latest response per briefing and session counts. Sessions can repeat for one person. |
| LLM as judge | Open **Developer workspace → Evaluations → LLM as judge**. Selecting **Run LLM judge** can incur one separate model charge. The judge reads the briefing and saved excerpts without new retrieval, feedback or trace data. Check reasons, valid citation IDs and critical findings. A saved result is reused for the same briefing, provider, model and rubric. |
| Independent human | Give the reviewer the [blank workbook](../review/MarketLens-review.xlsx) alone. Freeze answers before revealing reports, score a second copy and preserve disagreements. [Independent review](../reports/human-evaluation.md) remains pending. |

The [seven criteria and weights](briefing-evaluations.md#run-an-llm-judge) cover competition, price, features, positioning, news, citations and actionability. Sum each 1–5 rating times its percentage weight and divide by five. Proposed human review thresholds are 85% weighted, 95% supported factual claims, actionability at least 4/5 and no critical finding. They are separate from the runtime checks and judge score.

Run `.venv/bin/python -m benchmarks.feedback` to summarize local ratings and judgments. Append `--briefing BRIEFING_ID` for one briefing. Compare like origins, providers and completion states. Investigate disagreements against the trace and cited evidence. Turn confirmed defects into regression cases. Reserve [unseen evidence](evaluation.md#run-an-unseen-case-offline) for independent validation.

## Records and privacy

- The Streamlit session holds the trace by default. Before submitting, use **Developer workspace → New research → Advanced research settings → Save new traces on this computer** to opt into [private local archives](../marketlens/trace_store.py) under `.marketlens/traces/<run_id>.json`. A reused briefing retains its original trace. Historical exports do not acquire reconstructed events.
- The app adds a `briefing_id` fingerprint to the trace when a report exists. Use it to join reviews in `.marketlens/evaluations.sqlite3`. The run ID identifies one execution. The fingerprint identifies the full briefing before display filters. [Review storage and exports](briefing-evaluations.md) are separate from the research exports.
- Use public research terms only. Traces contain validated scope, queries, selected arguments and IDs. They omit prompts, private notes, source bodies and credentials. Comments and judgment reasons may contain sensitive text. Local records are unencrypted and persist until removed. Keep `.marketlens/` and unreviewed downloads out of shared archives.
