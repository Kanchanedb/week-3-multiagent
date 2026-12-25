# V1.1 implementation and validation notes

## Four roles

[ADR 002](ADR-002-auto-research.md) makes Auto the default for new research. [ADR 001](ADR-001-deep-agents-and-langgraph.md) describes the Deep Agents boundaries. LangGraph owns all four choices. Only a manually pinned Deep run delegates initial discovery. Auto begins with fixed Tavily workers and can delegate targeted follow-up to the SDK.

| Role | Responsibility | Where to inspect |
|---|---|---|
| Orchestrator | Owns run state, delegates the target and up to three rivals, joins the workers and compiles the decision | `marketlens/workflow.py` |
| Discovery | Finds comparison pages, screens for direct substitutes and ranks evidence | `marketlens/search.py` |
| Research | Collects product pages, official price or fee information and dated coverage for each subject | `TavilyResearch.gather` and `follow_up` |
| Analysis | Selects product passages and makes the case for and against switching | `marketlens/analysis.py` and `marketlens/comparison.py` |

```mermaid
flowchart TD
    Scope[Buyer and target] --> Discover[Discover direct rivals]
    Discover --> Target[Unranked target]
    Discover --> Rivals[Up to three ranked rivals]
    Target --> Research[Parallel research workers]
    Rivals --> Research
    Research --> Filter[Screen sources]
    Filter --> Analyze[Parallel local extraction]
    Analyze --> Verify[Verify facts, dates, domains and citations]
    Verify --> Route{Assess objective, gaps and permissions}
    Route -->|No permitted follow-up| Compare
    Route -->|Selected gaps only| Follow[Fixed searches or scoped Deep specialists]
    Follow --> Recheck[Verify additions and merge by subject]
    Recheck --> Compare{Supported comparison?}
    Compare -->|Rules| Decide[Compile three-question briefing]
    Compare -->|One model path| Validate[Validate decision IDs]
    Validate --> Decide
    Decide --> Output[Streamlit, Markdown and JSON]
```

[LangGraph](https://docs.langchain.com/oss/python/langgraph/workflows-agents) sends the same workers a separate job for each subject. After each parallel stage the graph joins the results and restores the discovery order. The target never consumes a competitor slot. Credentials remain outside graph state.

## How Auto controls spend

The diagram shows Auto. The [evidence assessment](../marketlens/routing.py) checks the first verified profiles once per decision. An explicit emerging-market flag, pricing complexity and multiple markets or segments each add two points. A material evidence gap adds three once. Market entry or a strategic decision adds three. Detailed recommendations add two. Verified mixed offer terms can support the pricing signal. Punctuation in a region or buyer name never adds points.

The provisional bands are 0–3 Quick, 4–7 Standard and 8–14 Deep. The [dispatch rules](../marketlens/dispatch.py) also require a useful next action. The default ceiling is Standard. In V1.1 Auto uses a stricter **one-call** implementation within the five-call Standard allowance in ADR 002. Manual Standard retains the five-call cap. The Quick ceiling prohibits model clients. A user must enable both Deep and follow-up before Auto delegates an investigation.

- A simple landscape scan can end after verification. For monitoring, a missing dated update takes priority. A pricing comparison does not spend a follow-up on incidental news.
- Auto Standard can ask once for a lead rival and evidence IDs from verified profiles. It skips model extraction. Unverified facts cannot be supplied by synthesis. Missing features on either side or a weak-only shortlist prevents this call.
- Auto Deep needs a material, actionable gap and a credible rival. The same search adapter and one Deep session serve all selected subjects and the optional comparison. The supervisor gives each investigator one subject, one approved search kind and scoped source previews. The comparison specialist runs only if the updated evidence still warrants interpretation. No new discovery or intermediate Standard call occurs.
- A fixed follow-up can still run when a model is unavailable or prohibited, within the same opt-in allowance. The graph retains the original score and refreshes remaining gaps. A failed provider call is counted even when the final report falls back to Quick. The activity table shows the active path limit. The decision retains the user's maximum.
- Distinct official passages with conflicting single rates for the same offer and matching context trigger a hold. The report links the disputed evidence. A follow-up may surface additional terms, but the system never resolves a dispute by majority vote. Differently worded offers or bundles require human review.
- Manual overrides use the original V1 identifiers. The graph applies the same objective-specific gap priorities before the manual workers finish and reports their score for context. The score cannot upgrade a pinned mode.

## How autonomous research works

A Deep Agents run creates one `DeepSession` with a shared search adapter and model budget. At each permitted stage `Job.delegate` builds a [Deep Agents supervisor](https://docs.langchain.com/oss/python/deepagents/overview). It can plan with `write_todos` and use the SDK's [task delegation](https://docs.langchain.com/oss/python/deepagents/subagents) once for that assignment. A fresh context for each job keeps the other companies' scratchpads out of the prompt. The outer graph retains the research request, ranked candidates, evidence, verified profiles, warnings and report.

| Assignment | Model authority | Application checks |
|---|---|---|
| Competitor discovery | Choose up to two comparison queries for the specified buyer | Extract candidates from returned pages, apply the ranking rules and exclude the target |
| Company research | Choose one topic each for pricing, features and news, inspect sources and propose a narrower search | Bind each worker to one company, search type, market and evidence window. Allow at most one follow-up for a verified gap when enabled |
| Comparative analysis | Review verified product claims, terms and news. Use `submit_comparison` to choose a rival and supporting IDs | Reject weak leads, invented IDs, mismatched companies and unrelated updates. Render the recommendation from checked evidence |

After discovery, LangGraph launches up to four parallel research jobs, including the unranked target. The comparison specialist gets read access only to evidence that survived verification. A tool result can inform a new query, but model-generated prose is never accepted as market evidence. If the proposed decision fails validation, the graph applies the same evidence rules to generate a fallback and discloses the change.

### Boundaries and budgets

- `marketlens/guard.py` registers a static, application-specific SDK profile. The registry carries no provider clients or per-run data. General-purpose delegation, automatic summarization and file tools are disabled. Every agent binds only permitted tools. A second check rejects unrecognized tools, wrong roles, repeat delegation and excess batches before parallel execution.
- The SDK uses [StateBackend](https://docs.langchain.com/oss/python/deepagents/backends) with file permissions denied. No local filesystem, command executor, persistent agent store or arbitrary URL fetcher is attached. `read_source` accepts only an ID from that assignment. `save_note` and `read_note` use a private, in-memory scratchpad with one short note per job. Notes expire at the end of an assignment.
- A single adapter locks and counts all Tavily requests, including failures and the optional follow-ups. Search terms are short phrases. The application controls provider destinations, product identity, domain hints, dates and limits. Retrieving an already returned source uses no search credit.
- One locked counter admits up to 36 model attempts per run. Each supervisor or specialist has six turns per loop. The tool ceiling of 48 includes accepted planning, delegation, search, source, note, proposal and comparison calls. A graph-authorized follow-up is charged against the shared search budget. The model client has no automatic retries. Redirects are disabled for both providers in this mode.
- Model failure stops further model dispatch. A failed search consumes its slot. Already running parallel requests may finish. The graph keeps usable evidence and skips unsupported conclusions. No usable evidence produces a visible error. There is no automatic paid rerun.

### Code map

`marketlens/workflow.py` owns stage transitions and verification. `marketlens/autonomous.py` defines scoped tools, jobs and decision handoffs. `marketlens/search.py` builds provider requests and ranks evidence. `marketlens/replay.py` runs the same SDK offline. `marketlens/models.py` defines the exported briefing and optional activity schema. `marketlens/report.py` and `app.py` render it.

## How a shortlist is formed

Discovery uses up to two basic searches. A known product or a name extracted from comparison text must appear near evidence of the buying task. The rules discount add-ons, irrelevant product categories and explicit market exclusions. A single generic list mention does not qualify. A direct head-to-head can qualify with limited support.

Discovery prioritizes outside evidence over vendor-only comparisons. It then considers the required capability, buyer and market fit, corroboration, direct comparisons and the number of independent publishers. Related hosts and repeated excerpts count once. Known vendors and copies of their claims cannot increase independent confidence. Alphabetical order resolves remaining ties. Evidence strength is qualitative. The proposed 35/25/20/10/10 weights have not been calibrated, so they do not determine rankings. Price segment is difficult to establish at discovery and is checked later when terms are available. Search prominence does not establish competitive strength.

The vocabulary is strongest for project management, online stores and rental marketplaces. Aliases, publisher bias and missing regional evidence can affect the results. The user can change scope and review the cited comparisons.

## Verification and cost controls

- One fresh search adapter reserves every request under a lock before network access. Two discovery searches plus three per subject give a 14-search ceiling. The opt-in pass permits one extra request for each subject, prioritizing gaps relevant to the objective. The ceiling becomes 18. There is no retry loop.
- Product facts must match a passage from the same subject and evidence type. News requires an event signal and a publication date in the selected inclusive window. Publisher dates can differ from release dates. Missing coverage is a gap.
- Prices require a recognized vendor domain and a pricing, plan or fee path. Vendor blogs, unknown domains and incomplete prices remain unverified. The requested country and quantity do not prove eligibility. A bare dollar symbol does not establish currency. No live cross-plan arithmetic is performed.
- The curated example calculates monthly seat rate × 10 × 12 using decimal arithmetic. Before rendering, the loader checks the rates against the cited official pages' saved excerpts, units, region, quantity, cadence, offer notes, common capability and annual totals. Discounts are assumptions to confirm.
- Manual Standard Research with LangChain structured output selects cited passages in four profile calls at most. A fifth call may select the lead rival, opposing product evidence and an update. The decision is rendered from checked identifiers. Invalid or unavailable model selections are rejected or replaced with rules and a visible warning. Deterministic verification is a stage within the four-role workflow.

## Cost and failure handling

The default research path shares a four-worker pool across all companies. One worker owns one HTTP session. Simultaneous identical requests share a future for the duration of the run. Failed requests never enter the successful result cache. A terminal account error stops queued work. Searches that already reached the provider can still consume credits.

Deep Agents uses completion hooks after tool results are recorded. The supervisor finishes after its delegation. A specialist can finish when its allowed discovery queries are exhausted, when a comparison is accepted, or when it has completed the required searches and left a note with no remaining proposal to consider. The hooks leave search decisions and evidence review with the assigned specialist.

Only the current Streamlit session can reuse the last successful report for up to ten minutes. The comparison includes all inputs including objective, explicit flags, depth ceiling, follow-up permission, requested mode and date. Reloading the page can end the session. A forced refresh or new run evicts the previous cache entry. Cited facts are independent of that cache.

## Validation record

The offline tests include twelve industry and mode combinations. The [scripted replay](../samples/asana-deep-replay.md) is the expected report for a fresh installation. The companion [JSON](../samples/asana-deep-replay.json) records simulation status, usage, source IDs, the unranked target and the three competitors.

| Scope | Evidence | Limit |
|---|---|---|
| Auto replay | Archived Asana excerpts, three ranked rivals and the original baseline | 14 simulated searches, no models |
| Auto escalation | [Offline graph tests](../tests/test_auto.py) verify a single delegated gap, model ceilings, no-repeat discovery, provider failure, pricing conflicts and retained evidence | Simulated HTTP and SDK responses |
| Deep Agents replay | Real SDK and tool delegation using scripted responses and curated summaries. One discovery, four research and one comparison assignment | 14 simulated searches, 17 model turns, 30 tools and four private notes. No live model output |
| Asana | Curated offer comparison and replay of real Tavily results for the target and three rivals | The saved run is reconstructed from 14 responses. It is not a new model-generated analysis. |
| Shopify | Simulated product overlap, Canadian market, conflicting subscription currencies | No live Shopify claims |
| Airbnb | Simulated whole-home alternatives, booking percentage versus nightly fees | No live Airbnb claims |
| Limits | Concurrent budget test with 24 attempts and failed calls, plus full mock runs with and without follow-up | Test doubles consume zero credits |
| OpenAI | SDK and LangChain request/response handling tested with a mocked transport | Live generation pending API quota |

The offline suite runs all three industry fixtures through Auto, Quick Scan, Standard Research and Deep Research. The model-assisted path uses four scripted selections and a decision that chooses a different challenger from the default rule. It exercises tool denial, a model-proposed follow-up, rejected decision references, simultaneous reservations and provider errors. The HTTP tests simulate a quota error before search and after receiving a comparison source. Streamlit tests cover mode selection, prior-report retention and replay labels. The sample JSON records simulation status in `usage.simulated`.

During earlier V1 validation the initial pricing parser failed after 16 searches. Four revised queries were sent on resume, for 20 searches across the development attempts. The adapter now reserves requests atomically. The final artifacts use saved evidence only.

## Remaining validation

When quota is available, run the OpenAI connection check and one model-assisted comparison. Inspect every price and source ID, compare the selected challenger to the rules-only result, and confirm that any missing data stays visible. The demo shows the curated report, Auto decision, scripted Deep Agents replay, its exports and the saved Tavily run.

## Competitive Workspace

The application reads one completed briefing through `BriefView`. `marketlens/workspace_data.py` prepares the comparison and proposed tests. `marketlens/workspace.py` renders escaped text, numbered source excerpts and company profiles. The target is always first, including when its evidence is missing. The small-screen view keeps one rival beside it. Generic reports show the original terms and select one example feature per product. The profile includes the remaining claims. A pairwise test uses the research pipeline’s existing buyer-task selection rule. Weak or incomplete evidence prompts validation before a switching recommendation.

The reviewed Asana edition has an additional price scenario and three editorial experiments. A fingerprint of the complete normalized briefing and a separate annual cost check gate these additions. Review any edits to the archived evidence and its terms before updating the fingerprint. A changed, reordered, historical or live briefing uses the general presentation. Model and search calls are never needed to construct these views.

Native HTML controls and CSS handle all comparisons and source previews locally. The original register is also available in Research details. The export buttons serialize the original briefing. Changing the scenario never overwrites prices, ranking, action or evidence. Only a submission through `marketlens/controls.py` can start live work. Opening a popover, copying a scope or running an offline example cannot authorize provider use.
