# V1.16.0 implementation and validation notes

## From the question to the briefing

[New research](../marketlens/research_scope.py) asks what the reader needs to understand. Each question maps to an existing objective and brings related settings forward. Switching questions keeps the draft. A new draft defaults to the competitive landscape, the past 30 days, unspecified team size and no required capability or complexity flags. Only the company is required. The [form tests](../tests/test_research_form.py) cover the five questions, preserved edits and displayed limits.

The reader sees a recommendation, its rationale and a next step before the comparison. **Supporting evidence** groups the competitive landscape and ranking, news for the selected period, methods and assumptions, and the source register. The reader can then check usage when available and leave optional feedback. **Developer workspace** beside **New research** opens evaluations and run details for the same briefing. **Back to briefing** returns to the reader. Both views export the original Markdown and JSON.

## What changes a discovery or follow-up decision

A manual Deep run with Exa can close discovery after one lookup when the ranked shortlist has three identifiable, independently corroborated direct rivals. The graph still validates and traces both tool proposals. The two decisions run in order. Other assignments stay parallel. Sparse or higher-risk cases retain both searches. A verified buyer statement or complete split rate card can prevent a follow-up. The [search efficiency checks](evaluation-pipeline.md#search-efficiency) and [live comparison](../reports/asana-exa-efficiency-2026-12-26.md) cover the limits and results.

## Four roles

[ADR 002](ADR-002-auto-research.md) makes Auto the default for new research. [ADR 001](ADR-001-deep-agents-and-langgraph.md) describes the Deep Agents boundaries. LangGraph coordinates the research roles. Only a manually pinned Deep run delegates initial discovery. Auto starts with up to two lookups for company identity and comparisons. It can request planning or verification help before the final ranking.

| Role | Responsibility | Where to inspect |
|---|---|---|
| Orchestrator | Owns run state, delegates the target and up to three rivals, joins the workers and compiles the decision | `marketlens/workflow.py` |
| Discovery | Checks company identity, explores related terms and ranks cited candidates. An optional semantic verifier compares the tasks buyers can perform with each offering. | `marketlens/intelligence.py`, `identity.py`, `discovery.py`, `search.py` and `semantic.py` |
| Research | Collects product pages, official price or fee information and dated coverage for each subject | `WebResearch.gather` and `follow_up` |
| Analysis | Selects product passages and makes the case for and against switching | `marketlens/analysis.py` and `marketlens/comparison.py` |

```mermaid
flowchart TD
    Scope[Company and optional buyer scope] --> Initial[Find comparisons and check company identity]
    Initial --> Expand{Weak evidence or unfamiliar market?}
    Expand -->|Yes| Plan[Verify proposed names and try additional searches within budget]
    Expand -->|No| Discover[Rank and classify rivals]
    Plan --> Check{Unresolved pair with cited offers?}
    Check -->|Yes, model allowed| Review[Compare buyer tasks and verify returned citations]
    Check -->|No| Discover
    Review --> Discover
    Discover --> Retry{Empty shortlist and Deep retry allowed?}
    Retry -->|Yes| Rerank[Delegate discovery once and recheck all evidence]
    Retry -->|No| Assign[Assign company workers]
    Rerank --> Assign
    Assign --> Target[Unranked target]
    Assign --> Rivals[Up to three ranked rivals]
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

The provisional bands are 0–3 Quick, 4–7 Standard and 8–14 Deep. The [dispatch rules](../marketlens/dispatch.py) also require a useful next action. The default ceiling is Standard. Auto Standard shares two requests across planning, semantic verification and the final comparison. Manual Standard shares six requests across those steps and up to four profile calls. Auto Deep counts discovery against its 36 model requests. The Quick ceiling prohibits model clients.

Two decisions can authorize extra searches at different stages.

1. **Discovery before scoring.** If the shortlist is empty after verification and supplier checks, Auto with a **Deep Research** ceiling can delegate discovery once. It needs room for two queries plus the remaining product reservations and an available provider and model. The graph rechecks identity, citations and independence across the combined evidence. This can happen with product follow-up off. The [live and offline checks](../reports/auto-discovery-1.14.1.md) explain how a run can record Deep Research with a final score of 3/14.
2. **Product gaps after verification.** **Search once more for gaps** defaults to off. Enabling it permits one additional search per affected company within the shared cap. Auto can delegate this work only with a Deep ceiling.

- A simple landscape scan can end after verification. For monitoring, a missing dated update takes priority. A pricing comparison does not spend a follow-up on incidental news.
- With a remaining request, Auto Standard can ask once for a lead rival and evidence IDs from verified profiles. It skips model extraction. Unverified facts cannot be supplied by synthesis. Missing features on either side or a weak-only shortlist prevents this call.
- A delegated product investigation needs a material, actionable gap and a credible rival. The same search adapter and one Deep session serve all selected subjects and the optional comparison. The supervisor gives each investigator one subject, one approved search kind and scoped source previews. The comparison specialist runs only if the updated evidence still warrants interpretation. Delegation reuses the checked shortlist and any earlier discovery counts against the same budget.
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

After discovery, LangGraph launches up to four parallel research jobs, including the unranked target. The comparison specialist receives verified evidence and eligible citation pairs. Its only tool is `submit_comparison`. A tool result can inform a new query, but model-generated prose is never accepted as market evidence. If the proposed decision fails validation, the graph applies the same evidence rules to generate a fallback and discloses the change.

### How retrieval feeds analysis

The host reserves distinct discovery intents, removes repeated scope phrases after validation and checks each follow-up against prior searches for the same company and topic. [Retrieval planning](../marketlens/retrieval_plan.py) uses the verified missing field and approved scope. At the graph join the [evidence index](../marketlens/evidence.py) groups passages across assignments, checks each owner's eligibility separately and ranks eligible product evidence before final extraction. All distinct eligible passages remain available to the verifier. The [evaluation pipeline](evaluation-pipeline.md#retrieval-regressions) explains scoring, trace fields and regression tests.

### Boundaries and budgets

- `marketlens/guard.py` registers a static, application-specific SDK profile. The registry carries no provider clients or per-run data. General-purpose delegation, automatic summarization and file tools are disabled. Every agent binds only permitted tools. A second check rejects unrecognized tools, wrong roles, repeat delegation and excess batches before parallel execution.
- The SDK uses [StateBackend](https://docs.langchain.com/oss/python/deepagents/backends) with file permissions denied. No local filesystem, command executor, persistent agent store or arbitrary URL fetcher is attached. `read_source` accepts only an ID from that assignment. `save_note` and `read_note` use a private, in-memory scratchpad with one short note per job. Notes expire at the end of an assignment.
- One search adapter per run locks and counts every Context.dev, Exa or Tavily attempt, including failures and optional follow-ups. Search terms are short phrases. The application controls provider destinations, product identity, domain hints, dates and limits. Reading a returned excerpt by source ID uses no search credit. A new Context.dev page request has its own cost.
- One locked counter admits up to 36 model attempts per run. Each supervisor or specialist has six turns per loop. The tool ceiling of 48 includes accepted planning, delegation, search, source, note, proposal and comparison calls. A graph-authorized follow-up is charged against the shared search budget. The model client has no automatic retries. Redirects are disabled for both providers in this mode.
- Model failure stops further model dispatch. A failed search consumes its slot. Already running parallel requests may finish. The graph keeps usable evidence and skips unsupported conclusions. No usable evidence produces a visible error. There is no automatic paid rerun.

### Search provider

The workflow binds one search provider to the shared run policy. MarketLens sends [Exa Search](https://exa.ai/docs/reference/search) a fixed `auto` request with a maximum of ten results and up to 2,200 characters of highlights per page. Domain filters constrain known vendors, pricing requests set a 24-hour freshness preference, and news queries include the publication window start. The verifier rechecks domains and dates locally. It accepts source highlights or page text and ignores generated summaries. Agent tools cannot select providers, destinations, limits or credentials.

[Context.dev search](https://docs.context.dev/search/web) uses the web and news indexes with highlights and a limit of ten results. The adapter also accepts a page description when highlights are empty. It ignores generated summaries. The news window is checked locally. Context.dev search lacks the Exa fetch-age preference for pricing.

When enabled, [page selection](../marketlens/context_pages.py) can run once after target lookup and before the planner, leaving at least four product requests. After the parallel product searches finish, it can use spare slots on missing features, positioning or pricing in subject order. Both stages share at most two page reads. A separate [transport](../marketlens/context_dev.py) sends a screened public HTTPS result URL to the fixed Markdown endpoint. It checks the returned destination and any canonical URL. It requests no browser actions or linked pages.

The adapter selects one contiguous passage of up to 2,200 characters from the first 65,536 characters of Markdown, favoring terms from the search title and excerpt. The existing source ID, URL and date remain intact. A replacement must preserve evidence for the company, aliases and existing rivals. A product replacement must add coverage. The workflow keeps the search excerpt if a read fails. The source register and exports identify accepted page passages. Only a cited read and its contributing search enter the session cache. A search-only run never consults the page cache.

The ledger keeps Exa’s estimated USD totals separate from Context.dev and Tavily credits and model charges. A capped run reserves the entered search rate before each request. Context.dev uses a per-credit rate and reserves two credits for search or one for a page read. Reported credits settle the reservation even if the evidence is unusable. A higher credit count stops new work on capped runs. If an Exa estimate exceeds that rate, MarketLens records the higher amount and stops admitting further requests. Already dispatched work may still incur charges. The cache separates providers and account keys, even for identical queries.

### Code map

`marketlens/workflow.py` owns stage transitions and verification. `marketlens/autonomous.py` defines scoped tools, jobs and decision handoffs. `marketlens/search.py` builds provider requests and ranks evidence. `marketlens/replay.py` runs the same SDK offline. `marketlens/models.py` defines the exported briefing and optional activity schema. `marketlens/report.py` and `app.py` render it.

## How a shortlist is formed

An explicit company name starts with blank scope fields unless the user supplies them. An empty category triggers one search for a company description and another for comparisons. [Target resolution](../marketlens/target.py) checks credible identities against the supplied scope. If multiple confirmed businesses remain and the category is unspecified, the workflow stops before product research and suggests adding detail. A branded title, an attributed description or matching descriptions from two independent publishers can establish a category. The original request remains the cache key. The briefing records a separate inferred category that must appear in a cited target source.

For an unfamiliar company, [discovery](../marketlens/intelligence.py) can bring the target’s scheduled product search forward. Only the target worker receives those pages. It rechecks the company identity and skips repeating the same lookup. A supplied category takes priority. See the [offline cross-industry cases](../reports/cross-industry-1.14.0.md) for the limits of this approach.

When the website is unknown, [two independent publishers](../tests/test_scoped_offering.py) can substantiate an offering in the requested category. If no rival, target domain, corroborating references or usable target claims remain, the [screening step](../marketlens/workflow.py) can recover one matching seller statement from the company’s own LinkedIn page already found during discovery. This requires a supplied category, matching company URL and title, and a complete sentence describing the offering. It supports a partial, self-reported baseline only. The website, pricing and rivals still require separate evidence. See [The Gen Academy live check and controlled replay](../reports/gen-academy-exa-standard-2026-12-27.md).

[Issuer matching](../marketlens/entities.py) checks legal forms, short names, stock symbols and exchange labels across the available sources. It screens model proposals, comparison results and category peers before ranking. An unexplained uppercase name can receive an identity check within the existing discovery allowance. New evidence can remove a provisional rival before product research or analysis. The briefing links alias evidence separately so a ticker alone cannot establish product fit. A known website hint that conflicts with a corroborated identity requires a distinguishing category.

The [category search](../marketlens/peers.py) can also find suppliers on pages that omit the target. Each potential competitor needs a named offering in two independent sources and stays outside replacement recommendations. The same [market phrases](../marketlens/vocabulary.py) help recognize concrete product and service descriptions during feature extraction and verification.

Discovery starts with up to two basic searches. The graph protects space for up to four feature searches before allocating further discovery searches, up to two for Quick when the category or target is unfamiliar, one for other Quick runs, three for Standard and six for Deep. The graph can check an unknown target, seek comparisons using different terminology and check unfamiliar rivals. A new website requires a brand-matching HTTPS domain, an attributed description and corroboration on another page. Conflicting sites leave pricing unverified.

A single optional planner call receives the original buyer scope and up to 20 excerpts. In a company-only run, a named result can trigger this pass even when local checks have yet to identify the category. The resolver checks up to eight distinct offerings against existing comparison evidence, favoring corroborated candidates before total candidate count. Branded product pages can support a category without granting pricing authority. A single-word model category needs support in both the overview and a qualifying comparison. It may return up to three plain search topics and six proposals. Local validation requires a name and task phrase in the supplied text for each cited page. A search topic alone carries no evidentiary weight. An empty initial result can still justify a new query if there is room to search.

Without a buyer category, validated proposal tasks can guide a targeted comparison even if the model returns no topics. The resolver rechecks proposed names and terms as new sources arrive. Two independent publishers can corroborate a market through a shared offering or an explicit category heading for the named company's alternatives. A narrower phrase within the same offering need not cause ambiguity. A promotional statement on a branded overview needs separate comparison evidence. These checks confer no authority to quote a price.

### Semantic competitor verification

After local ranking the [verifier](../marketlens/semantic.py) can fill open places from the planner’s remaining proposals. It needs a cited target offering and either one independent head-to-head comparison or two independent comparison publishers describing the proposed rival’s task. An unknown company, a shared ticker, a customer story or an integration alone cannot meet this test. Market and product exclusions still apply. A screened company overview can supply a different phrase when the buyer uses different words from both vendors. The submitted scope goes to the reviewer unchanged when the buyer supplied it.

The planner proposes up to six names. A single batch carries at most six target excerpts, nine candidate and task combinations and three comparison excerpts per combination. The model can identify a substitute, a different approach, a complement, a different need or insufficient evidence. Only the first two outcomes can add a rival. A different approach stays indirect and an emerging rival keeps its label. The graph checks the selected names, task phrases and source IDs against the supplied options, then checks the evidence threshold again using only the returned citations. A single outside comparison stays weak. Two independent sites can support moderate confidence. The original local results keep their places.

The review has no search tools or retry loop. A failed review leaves local evidence in place. The app and Markdown put citations beside both task phrases. JSON includes the supporting IDs in `candidate.semantic_evidence`. Product facts, required capabilities, domain checks and price eligibility still require their own evidence. The [offline verification cases](../tests/test_semantic.py) and [request accounting tests](../tests/test_semantic_budget.py) exercise the implementation with simulated replies.

### Company and market evidence

A company’s branded product heading can define a short form with three to six initials. Each letter must match the expanded task. For a broader scope such as “security platform”, the expansion must include the requested subject and the same page must explicitly associate the abbreviation with the product type. Rival evidence is checked within its own list entry. The branded source explains the abbreviation and adds no independent vote. Issuer symbols and ambiguous expansions are excluded. Two outside publishers can also corroborate a buyer-supplied offering without confirming a price domain. See the [scoped Zscaler replay](../reports/zscaler-2026-12-25.md).

For companies with several divisions, the resolver reads later offering sentences, product subtitles and named segments. It can also identify a shared activity in explicit statements that two vendors compete in a market. It removes exchange annotations for matching and retains the original citations. If several categories have independent support, the quality and number of qualifying comparisons can distinguish them. An unresolved tie can guide a targeted lookup. No model suggestion can settle that tie by itself.

When external publishers already establish the market, an additional company lookup must leave room for a targeted comparison with a planner, or for both a general comparison and a supplier lookup without a planner. See the [live briefing](../reports/baker-hughes-2026-12-25.md) and [offline regression tests](../tests/test_market_recovery.py).

A known product or a name extracted from comparison text must appear near evidence of the buying task. The rules discount add-ons, irrelevant product categories and explicit market exclusions. A single generic list mention does not qualify. A direct head-to-head can qualify with limited support.

Before selecting three results, ranking collapses a name prefix and a product when their citations agree and every occurrence of the prefix belongs to the longer name. Conflicting verified domains or distinct evidence keep them separate. A live result with zero rivals is partial and ineligible for reuse as a completed report. See the [CrowdStrike verification](../reports/crowdstrike-2026-12-25.md).

Discovery prioritizes outside evidence over vendor-only comparisons. It then prioritizes direct rivals over indirect and emerging candidates and considers the required capability, buyer and market fit, corroboration, direct comparisons and the number of independent publishers. Related hosts and repeated excerpts count once. Known vendors and copies of their claims cannot increase independent confidence. For otherwise equal direct comparisons, earlier results take priority. Alphabetical order resolves remaining ties. Evidence strength is qualitative. The proposed 35/25/20/10/10 weights have not been calibrated, so they do not determine rankings. Price segment is difficult to establish at discovery and is checked later when terms are available. Search prominence does not establish competitive strength.

The local vocabulary covers project management, online stores, vacation rentals, process intelligence, PostgreSQL, data platforms and AI development tools. Aliases, publisher bias and missing regional evidence can affect the results. The user can change scope and review the cited comparisons.

## Verification and cost controls

- One fresh search adapter reserves every request under a lock before network access. The selected ceiling is 3–8 searches for Quick, 3–15 for Standard or 3–25 for Deep. Discovery, product evidence and opt-in follow-up share the cap. Workers receive assigned categories before parallel research begins. The opt-in pass allows up to one extra search per subject if slots remain. There is no retry loop.
- Product facts must match a passage from the same subject and evidence type. News requires an event signal and a publication date in the selected inclusive window. Publisher dates can differ from release dates. Missing coverage is a gap.
- Prices require a recognized vendor domain and a pricing, plan or fee path. Vendor blogs, unknown domains and incomplete prices remain unverified. The requested country and quantity do not prove eligibility. A bare dollar symbol does not establish currency. No live cross-plan arithmetic is performed.
- The curated example calculates monthly seat rate × 10 × 12 using decimal arithmetic. Before rendering, the loader checks the rates against the cited official pages' saved excerpts, units, region, quantity, cadence, offer notes, common capability and annual totals. Discounts are assumptions to confirm.
- Manual Standard Research with LangChain structured output selects cited passages in four profile calls at most. A comparison call may select the lead rival, opposing product evidence and an update. With the optional discovery call this totals at most six requests. The decision is rendered from checked identifiers. Invalid or unavailable model selections are rejected or replaced with rules and a visible warning. Deterministic verification is a stage within the four-role workflow.

## Cost and failure handling

The [run controls](../marketlens/controls.py) show the submitted limits above all three live actions. Initial Auto settings allow 120 seconds, 15 search requests and two model calls with no spending cap. A zero cap permits cached results only. For a positive cap, the app checks [session billing settings](../marketlens/billing.py) for the selected search provider and direct OpenAI model, if applicable. OpenRouter uses built-in price ceilings. See [setup](setup.md#research-limits-and-billing-settings) for rate units and the [billing tests](../tests/test_billing.py) for provider changes.

The [usage display](../marketlens/usage_display.py) reports time remaining, requests and estimated cost while work runs. Missing cost data leaves the total unavailable. Known amounts and temporary reservations appear separately. Completed reports use their original usage records, even after the draft changes. [Offline checks](../tests/test_usage_display.py) cover missing receipts, cancellation, concurrency and replay labels.

The default research path shares a four-worker pool across all companies. One worker owns one HTTP session. Simultaneous identical requests share a future for the duration of the run. Failed requests never enter the successful result cache. A terminal account error stops queued work. Searches that already reached the provider can still consume credits.

Deep Agents uses completion hooks after tool results are recorded. The supervisor finishes after its delegation. A specialist can finish when its allowed discovery queries are exhausted, when a comparison is accepted, or when it has completed the required searches and left a note with no remaining proposal to consider. The hooks leave search decisions and evidence review with the assigned specialist.

Only the current Streamlit session can reuse the last successful report for up to ten minutes. Reuse requires a matching scope, mode, policy and date. Partial results and empty shortlists are excluded. **Update news** refreshes news and can reuse fresh evidence for other topics. **Refresh** bypasses the evidence cache. Both actions start a new run and can incur charges.

## Validation record

The offline tests include twelve industry and mode combinations. A fresh installation opens the [curated Asana sample](../samples/asana.md). **Developer workspace → Offline runs · Asana → Replay Deep Agents** produces the [scripted replay](../samples/asana-deep-replay.md). The companion [JSON](../samples/asana-deep-replay.json) records simulation status, usage, source IDs, the unranked target and the three competitors.

| Scope | Evidence | Limit |
|---|---|---|
| Auto replay | Archived Asana excerpts, three ranked rivals and the original baseline | 14 simulated searches, no models |
| Auto escalation | [Offline graph tests](../tests/test_auto.py) verify a single delegated gap, model ceilings, provider failure, pricing conflicts and retained evidence. [Discovery tests](../tests/test_auto_discovery.py) check when an empty shortlist permits a second pass. | Simulated HTTP and SDK responses |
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

Native HTML controls and CSS handle all comparisons and source previews locally. The full register is under Supporting evidence. The export buttons serialize the original briefing. Changing the scenario never overwrites prices, ranking, action or evidence. Only a submission through `marketlens/controls.py` can start live research. Opening a popover, copying a scope or running an offline example cannot authorize provider use.

## Briefing evaluations

The [evaluation pipeline](evaluation-pipeline.md) maps each stage to its runtime checks, offline tests and optional reviews. The [live Asana study](../reports/asana-exa-deep-2026-12-26.md) shows how to interpret a partial run.

The [evaluation panel](../marketlens/eval_panel.py) places optional feedback below the evidence and the model review in the [developer workspace](../README.md#developer-workspace). The [local store](../marketlens/eval_store.py) ties both to a fingerprint of the original JSON. User feedback stays on the host. A separate [judge](../marketlens/judge.py) receives the report and its evidence on explicit submission. It has no search tools or access to feedback. The [offline summary](../benchmarks/feedback.py) separates user responses and judge scores. See the [evaluation guide](briefing-evaluations.md) for the rubric and limitations.

## Trajectory evaluations

The [Asana verification report](../reports/asana-exa-rerun-2026-12-26.md) compares the original, intermediate and final live traces. The [regression guide](evaluation-pipeline.md#asana-regressions) links to the offline reproductions.

[Run-local tracing](../marketlens/trajectory.py) follows the validated request through graph nodes, delegated tools, provider lookups, screening, verification and the final comparison. The [checks](../marketlens/trajectory_checks.py) match actual tool dispatches with authorizations and compare screened packets with worker inputs. [Retrieval scores](../marketlens/retrieval.py) measure subject mentions and link screened passages to the final source register. The [trajectory guide](trajectory-evaluations.md) describes storage and the boundary between live operational signals and labeled offline measurements.
