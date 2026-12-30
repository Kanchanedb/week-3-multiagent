# MarketLens decision history

**28 December 2026 · Foundation through V1.16.0**

MarketLens started with a request to find three competitors. The harder question was whether a buyer had a good reason to switch. We used concrete failures to guide each change, then replayed the same cases to see what improved.

## Decisions at a glance

| Milestone | Decision | Why it mattered |
|---|---|---|
| [Foundation and V1](#foundation-and-v1) | Research the target alongside up to three direct rivals. | A buyer needs a reference point and a reason each rival belongs. |
| [V1 and V1.1](#v1-and-v11) | Keep LangGraph in control. Let Auto use deeper research selectively. | Delegation can resolve a difficult question. It also costs time and money. |
| [V1.1 workspace](#v11-workspace) | Put the executive finding, comparison and proposed test together. | A buyer can see when an offer changes the conclusion. |
| [V1.2](#v12) | Require product-specific evidence and flag uncertainty. | A credible rival can still fail a must-have requirement. |
| [V1.3](#v13) | Reserve spending before dispatch and reuse cited evidence. | Teams can refresh a report without paying for every search again. |
| [V1.4](#v14) | Compare two routes on the same three offline cases. | Repeatable tests reveal both missed facts and unsupported claims. |
| [V1.4.1](#release-141) | Check offer eligibility, rival order and dated events. | A buyer needs the terms of the actual plan and a description of what changed. |
| [V1.5.0](#release-150) | Keep model billing separate from research depth. | Teams can use OpenRouter credits while retaining Tavily search and an explicit fallback policy. |
| [V1.5.1](#release-151) | Show the requested company when research stops. | A failed Celonis search previously left a downloadable Asana sample on screen. |
| [V1.5.2](#release-152) | Match database and analytics competitors by workload and product aliases. | Relevant comparisons disappeared when publishers used different names or category wording. |
| [V1.5.3](#release-153) | Recognize AI development tasks and keep the stronger excerpt for repeated URLs. | A Blitzy run found 17 potential comparisons and still produced no briefing. |
| [V1.6.0](#release-160) | Expand weak searches before ranking, classify competitors and cap the entire run. | Buyers can find unfamiliar products and see why a candidate needs more evidence. |
| [V1.7.0](#release-170) | Begin with a company name and derive the market from cited descriptions. | A new business no longer inherits the example’s category, buyers or geography. |
| [V1.7.1](#release-171) | Exclude the target’s stock symbols and use the buyer’s scope to choose market language. | A comparison had treated Baker Hughes and BKR as competitors. |
| [V1.7.2](#release-172) | Let the planner inspect company evidence before requiring a category. | A broad heading or an unparsed description could block a useful comparison. |
| [V1.7.3](#release-173) | Use corroborated market headings and flag empty shortlists. | CrowdStrike returned only news even though multiple comparisons named the market. |
| [V1.7.4](#release-174) | Check competing business lines and reserve room for a targeted comparison. | A company-only search can identify a common market even when the vendor site remains unverified. |
| [V1.8.0](#release-180) | Choose Exa or Tavily independently of the model. | Every agent uses the selected account and the briefing identifies its search costs. |
| [V1.9.0](#release-190) | Review differently worded offers against the same buyer need. | The shortlist can include a cited substitute when local vocabulary misses it. |
| [V1.9.1](#release-191) | Check labelled abbreviations and scoped company descriptions before dismissing a comparison. | A product heading can explain how publishers describe the same buyer task. |
| [V1.10.0](#release-1100) | Add Context.dev search and optional page reads within a single request limit. | A missing product description can be checked without treating the same URL as independent evidence. |
| [V1.11.0](#release-1110) | Rate the completed briefing and request a separate model judgment. | Buyers can report whether a decision got easier. A model can flag evidence gaps without rewriting the comparison. |
| [V1.12.0](#release-1120) | Trace the research path and score retrieval separately from the final answer. | A bad query can produce the expected report on a closed archive. |
| [V1.12.1](#release-1121) | Protect company assignments, verify comparison references and test real extraction misses. | A completed handoff can contain no evidence, and a cited value can describe a feature instead of a price. |
| [V1.13.0](#release-1130) | Separate search intents and rank eligible passages before analysis. | The previous run used no evidence from its second discovery query or either follow-up. |
| [V1.13.1](#release-1131) | Check corroboration and verified gaps before another lookup. Count new evidence per attempt. | A second query can add evidence, duplicate a lookup or chase an already answered question. |
| [V1.14.0](#release-1140) | Establish the company’s offering before finalizing the shortlist. | Product evidence can guide a search outside familiar markets, and copied example settings no longer follow a new company by default. |
| [V1.14.1](#release-1141) | Let Auto retry an empty shortlist when Deep Research is allowed. | The original Gen Academy run finished at Quick Scan with 17 searches unused. |
| [V1.15.0](#release-1150) | Check an offering when comparisons are scarce. Put the decision first and give developers a separate workspace. | Buyers can get a cited partial briefing within the Standard limit and see what to do next without reading run logs. |
| [V1.15.1](#release-1151) | Open Developer workspace beside New research. | The owner can inspect the current run and return to the same briefing in one tab. |
| [V1.15.2](#release-1152) | Group Agent evals and LLM as judge above the run details. | Developers can see which checks cover the research process and which review covers the finished briefing. |
| [V1.16.0](#release-1160) | Start with the buyer’s question and keep run limits visible. | Readers can see the scope and spending decision together. Provider rates stay in the developer workspace. |
| [Week 4 evaluation](#why-did-the-same-build-score-3030-and-830) | Keep the references, scorer and product revision visible. | A reviewer changed 26 expected answers. The revised checks exposed failures the original study missed. |
| [Week 4 discovery](#when-does-a-repeated-name-warrant-a-search) | Check the shared task before ranking a lead. | A buyer can inspect why the workflow checked a name, qualified a rival or stopped. |

### Where we stand

**Week 4 recovered 21 of 22 failing cases.** The [published comparison](../../reports/week4/working-tree/README.md) rose from 8/30 to 29/30 on the same reviewed requests. A separate [offline replay](../../benchmarks/week4/working_tree.py) of `8428b6a` matched those verdicts. The remaining case expects a search the request disables. The three experiments used archived and synthetic evidence. The [original notebook](../../notebooks/week4.ipynb) covers the first study. The expanded local notebook compares all three.

**Readers can check uncertain comparisons.** [Cited qualifications](../../marketlens/qualification.py) explain missing proof and separate leads from ranked rivals. The [event timeline](../../marketlens/trace_panel.py) shows the reasons behind recorded discovery decisions.

**Saved briefings open in one click.** Under [Developer workspace](../../README.md#developer-workspace) → Offline runs · Asana, both View buttons open the selected report in the same tab. Replays keep their steps visible for inspection.

**V1.16.0 makes research limits visible before a run.** [New research](../../README.md#run-new-research) gives each of the five objectives a question and brings the relevant settings forward. The reader can review time, requests and estimated spend before, during and after research. A missing rate on a positive cap links to the [billing settings](../../marketlens/billing.py) in the same session. The [offline notebook](../../notebooks/marketlens.ipynb) shows how the question changes the evidence checks, how workers share results and how citations reach the final briefing.

**The [live Gen Academy check](../../reports/gen-academy-exa-standard-2026-12-27.md) recovered a cited company description.** Both runs stayed within a combined 15 searches and two model calls. The company’s own account supports a partial briefing only.

**V1.15.2 makes both evaluations visible together.** In [Developer workspace](../../README.md#developer-workspace), Agent evals lists the three views of a recorded run. LLM as judge explains that each new model review costs money.

**V1.15.1 uses one launcher.** Open [Developer workspace](../../README.md#developer-workspace) from the header to inspect the current run. Back to briefing returns to the reader. Both views share the same downloads.

**V1.15.0 puts the decision and next step on one page.** The comparison leads into four supporting sections and an optional feedback question. The [developer workspace](../../README.md#developer-workspace) holds offline runs, diagnostics and model review. Both views export the original briefing.

**V1.15.0 checks an offering when comparisons are missing.** In the [offline Exa test](../../reports/gen-academy-exa-standard-2026-12-27.md), the revised search found a second publisher within the same seven simulated requests. A copied description still failed verification.

**V1.14.1 explains the selected depth and retries empty discovery.** [The Gen Academy check](../../reports/auto-discovery-1.14.1.md) reproduced the earlier Quick Scan and verified a Deep Research assignment with the same offline inputs. A subsequent live run confirmed the escalation with 18 searches remaining.

**V1.14.0 brings company evidence into discovery.** In the [offline comparison](../../reports/cross-industry-1.14.0.md), the prior workflow missed all 12 cases where a product lookup supplied the key description. The revised workflow recovered the expected rival in each case. The six industries and two simulated provider paths measure a specific failure mode. Live coverage across industries remains unmeasured.

**V1.13.1 measures the contribution of each search.** The [live comparison](../../reports/asana-exa-efficiency-2026-12-26.md) shows 14 of 15 attempts adding retained evidence, up from 12 of 16. ClickUp replaced Smartsheet. A separate fixed synthetic comparison keeps the same four subjects and measures request counts and verified coverage.

**V1.13.0 separates retrieval from field coverage.** The [new live comparison](../../reports/asana-exa-retrieval-2026-12-26.md) retained two fewer passages while covering one additional field. The same four products were assessed. The new follow-up found Wrike positioning. Smartsheet pricing remains unverified.

**V1.12.1 closes the Asana run failures.** The [live comparison](../../reports/asana-exa-rerun-2026-12-26.md) shows all four company workers supplying evidence and an accepted comparison. The 30 incident regressions include the two additional failures observed during verification. The live result still lacks Smartsheet pricing and monday.com positioning.

**V1.12.0 adds per-run trajectory checks.** The [new benchmark](../../reports/trajectory-1.12.0.json) caught an off-topic tool argument that the briefing checks missed. Live tracing exposes search activity and passage retention. The precision and recall figures below use only the fixed development evidence. A [subsequent live Exa run](../../reports/asana-exa-deep-2026-12-26.md) revealed a missing worker result and two extraction errors. The [evaluation pipeline](../evaluation-pipeline.md) explains how to inspect them.

**V1.11.0 adds two review methods.** The [evaluation guide](../briefing-evaluations.md) explains local user feedback, paid model reviews and the separate score summaries. Tests used simulated replies and temporary feedback. Independent human review and live judge calibration remain open.

**V1.10.0 adds Context.dev.** The [two approved Zscaler requests](../../reports/context-dev-1.10.0.md) returned eight screened results and one separately requested product page for three reported credits. A local replay identified the offering but could not verify a rival from those excerpts alone.

**V1.9.1 recovered Netskope in an offline replay.** The [Zscaler check](../../reports/zscaler-2026-12-25.md) separates the reported failure, the one authorized company-only run and the corrected results. Enterprise fit remains unverified.

**V1.9.0 adds semantic competitor verification.** The [offline tests](../../tests/test_semantic.py) show how a proposed rival can qualify when the companies describe their work differently. The buyer sees both phrases with separate citations. The tests used simulated model replies. Live accuracy remains unmeasured.

**V1.8.0 adds Exa search.** One authorized Exa request returned a usable source. The [verification notes](../../reports/exa-search-1.8.0.md) separate this connection check from the simulated multi-agent runs.

**V1.7.4 produced a live Baker Hughes briefing.** The [authorized search](../../reports/baker-hughes-2026-12-25.md) found two oilfield services rivals from the company name alone. The price and product coverage gaps preclude a switching recommendation.

**V1.7.3 recovered two rivals from saved CrowdStrike results.** The [CrowdStrike verification](../../reports/crowdstrike-2026-12-25.md) distinguishes the original report, a paid reproduction and the corrected offline replay.

**V1.7.2 improves company-only discovery.** The [company discovery checks](../../reports/company-discovery-1.7.2.md) separate the reported failures, simulated model calls and a targeted public excerpt replay.

**V1.7.1 checks the company behind a name.** The [adaptive search audit](../../reports/adaptive-search-1.7.1.md) records the ticker failure, the remaining configured hints and the limits of the synthetic checks and archived replays.

**V1.7.0 accepts company-only searches.** The [company search checks](../../reports/company-search-1.7.0.md) cover manufacturers, service businesses, companies sharing a name and an archived Blitzy replay. Market coverage still depends on the available public evidence.

**V1.6.0 adds adaptive discovery.** The [offline checks](../../reports/discovery-1.6.0.md) show how additional evidence changed the Blitzy shortlist. The selected limit includes discovery, product research and optional follow-up. A live provider comparison is still open.

**V1.5.3 recovered Blitzy alternatives.** Two public search samples yielded different candidates for the same enterprise AI SDLC request. The [briefing and replay notes](../../reports/blitzy-2026-12-25.md) record the evidence and remaining gaps.

**V1.5.2 improved competitor discovery.** A [public excerpt replay](../../reports/data-discovery-2026-12-25.md) found one candidate for EDB and three for Databricks. Both shortlists had been empty on the same excerpts. No account credits were used.

**V1.5.1 verified the Celonis workflow.** One approved live Quick Scan used 13 Tavily credits and zero model calls. The [Celonis briefing](../../reports/celonis-2026-12-25.md) lists three rivals with moderate confidence. All four prices remain unverified.

**V1.5.0 added OpenRouter.** A read-only authentication check succeeded. Model generation, tool use and cost reporting were exercised offline for that release. A subsequent interrupted Standard attempt is recorded separately below.

**V1.4.1 passed offline verification.** The release includes a captioned demo, a tested ZIP, a four-role architecture diagram and a workbook for independent review. The human evaluation is still pending.

**Public web scans are complete.** The [second pass](../../reports/public-web.md) filled seven of nine rival slots across three markets. The separately funded Asana pilot remains on hold. Its proposed $0.42 cap is an estimate only.

> **How to use this record.** Each decision has an ID from D01 to D75. The two architecture records, dated 24 December 2026, describe the original plans. Where the shipped behavior differs, this history follows the implementation. Test counts come from separate reviews.

**Evidence** · [Project overview](../../README.md) · [Architecture decisions](../ADR-001-deep-agents-and-langgraph.md) · [Quality review](../review.md) · [Offline results](../../reports/evaluation.md)

---

## Foundation and V1

### Start with a buyer and a baseline

The brief called for a working research agent, sample briefings, a demo and a shareable project. The first live workflow sent researchers to competitors only. A curated example supplied Asana's price, but the system needed to collect equivalent evidence for any target.

**D01. Choose the code track.** Use Python, LangChain and LangGraph with Streamlit. Tavily covers both web and news search and satisfies the brief's choice of providers. Exa, Context and a separate n8n implementation were left out. Keeping one provider simplified attribution and request accounting.

**D02. Keep a path that runs without model credits.** An OpenAI quota issue prompted separate connection checks, local extraction and saved examples. The project moved to a dedicated local folder to simplify setup. The locked environment and local configuration keep credentials out of the submission.

### Who owns each decision?

| Role | Responsibility |
|---|---|
| Orchestrator | LangGraph holds typed state, assigns work, joins results, enforces limits and assembles the briefing. |
| Discovery | Screen for a shared buyer task, audience and market. Explain each rank and return fewer rivals when support is thin. |
| Company research | Gather product, price and dated news evidence in parallel for the unranked target and up to three rivals. |
| Analysis | Compare equivalent terms, explain why a buyer might switch or stay and propose a test that could change the decision. |

**D03. Apply the same evidence rules to every company.** Deterministic checks validate the source, supporting passage and date. V1.2 strengthened product attribution. The target never takes a ranked slot. The proposed 35/25/20/10/10 weights for use case, audience, comparison evidence, geography and price segment remained a hypothesis. The implemented ranker prioritizes evidence of fit and independent support over raw mentions.

### The three questions in every briefing

1. **Who are we really competing against?**
2. **Why would customers choose them over us?**
3. **What is changing, and what should we do about it?**

The question-led format drew on Social Capital Research. Every answer should distinguish facts, calculations, assumptions and gaps. The third answer includes the strongest counterargument, a next action and what would change it.

**Evidence** · [Setup](../setup.md) · [Briefing template](../briefing-template.md) · [Workflow](../../marketlens/workflow.py) · [Ranking](../../marketlens/search.py)

---

## V1 and V1.1

### Delegate selectively and keep control of the run

**D04. Add Deep Agents as an option.** Fixed searches were predictable but could miss a renewal clause. A supervisor using the LangChain Deep Agents SDK can plan and delegate discovery, company research and comparative analysis. LangGraph controls which stages run, verifies the evidence and decides when to stop.

Specialists can search, retrieve returned sources and keep notes for one run. Their tools expose no shell, credentials or unrelated host files. Only manually selected Deep Research delegates initial discovery. This preserves a simpler route for ordinary research.

> **What the V1 review changed.** A pricing parser failure came after 16 searches. Four revised queries on resume brought the development attempts to 20. The team added shared reservations and removed redundant model turns. In a separate scripted benchmark, Deep fell from 29 to 17 model requests while retaining 14 searches and six specialist assignments.

**D05. Make Auto the V1.1 default.** Pick a landscape, pricing, entry, strategy or monitoring objective. Start with one Tavily pass. Check the evidence against that objective, then reuse the shortlist, baseline and citations. Interpret existing evidence when useful. Investigate only material gaps that another search could resolve. Preserve verified work if a provider fails.

| Selection | Model requests | What the user permits |
|---|---|---|
| Quick Scan or Auto capped at Quick | 0 | Tavily search with local extraction. |
| Auto capped at Standard | Up to 1 | Default. One optional comparison using verified profiles. |
| Manual Standard | Up to 5 | Analyze up to four products and compare them. |
| Deep Research | Up to 36 | Manual delegation or authorized Auto escalation. Also capped at 48 tool calls and six turns per agent loop. |

**Why the figures differ.** Architecture decision record 002 allowed five Standard calls. Local extraction in Auto removed the need for four of them. The shipped one-call Auto rule supersedes that estimate. Manual choices pin the path.

**Spending rules.** Two discovery searches plus three per product give 14 basic searches. One optional follow-up per affected product raises the shared ceiling to 18. Auto needs Deep permission and follow-up permission to delegate an investigation. The provisional 0-3, 4-7 and 8-14 bands suggest Quick, Standard and Deep. A score never authorizes spending.

**Evidence** · [ADR 001](../ADR-001-deep-agents-and-langgraph.md) · [ADR 002](../ADR-002-auto-research.md) · [Implementation](../plan.md) · [Model limits](../../marketlens/models.py) · [Review](../review.md)

---

## V1.1 workspace

### Show when a discount reverses the decision

The UX audit found the desktop comparison 1,167 pixels down the page. The regular-price counterargument appeared at 3,405 pixels. The next action appeared at 3,543 pixels on desktop and 6,447 on mobile. A reader could leave with a saving that depended on an unconfirmed discount.

**D06. Combine the strongest parts of three reviewed designs.** The team approved Competitive Workspace as the primary interface. The other designs contributed a summary and an action tied to each rival.

| Design | What we kept | Reader benefit |
|---|---|---|
| Competitive Workspace | A visible target column, rival selector and differences filter | Compare the same term across products. On phones, keep the target beside one rival. |
| Executive Intelligence | A short, cited executive finding above the grid | See the main conclusion and the condition that could reverse it. |
| Strategic Advisor | Reasons to switch or stay, a test and decision criteria | Choose a rival and see which buyer behavior to measure. |

### The Asana example that changed the design

The reviewed example uses ten US seats and twelve months of annual billing. These are archived scenarios, with taxes, migration and add-ons excluded. Renewal eligibility remains unconfirmed.

| Offer in the archive | Per seat per month | Annual team cost | Against Asana |
|---|---:|---:|---|
| Asana Starter | $10.99 | $1,318.80 | Baseline |
| ClickUp Core offer | $9.00 | $1,080.00 | $238.80 less |
| ClickUp Core regular rate | $12.00 | $1,440.00 | $121.20 more |

> **Proposed action.** Before offering a discount, test the chat-to-task handoff for two weeks. Compare missed handoffs and setup time. If outcomes tie, check whether confirmed savings cover migration and training. This experiment has not been run.

**D07. Separate reading from spending.** Use the Strategic Advisor forest green, teal and mint across desktop and mobile. Keep New research and its limits separate from the briefing. The price switch belongs only to the reviewed example. Filters, source previews and Markdown or JSON exports use the existing evidence. Exports keep the original scope, rates and recommendation.

**Evidence** · [Curated Asana](../../samples/asana.md) · [Workspace](../../marketlens/workspace.py) · [Display tests](../../tests/test_workspace_data.py)

---

## V1.2

### Check the buyer’s requirements before recommending a switch

**D08. Apply the same four evidence checks in every mode.** The review reproduced four ways a plausible answer could mislead a buyer. Each became a regression test. The checks run locally on collected evidence.

| What went wrong | Decision and consequence |
|---|---|
| Microsoft Teams evidence appeared under Microsoft Project because both use microsoft.com. | Check the product name, approved aliases, URL, title and individual passage. A vendor domain alone cannot establish which product a claim describes. |
| A source denied a required feature, yet an unrelated feature allowed a recommendation. | Record an explicit capability verdict. Screen the rival again before recommending it. Keep the evidence that explains the decision. |
| An extra word hid a conflict between two prices for the same plan. | Match plan, region, currency, unit, quantity, billing, dates and promotion. For equivalent offers that still disagree, cite both sources and withhold the rate and savings. |
| Copies on sibling domains made a claim look independently corroborated. | Group related publishers and repeated content. Exclude vendors and copies of their claims from independent corroboration. |

### What the capability labels mean

- **Supported.** An affirmative passage supports the requirement. Other evidence and plan eligibility still matter.
- **Unsupported.** An explicit denial excludes the rival from a replacement recommendation for that requirement.
- **Unverified.** The available material cannot resolve the question. Give conditional guidance and identify what to check.
- **Conflicting.** Preserve evidence on both sides and investigate before recommending a switch.

**D09. Count coverage separately from confidence.** Show pricing, features, positioning, dated news and requirement coverage across the target and rivals. A feature list alone cannot establish who a product is for.

> **Asana check.** In the V1.4 replay, only Asana and ClickUp explicitly support “Gantt charts.” Wrike and monday.com remain unverified on that wording. None of the four positioning fields has enough evidence. A missing statement does not prove a product lacks the feature.

The checks favor caution. New product aliases, unfamiliar wording and publication ownership can require human review.

**Evidence** · [Trust regressions](../../tests/test_trust.py) · [Product checks](../../marketlens/products.py) · [Capability rules](../../marketlens/capabilities.py) · [Asana replay](../../samples/asana-auto.md)

---

## V1.3

### Control spending before a request leaves the app

**D10. Add a per-run spending ledger and deadline.** Request counts alone cannot describe token charges. Each worker reserves an allowance before dispatch. The ledger counts attempted searches, records reported input and output tokens and holds unknown usage. A capped run blocks a path when the required rates or context limit are missing.

The default deadline is 120 seconds. Stop research halts new dispatch and waiting. A request already sent may still cost money. The report keeps available verified findings, discloses partial results and records elapsed time, reuse and changes in evidence coverage.

**D11. Reuse only evidence that contributed citations.** Keep the cache in the same session and recheck the evidence. News expires after 10 minutes, pricing and discovery after 30 minutes, and product features after two hours. Update news refreshes that category. Refresh bypasses the target's cached searches.

| Offline Auto scenario | New searches | Reused | Median time | Fields |
|---|---:|---:|---:|---:|
| Initial research | 14 | 0 | 327 ms | 16 |
| Update news | 4 | 10 | 91 ms | 16 |
| Recheck cached evidence | 0 | 14 | 14 ms | 16 |

Three measured runs per scenario followed a warm-up. Each provider attempt used a simulated 75 ms delay. The results measure reuse in a fixed example. Production latency and invoices remain unknown.

### Why the Asana limit changed

The earlier $0.13 proposal covered an expected bill. V1.3 reserves the full configured model context plus the output limit. The following is a planning example from the budget review, using pay-as-you-go assumptions and one optional GPT-5.4 mini call.

| Cost component | Calculation | USD |
|---|---|---:|
| Search allowance | 14 basic searches at $0.008 each | $0.11200 |
| Illustrative model usage | 3,000 input and 1,200 output tokens | $0.00765 |
| Expected total in this example | Searches plus illustrative usage | $0.11965 |
| Minimum allowance for both steps | Searches plus 400,000 input and 1,200 output tokens reserved | $0.41740 |

> **Decision pending.** At $0.75 per million input tokens and $4.50 per million output tokens, the offline check blocked the model step at $0.13 and allowed it at $0.42. The $0.42 proposal is an estimated limit for one run. Provider billing and user authorization remain separate.

**Evidence** · [Spending ledger](../../marketlens/runtime.py) · [Runtime tests](../../tests/test_runtime.py) · [Benchmarks](../review.md) · [Operator guide](../../README.md#time-and-spending-limits)

---

## V1.4

### Test both correct answers and justified gaps

**D12. Fix the inputs before comparing routes.** We compared Auto and scripted Deep Agents on the same cases. We scored pricing, features, positioning and dated news for each product. Three cases with four products each gave 48 labelled field slots per route.

| Case | Evidence | What the case tests |
|---|---|---|
| Asana | Curated archive | Separate explicit Gantt support from related wording. Leave unsupported buyer positioning open. |
| Shopify | Synthetic | Withhold conflicting BigCommerce prices and the blog-only WooCommerce offer. Avoid currency conversion. |
| Airbnb | Synthetic | Preserve a Booking.com contradiction. A percentage fee and nightly rate cannot establish total trip cost. |

A first run on V1.3 found 37 of 38 supported fields. The missing monday.com announcement had a feature headline with no event verb. A narrow rule now accepts a matching release sentence on a dated first-party update and preserves qualifiers such as beta status.

### Results on the fixed development cases

| Measure across three cases | Auto | Scripted Deep |
|---|---:|---:|
| Expected rivals found, order unscored | 9/9 | 9/9 |
| Supported fields recovered | 38/38 | 38/38 |
| Unsupported fields correctly withheld | 10/10 | 10/10 |
| Capability verdicts matched | 12/12 | 12/12 |
| Simulated searches | 42 | 42 |
| Simulated model calls | 0 | 51 |

**D13. Keep Auto as the first pass.** Deep recovered no additional labelled fields on these inputs. Revisit the default if deeper research consistently resolves important gaps on new cases at an acceptable cost. The six runs share three cases, and the results cannot establish accuracy on an unseen market or the performance of a live model.

**Release checkpoint.** The V1.4 project and a clean extraction of the submission ZIP each passed 253 tests. The versioned MarketLens-v1.4.zip records this checkpoint. The older unversioned ZIP contains V1.1. The original brief accepted a ZIP in place of a GitHub link. External submission remains separate.

> **Checkpoint counts.** Passing tests grew from 125 in V1 to 191 in V1.1, then 205 and 221 in successive V1.2 reviews, 243 in V1.3 and 253 in V1.4. These checks measure software behavior. Market accuracy requires separate evidence.

**Evidence** · [Evaluation method](../evaluation.md) · [Scorecard](../../reports/index.html) · [Results](../../reports/evaluation.md) · [Claim ledger](../../reports/evaluation.json)

---

## Release 1.4.1

### Make the example as rigorous as the research

**D14. Require evidence for the exact offer.** The original example claimed unlimited ClickUp features without a supporting passage. A dated headline could also count as a development, and the evaluation accepted the right competitors in any order. We tightened all three checks.

| Change | What the evidence now shows |
|---|---|
| Compare eligible plans only | Asana and ClickUp explicitly include Gantt charts. Wrike and monday.com keep their unit rates without annual comparisons. The excerpts establish no unlimited usage. |
| Separate buyer fit from vendor positioning | The report labels buyer fit as analyst interpretation. All four vendor positioning fields remain unverified. |
| Score order and event details | Each route matched 9/9 names, 6/6 synthetic rank positions and 9/9 dated event sentences. The reference order for Asana is unknown and remains unscored. |

**Verified.** On 25 December 2026 the local project and a clean extraction of the V1.4.1 ZIP each passed 263 tests. Across three offline cases, each route recovered 38/38 supported fields and withheld 10/10 unsupported fields. The four-role diagram, captioned demo and blank review workbook accompany the release.

**Still open.** The 43 excerpts in the review workbook come from development cases. Freeze independent reviewers’ labels before showing the reports. New cases and live provider measurements are still needed.

### Keep the live pilot separate

The earlier saved Tavily search included Trello for a broader small-team query. The narrower Asana archive includes Wrike instead. The difference reflects the scope and evidence in each run. Neither list is a current market ranking.

**D15. Keep the funded Asana pilot at estimate only.** If approved later, compare ten US seats for small teams requiring Gantt charts and 30 days of news. Use Auto capped at Standard with Strategic decision and Detailed recommendations. Keep follow-up and Deep off. Allow 14 basic searches, one optional model comparison and 120 seconds.

> **Before the next decision.** Confirm the rates and spending approval. Verify the shortlist, plan terms, capabilities, positioning, events and sources. Compare both exports and reconcile elapsed time, usage and charges before adding any live results to the demo or ZIP.

### Public web validation on 25 December 2026

**D16. Treat the shortlist as a starting point for review.** After anonymous Tavily reached its limit, a temporary Codex search connector supplied results for two Quick Scans each of Asana, Shopify and Airbnb. The six runs used 67 public queries. MarketLens recorded no usage on its Tavily or OpenAI accounts. Separate search tool charges were unavailable.

The Asana shortlist changed completely between passes. The second pass returned only two rivals each for Shopify and Airbnb. Queries and ranking rules also changed, so the comparison cannot isolate the cause. Keep uncertain slots open and verify candidates before making a recommendation. The results leave paid provider costs and model quality unmeasured.

**Evidence** · [Public web review](../../reports/public-web.md) · [Query records](../../reports/public-web.json) · [Release tests](../../tests/test_release_141.py) · [Results](../../reports/evaluation.md) · [Human review](../../reports/human-evaluation.md) · [Saved Tavily run](../../samples/asana-tavily.md) · [Four roles](../plan.md#four-roles)

---

## Release 1.5.0

### Use an existing model balance without changing the research workflow

**D17. Select a billing provider separately from research depth.** Keep the four roles and the V1.1 Auto policy. Read the provider from local configuration and let the operator choose it in New research. Direct OpenAI retains the Responses API. OpenRouter uses the existing LangChain client against its fixed Chat Completions endpoint. Only two model presets are available, each with a price ceiling. This limits choice and may reduce availability. It protects against silent substitution and keeps provider-specific pricing and usage auditable.

Tavily still handles discovery, web and news searches. Changes to the model invalidate reuse of the full briefing. A matching Tavily excerpt can be reused after verification. Entered limits govern one run across workers, including incomplete requests. The application reserves the full context and permitted output before dispatch. The D15 pilot estimate predates this provider choice and must be recalculated before any funded run.

**Verified.** On 25 December 2026, one approved read-only OpenRouter key lookup returned HTTP 200. It generated no text and made no Tavily request. In a separate offline run, 287 tests passed, including 13 OpenRouter tests. Simulated HTTP replies exercised schema selection, SDK delegation, missing keys, 401, 402 and 429 responses, request ceilings, cost receipts, report reuse and exports. Formatting, lint, type checks, six benchmark graph runs and all four saved report reproductions passed. A local browser check confirmed the Mini default, Nano selection, spending guidance and direct OpenAI override.

**Still open.** No funded inference, new search, live latency or invoice reconciliation was authorized. Check current rate ceilings and obtain a separate spending decision before a live pilot. Reassess presets if authorized tests show weaker accuracy, missing features or unavailable endpoints. Prior walkthroughs and independent evaluation status remain unchanged.

**Evidence** · [Provider configuration](../../marketlens/providers.py) · [Run accounting](../../marketlens/runtime.py) · [Transport tests](../../tests/test_openrouter.py) · [Checks and rate limits](../setup.md#openrouter-spending-controls) · [Local connection checks](../../check_connections.py)

---

## Release 1.5.1

### Keep a failed search separate from the last completed briefing

**D18. Hide the previous report and downloads during live research.** A Celonis submission with a $5 cap and no Tavily rate stopped before sending any requests. The prior Asana sample remained visible and the explanation disappeared on reopening the form. The workspace now keeps the requested company, reason and attempt counts visible across reruns. It identifies the missing rate and offers explicit restoration of the previous briefing. A result with a different scope cannot replace the report or enter the reuse cache.

**D19. Recognize process intelligence and process mining in comparison evidence.** The literal category “Process intelligence tool” missed relevant passages in synthetic tests. Vendor domains now guide retrieval while the existing comparison and citation requirements still determine the shortlist. Search filters alone no longer imply a travel task. The reader groups identical dated updates and retains both citations. Cached sources pass through the current schema after an application reload.

**Verified.** On 25 December 2026 the user authorized one Celonis search in Auto with a Standard ceiling. The completed Quick Scan for US enterprise customers took 3.97 seconds and returned UiPath, IBM Process Mining and SAP Signavio. Tavily reported 13 credits on 13 receipts. Auto made zero model requests. The $0.104 estimate uses $0.008 per search. The account charge was not measured. Local corrections to the comparison and duplicate IBM update used the same evidence. All 55 citation links in the corrected export matched its 23 source entries.

The offline suite passed 298 tests covering provider error handling, scope mismatch, a capped retry and reuse after a module reload. Formatting, lint, type checks and all six offline benchmark runs passed.

A separate interrupted run in the browser showed eight search attempts and one model request. Replaying a module reload with synthetic providers reproduced a source validation failure after model comparison. The fix preserved eight cached results in a regression test. The original exception from the interrupted attempt was unavailable.

**Still open.** Neither the shortlist nor the enterprise pricing has independent review. The interrupted Standard attempt has no completed report or reconciled bill. Validate that path live only under a separate authorization. The D15 Asana pilot remains on hold.

**Evidence** · [Live Celonis export](../../reports/celonis-2026-12-25.md) · [Workspace](../../app.py) · [Submission handling](../../marketlens/controls.py) · [Discovery and cache](../../marketlens/search.py) · [Comparison rules](../../marketlens/comparison.py) · [UI tests](../../tests/test_app.py) · [Synthetic Celonis cases](../../tests/test_process_intelligence.py) · [Spending and reload tests](../../tests/test_runtime.py)

---

## Release 1.5.2

### Recover named competitors when publishers use different market terms

**D20. Expand discovery within the existing two searches.** EDB and Databricks both produced empty shortlists in a controlled replay. D19 covered process intelligence. These buyers also need PostgreSQL, lakehouse and warehouse terms. The second query now uses related language and the matcher recognizes names such as EnterpriseDB and BigQuery. It reads labeled rows in target comparisons and checks explicit substitution statements in relevant excerpts. Each candidate still needs a shared workload and either a direct comparison or two distinct outside publishers. Known vendor claims remain separate. Product attribution rules restrict evidence on shared cloud domains.

**D21. Explain missing rivals and use workload-specific evidence.** The workspace and exports distinguish missing search results, missing comparisons and insufficient corroboration. If there is no usable baseline either, the stopped-run message retains the discovery explanation. Product searches now look for database subscriptions or compute and storage terms. Verified passages can support trials such as recovering a database or running an analytical query.

**Verified.** On 25 December 2026 the previous and revised matchers ranked identical public search excerpts. The previous matcher returned zero rivals for 15 EDB results and 17 Databricks results. The revised matcher returned Percona for EDB and Snowflake, Google BigQuery and Microsoft Fabric for Databricks. A simulated provider replay checked Streamlit and Markdown citations. All 312 offline tests, six offline benchmark runs, formatting, lint, type checks and lockfile validation passed.

**Still open.** The exact failed searches were unavailable. The public replay used assumed US enterprise scopes and no paid provider calls. One third-party EDB comparison could be read only as a search excerpt. Removing it reduced confidence in Percona to weak. Revisit the rules if fresh results miss named rivals, overstate independent support or select integrations as substitutes. No independent buyer review or live pricing assessment was performed.

**Evidence** · [Public excerpt replay](../../reports/data-discovery-2026-12-25.md) · [Discovery](../../marketlens/search.py) · [Product attribution](../../marketlens/products.py) · [Workflow](../../marketlens/workflow.py) · [Synthetic discovery tests](../../tests/test_data_discovery.py) · [Product tests](../../tests/test_data_products.py) · [Workload tests](../../tests/test_data_features.py) · [Workspace tests](../../tests/test_app.py)

---

## Release 1.5.3

### Recover AI development comparisons and explain search usage

**D22. Match the work behind AI SDLC and preserve direct evidence.** The reported Blitzy attempt found 17 of 19 results with target and comparison language, skipped pricing and stopped before model analysis. D20 still required literal wording in unfamiliar markets and overlooked product names in formatted lists and prose. Discovery now recognizes software development tasks, accepts more comparison formats and can drop generic category suffixes when a specific phrase remains. Both discovery paths retain one original excerpt for a repeated URL, preferring direct comparisons. Blitzy has a verified domain for product searches. Shared sites require product attribution. The evidence threshold and search budget remain unchanged.

**D23. Separate search receipts and model usage on stopped runs.** The previous caption used a model-only counter for all provider usage. A run with four search attempts and zero model requests could appear to have no billable activity. The caption now shows Tavily’s reported credits and receipt count when available. It marks missing search usage explicitly and reports model usage separately.

**Verified.** On 25 December 2026 two public web samples used the supplied company, category and audience with the United States assumed. Each contained 19 distinct URLs. V1.5.2 selected no rivals from either sample. V1.5.3 selected Devin from the original query sample and Claude Code and OpenAI Codex from the expanded query sample. A simulated provider replay checked the Streamlit display, exported citations and official domain used for the pricing search. A separate synthetic case reproduced the reported 17-of-19 pattern. All 324 offline tests, six benchmark runs, lint, formatting, type checks and lockfile validation passed.

**Still open.** Each replay candidate had weak evidence and each sample yielded a different shortlist. The original Tavily results and final charges were unavailable. No live account requests, independent buyer review or pricing verification were performed. Revisit the rules if direct comparisons remain hard to retrieve or task-level overlap is mistaken for complete lifecycle coverage.

**Evidence** · [Blitzy briefing and public replay](../../reports/blitzy-2026-12-25.md) · [Discovery](../../marketlens/search.py) · [Delegated search](../../marketlens/autonomous.py) · [Product attribution](../../marketlens/products.py) · [Usage reporting](../../marketlens/runtime.py) · [Synthetic discovery](../../tests/test_coding_discovery.py) · [Feature checks](../../tests/test_coding_features.py) · [Receipt tests](../../tests/test_runtime.py)

---

## Release 1.6.0

### Find additional competitors when the first searches leave gaps

**D24. Expand weak searches before committing to the shortlist.** D20 and D22 improved the initial queries and matching rules. The Blitzy samples still produced different weak candidates depending on the wording. The graph now checks company identity and can seek further comparisons before assigning product research. A single optional planner request can suggest search topics and propose names from up to 20 excerpts. Local checks require cited names and task phrases, reject unsupported matches and group related publishers. Quick Scan uses local rules throughout. A lone credible rival with missing audience, region or capability evidence can prompt another search.

**D25. Distinguish buyer fit from evidence strength.** A comparison may cover a single part of a workflow. New briefings identify direct, indirect and emerging rivals and explain the classification. Indirect and emerging candidates provide context and cannot lead a switching recommendation. This extends D08. The graph can verify an unfamiliar official site for the current run using a brand-matching domain, an attributed product description and a second confirming page. Conflicting domains leave pricing unverified. This conservative rule can miss companies whose public web addresses differ from their names.

**D26. Share a selectable limit across discovery and follow-up.** This revises the original budgets in D05 while retaining D10’s spending and deadline controls. Quick, Standard and Deep allow up to 8, 15 and 25 basic searches respectively, including optional follow-up. Auto follows its selected ceiling. Product searches are allocated before parallel work begins. A tight cap can exclude pricing and news. An explicit news refresh prioritizes news. The optional planner brings the maximum model requests to two for Auto Standard and six for manual Standard. Deep shares 36 across discovery and delegation. A terminal provider rejection closes the model path for that run.

**Verified.** On 25 December 2026 all 354 offline tests, six archived or synthetic benchmark runs, lint, formatting, type checks and lockfile validation passed. Replays of saved public excerpts returned Percona for EDB and three candidates for Databricks. The initial Blitzy sample yielded two weak indirect matches. Adding results from a related saved query yielded three moderate direct matches. The Streamlit test runner displayed the requested targets and the exports retained citations. Simulated OpenAI and OpenRouter transports checked request counts, receipts and quota handling. The local server health check passed. Browser automation was unavailable.

**Still open.** The original failed Tavily payload was unavailable. The extra Blitzy sample came from a differently worded query, and its results do not establish live retrieval quality. No account credits, live generation or independent buyer review were used for this release. Revisit the thresholds if comparison pages frequently omit buyer context, new website matches prove ambiguous or a partial substitute is promoted as a full replacement.

**Evidence** · [Offline verification and replay limits](../../reports/discovery-1.6.0.md) · [Discovery orchestration](../../marketlens/intelligence.py) · [Structured planner](../../marketlens/discovery.py) · [Company identity](../../marketlens/identity.py) · [Ranking and allocation](../../marketlens/search.py) · [Replacement checks](../../marketlens/comparison.py) · [Graph and accounting](../../marketlens/workflow.py) · [Run controls](../../marketlens/controls.py) · [Adaptive discovery tests](../../tests/test_adaptive.py) · [Simulated provider tests](../../tests/test_planner_transport.py) · [Sector coverage tests](../../tests/test_sectors.py)

---

## Release 1.7.0

### Start research from a company name across unfamiliar markets

**D27. Keep the submitted scope separate from inferred context.** D24 expanded searches within the supplied scope. The new form starts blank and requires only a company. An explicit company in the Python API also leaves omitted scope fields blank. The zero-argument example remains available. The graph uses a separate effective category for research and preserves the original request for display and reuse. Each inferred category must appear in a target citation. Explicit product, audience and market details remain the buyer’s choice.

**D28. Separate company discovery from website confirmation.** A branded overview can guide an initial search. Two independent descriptions can also support a category without establishing a website. The resolver handles legal suffixes, punctuation, accented names and corroborated references to differently named domains. A website still needs confirmation for pricing under D25. The workflow checks the supplied market and category against competing identities. An unresolved company-only collision prompts the user to narrow the scope before product research. These checks can leave legitimate small businesses unverified.

**D29. Find category suppliers when comparisons are scarce.** When the evidence supports a market, the graph can search it without naming the target. A potential competitor needs matching product or service descriptions from two independent publishers. This extends D25 with a separate contextual label. Potential matches cannot lead a switching recommendation. Under D26 the existing search and model limits still apply. A Quick run can allocate a second exploratory search to unfamiliar companies when there is room for product evidence.

**Verified.** On 25 December 2026 all 378 offline tests, six archived or synthetic benchmark runs, lint, formatting, type checking and lockfile validation passed. The Streamlit test runner submitted an invented manufacturer by name alone and displayed a potential supplier from two publishers. An ambiguous fixture stopped after two simulated searches. Adding Canada selected a fleet service. A separate name-only replay extracted Blitzy’s category from a saved title and returned three moderate candidates in eight simulated searches. The archived public samples came from differently worded queries. No live provider calls were made.

**Still open.** The tests establish behavior on supplied evidence. A company may have little public coverage, and the current extraction patterns favor English. Independent review and live coverage measurements across industries remain open. Revisit the resolver if namesakes are conflated, a marketing slogan becomes a category or an unsupported supplier is treated as a replacement.

**Evidence** · [Company search checks](../../reports/company-search-1.7.0.md) · [Request and citation schema](../../marketlens/models.py) · [Target resolution](../../marketlens/target.py) · [Website checks](../../marketlens/identity.py) · [Category vocabulary](../../marketlens/vocabulary.py) · [Supplier evidence](../../marketlens/peers.py) · [Discovery](../../marketlens/intelligence.py) · [Form](../../marketlens/controls.py) · [Graph](../../marketlens/workflow.py) · [Synthetic company tests](../../tests/test_company_search.py) · [Identity tests](../../tests/test_identity.py) · [Form and reader tests](../../tests/test_app.py)

---

## Release 1.7.1

### Keep issuer aliases out of the shortlist and let the buyer’s scope guide discovery

**D30. Resolve issuer identities throughout research.** A buyer reported that MarketLens ranked BKR against Baker Hughes. D28 checked company websites but the ranking could still treat a stock symbol as a separate company. Discovery now uses observed exchange labels, ticker statements, short names and legal forms to check proposed names and category peers before reserving the three slots. If the same URL yields different passages, an issuer declaration takes precedence over a conflicting comparison. A short uppercase name can receive an identity lookup within D26’s cap. Later evidence can remove a candidate before the briefing is compiled. Discovery notes link the source. This can use a slot that might otherwise find another supplier.

**D31. Use the market description to choose search language.** This revises the company-specific shortcuts introduced with D20 and D22. The supplied or cited category drives expansion. A directory can suggest spellings and domains. A corroborated namesake with a conflicting site requires a distinguishing category. Industry-specific lists of excluded companies have been removed. The search checks for evidence of a supplier’s own work, discounts customer and integration mentions, and uses retrieval order to break otherwise equal direct comparisons before the alphabetical tie-break. D29’s independent publisher requirement remains in place. Local vocabulary and product attribution rules can still miss unfamiliar phrasing.

**Verified.** On 25 December 2026 all 404 offline tests, six archived or synthetic benchmark runs, lint, formatting, type checking and offline lockfile validation passed. A Streamlit test submitted Baker Hughes against simulated evidence and displayed SLB, Halliburton and Weatherford with BKR excluded and its identity cited. Tests covered another issuer, a misleading model proposal, late identity evidence, legitimate uppercase brands, industrial suppliers and a domain conflict. Saved comparison excerpts still yielded one candidate for EDB and three for Databricks. Blitzy yielded two indirect candidates in one saved sample and three direct candidates with extra excerpts. The local server health check passed.

**Still open.** The original provider payload was unavailable. The issuer’s public stock page corroborates the ticker. Synthetic comparisons and archived excerpts do not measure fresh retrieval quality. No paid search, live model call or independent buyer evaluation was used in this release. Revisit the rules when a source omits issuer context, an abbreviation describes another business or a relevant supplier is lost during disambiguation.

**Evidence** · [Adaptive search audit](../../reports/adaptive-search-1.7.1.md) · [Issuer checks](../../marketlens/entities.py) · [Search ranking](../../marketlens/search.py) · [Proposal screening](../../marketlens/discovery.py) · [Adaptive exploration](../../marketlens/intelligence.py) · [Target resolution](../../marketlens/target.py) · [Supplier screening](../../marketlens/peers.py) · [Workflow](../../marketlens/workflow.py) · [Issuer and category tests](../../tests/test_entities.py) · [Synthetic graph and form tests](../../tests/test_ticker_workflow.py) · [Profile tests](../../tests/test_generic_profiles.py)

---

## Release 1.7.2

### Recover company-only searches when the first category is missing or too broad

**D32. Let the model examine named evidence before local classification succeeds.** A user reported empty results for CrowdStrike, Baker Hughes and Genesys. The D24 planner could be skipped if D27 had no usable category or retained description. The graph now sends the buyer’s original scope and named evidence to the permitted discovery pass, keeping inferred language separate. A short search phrase can guide a further lookup. An inferred category still needs a target citation. Quick Scan remains model-free. Stopped runs include the available planner status. This can use an existing model slot on a previously skipped search.

**D33. Compare supported offerings before settling on a market.** D27’s first branded title sometimes displaced specific offerings described on the same page. The resolver now checks up to eight literal offerings against comparison evidence, preferring stronger support. D28’s category checks accept branded product headings on matching sites even when the offering has its own URL path. Site confirmation and pricing checks remain separate. An explicit category still wins. D30’s issuer checks apply to the resulting shortlist.

**Verified.** On 25 December 2026 all 411 offline tests and six archived or synthetic benchmark runs passed, along with lint, formatting, type checking and offline lockfile validation. Three Quick Scan fixtures reproduced empty shortlists under the earlier rules and recovered cited rivals after the change. Three separate simulated OpenRouter runs each sent one structured discovery request. A targeted public search excerpt replay with manually supplied topic hints recovered SentinelOne, Halliburton and Five9. The Halliburton match was weak. The local Streamlit server was restarted and returned HTTP 200 on its homepage and health endpoint.

**Still open.** The original failed inputs and provider responses were unavailable. The public searches explicitly named comparison pairs. The replay does not demonstrate fresh discovery from a name alone. No live Tavily or OpenRouter call or independent buyer evaluation was made for this release. Revisit the selection rules if a company’s most frequently covered business line displaces the buyer’s intended one or provider excerpts omit the relevant offering.

**Evidence** · [Company discovery checks and public references](../../reports/company-discovery-1.7.2.md) · [Planner scope](../../marketlens/intelligence.py) · [Model contract](../../marketlens/discovery.py) · [Target evidence](../../marketlens/target.py) · [Branded pages](../../marketlens/identity.py) · [Category language](../../marketlens/vocabulary.py) · [Run diagnostics](../../marketlens/workflow.py) · [Graph and simulated HTTP checks](../../tests/test_discovery_scope.py)

---

## Release 1.7.3

### Recover the comparison market when company descriptions are sparse

**D34. Check shared offerings and market headings before abandoning a company-only search.** The original CrowdStrike report recorded two model proposals, yet D33 lacked a category to rank them against. Validated proposal tasks can now guide a bounded follow-up. Two independent sources can establish a category from joint descriptions or explicit headings for the target's alternatives. A shorter phrase nested in a corroborated offering no longer creates a false conflict. A branded promotional passage needs separate comparison support. The buyer's explicit scope and the existing pricing checks still apply. This increases coverage at the cost of reading more possible categories locally.

**D35. Count distinct rivals and report an empty shortlist as partial.** A replay exposed two listings for one product. Ranking now merges a prefix and full name only if the citations match, all shorter mentions belong to that product and the verified sites do not conflict. A live search with only the target remains available for export, explains the gap and allows a retry. It no longer counts as a successful reusable comparison. Retrying may use provider credits.

**Verified.** On 25 December 2026 the user authorized one Auto run with a Standard ceiling, up to eight Tavily searches and two OpenRouter requests. Six searches and one model call reproduced the failure. Replaying the four saved discovery responses and original model output after the heading fix identified endpoint protection, Bitdefender GravityZone and SentinelOne. Streamlit tests displayed both the partial and recovered results. All 430 offline tests and six archived or synthetic benchmarks passed, as did lint, formatting, type checks and offline lockfile validation. After restart, the local homepage and health endpoint returned HTTP 200.

**Still open.** No second paid run was made. The replay had no answers for the new product queries. It establishes a shortlist for the captured evidence and leaves prices, product capabilities and provider variability unresolved. Revisit the category rules if comparisons for unrelated business lines start displacing buyer intent.

**Evidence** · [Live reproduction and offline recovery](../../reports/crowdstrike-2026-12-25.md) · [Target attribution](../../marketlens/target.py) · [Adaptive follow-up](../../marketlens/intelligence.py) · [Ranking](../../marketlens/search.py) · [Briefing status](../../marketlens/workflow.py) · [Workspace controls](../../marketlens/controls.py) · [Guidance](../../marketlens/comparison.py) · [Discovery tests](../../tests/test_discovery_scope.py) · [Duplicate checks](../../tests/test_rank_duplicates.py) · [Workspace tests](../../tests/test_app.py)

---

## Release 1.7.4

### Identify the offering shared by companies with several business lines

**D36. Evaluate corroborated business lines separately.** A user reported seven searches and one model request for Baker Hughes. Two names had evidence but the category remained unresolved. D34 could discard multiple supported categories as conflicting or miss a later product description. The resolver now checks named divisions, multiple offerings and direct statements about a shared market. It removes stock exchange annotations for matching while keeping the original citations. The stronger comparison evidence can distinguish business lines. An explicit buyer category takes priority and unresolved ties still require evidence.

**D37. Preserve comparison capacity when checking identity.** A name-only identity lookup now asks what the company does and which segments it operates. When outside sources establish the market, the graph can still check the website if that leaves room for a targeted comparison with a planner or two searches without one. A cited task shared with a proposed rival can prioritize the next query. An unrelated business line no longer needs to appear in that query. No company-specific rival list was added.

**Verified.** On 25 December 2026 the user authorized one Auto run with a Standard ceiling, up to eight Tavily searches and two OpenRouter requests. The live run used eight credits and one model request. MarketLens inferred oilfield services, identified SLB and Halliburton with moderate confidence and excluded BKR. The live export contains eight sources. After further refinements, offline checks using the recorded responses preserved both rivals and the category at limits of eight and fifteen. The final logic used an already cited source for BKR, leaving seven citations. Three additional queries in the higher-limit simulation returned no data. Streamlit displayed the live briefing and both download options. A Quick Scan regression in search allocation was corrected. All 462 offline tests and six archived or synthetic benchmark runs passed, along with lint, formatting, static types and offline lockfile validation. Both local endpoints returned HTTP 200 after restart.

**Still open.** The original failed run's excerpts were unavailable. Synthetic tests demonstrate possible causes. Only the eight-search check used live providers. No price comparison or preferred supplier was verified. Revisit the market selection if a buyer's preferred division differs from the one best documented in comparison sources.

**Evidence** · [Live briefing and usage](../../reports/baker-hughes-2026-12-25.md) · [Company evidence](../../marketlens/identity.py) · [Offerings](../../marketlens/vocabulary.py) · [Category selection](../../marketlens/target.py) · [Query planning](../../marketlens/intelligence.py) · [Comparison rules](../../marketlens/search.py) · [Business line tests](../../tests/test_offering_options.py) · [Market recovery tests](../../tests/test_market_recovery.py) · [Search budget tests](../../tests/test_company_search.py)

---

## Release 1.8.0

### Choose one search provider across the research team

**D38. Separate web search from research depth and model choice.** This revises D01 after the user requested Exa. Exa becomes the default when its key is present, unless the operator selects a provider explicitly. Existing Tavily-only installations keep their default. The workflow gives discovery, research workers and delegated follow-ups one provider per run. Exa highlights and publication dates pass through the existing source, vendor and news checks. An unavailable provider cannot trigger a charge on the other account. The historical `tavily` identifier still means Quick Scan in saved reports.

**D39. Keep provider evidence and costs separate.** Both search caches distinguish the selected provider. The ledger counts attempts against the same shared limits while keeping Exa dollar estimates separate from Tavily credits and model usage. A capped run reserves the entered search rate before dispatch. A higher Exa estimate stops further calls, although parallel requests already sent may finish. A conservative rate can leave part of the budget unused.

**Verified.** On 25 December 2026 the user approved one live Exa search for Asana alternatives. The connection check received a usable public link and excerpt with no model call. The local research panel selected Exa and OpenRouter. All 462 offline tests passed, including simulated requests across all four modes, source screening, isolation between providers and failure handling. Six archived or synthetic benchmark runs reproduced their expected outputs. Lint, formatting, type checks and offline lockfile validation passed.

**Still open.** No complete live Exa briefing or account charge comparison was performed. Revisit the default or search options if a controlled comparison shows lower source coverage or unexpected costs.

**Evidence** · [Live check and offline verification](../../reports/exa-search-1.8.0.md) · [Setup](../setup.md) · [Search transport](../../marketlens/exa.py) · [Provider selection](../../marketlens/workflow.py) · [Search controls](../../marketlens/controls.py) · [Usage ledger](../../marketlens/runtime.py) · [Integration tests](../../tests/test_exa.py) · [Connection checks](../../tests/test_connections.py)

---

## Release 1.9.0

### Recognize the same buyer task across different descriptions

**D40. Compare the offerings after local ranking.** This extends the discovery checks from V1.6 and the company research from V1.7. The user asked for adaptive verification across companies. Requiring shared vocabulary can miss substitutes, while accepting a proposed name alone can admit a ticker, a customer or an integration. When shortlist places remain, the verifier receives a cited target offering and screened comparison excerpts for unresolved proposals. It can infer a shared task or a different approach to that task. Local checks then require the exact phrases and source IDs, one independent head-to-head comparison or two independent publishers, and a distinct company. A single comparison stays weak. Conflicting choices across unresolved divisions leave the market undecided. Prices, capabilities and switching recommendations keep their own evidence requirements.

**D41. Share the existing model allowance.** One optional batch follows the planner and reuses the selected model and available sources. Quick Scan makes no model requests. The default Auto ceiling allows two requests in total, so using both for discovery and verification leaves the final comparison to local rules. A failed review preserves the existing findings and stops further model calls. The briefing shows what the review added and links each quoted task to its source. JSON preserves those references for later review.

**Verified.** On 25 December 2026 all 490 offline tests passed. In a synthetic case the local comparison did not match “endpoint protection” to “endpoint security”. Simulated OpenAI and OpenRouter responses recovered the cited rival using two requests for both company-only and scoped runs. Other tests covered false matches, borrowed claims, conflicting citations, quota failures, timeouts and Deep delegation limits. Streamlit AppTest checked the ranking, citations, both download controls and migration of older briefings. Six archived or synthetic benchmark runs retained their expected results. Lint, formatting, type checks and offline lockfile validation passed. The local homepage and health endpoint returned HTTP 200.

**Still open.** No paid provider request was made for this release. The browser connection was unavailable for visual inspection. The controlled replies test the workflow and its safeguards. They cannot measure how often a live model distinguishes substitutes from complementary products. Revisit the evidence threshold and model allocation after a labeled live evaluation across markets.

**Evidence** · [Verification rules](../plan.md#semantic-competitor-verification) · [Verifier](../../marketlens/semantic.py) · [Discovery](../../marketlens/intelligence.py) · [Role checks](../../marketlens/search.py) · [Model budget](../../marketlens/workflow.py) · [Briefing validation](../../marketlens/models.py) · [Cited explanations](../../marketlens/report.py) · [Synthetic verification and Streamlit tests](../../tests/test_semantic.py) · [Role and identity tests](../../tests/test_competition_context.py) · [Budget tests](../../tests/test_semantic_budget.py) · [Controls and reload tests](../../tests/test_controls.py)

---

## Release 1.9.1

### Keep a buyer’s scope when sources use shorter product names

**D42. Derive short names from attributed offerings.** This refines D40. The reported Zscaler search grounded five candidates but skipped semantic review. An authorized company-only run then exposed a second problem. Both discovery and the model accepted “About Zscaler” as a task. MarketLens now filters navigation headings and generic company descriptions, screens formatted seller statements and checks abbreviations against the initials of a branded offering. When the buyer gives a broader product category, the same page must support the subject and product type. Each comparison must tie the short form to the rival. The target page explains the terminology and contributes no independent comparison vote. No company-specific competitor list was introduced.

**D43. Preserve useful evidence and say why review stopped.** Two independent publishers’ descriptions of the target’s offering can support a category supplied by the buyer. The graph keeps the entered category and audience, shows the target citations and withholds pricing while the website remains unverified. A missing target offering, identity conflict, missing rival task, scope mismatch or insufficient independent evidence now produces a more specific review explanation. Short, uppercase task descriptions can reach the model when they appear in the rival’s evidence and clear the issuer checks.

**Verified.** On 25 December 2026 the user authorized one company-only search with up to eight Exa searches and two OpenRouter requests. It used all ten requests. The invalid Cato Networks verdict from that intermediate build was excluded. Offline replays of those discovery responses and model decisions recovered Netskope with moderate confidence for the name alone and for the supplied security platform and enterprise filters. Streamlit AppTest displayed both results and both downloads. All 505 offline tests and six archived or synthetic benchmark runs passed. Lint, formatting, type checks and offline lockfile validation passed.

**Still open.** The original scoped excerpts were unavailable. The corrected scoped result reuses company-only evidence. No second paid run was made. Enterprise suitability and pricing remain unverified. Revisit the matching rules if a fresh scoped run misses a well-supported alternative or conflates a neighboring product with the one being compared.

**Evidence** · [Zscaler evidence and costs](../../reports/zscaler-2026-12-25.md) · [Category and scope rules](../plan.md#company-and-market-evidence) · [Company descriptions](../../marketlens/identity.py) · [Task language](../../marketlens/vocabulary.py) · [Scope checks](../../marketlens/target.py) · [Comparison checks](../../marketlens/search.py) · [Review screening](../../marketlens/semantic.py) · [Abbreviation and replay tests](../../tests/test_abbreviated_offerings.py) · [Formatted descriptions](../../tests/test_formatted_overview.py) · [Publisher tests](../../tests/test_scoped_offering.py)

---

## Release 1.10.0

### Read public pages when search excerpts leave gaps

**D44. Keep the search account separate from the model and require a choice for scraping.** This extends the provider selection introduced in V1.8.0. The user added a Context.dev key for search and scraping. MarketLens now offers Context.dev alongside Exa and Tavily and keeps the existing account priority. All agents use the selected search account. Optional page reads share the same request limit as searches. The ledger records attempts and reported credits separately, including receipts for unusable responses.

**D45. Use a page to improve one citation.** Search excerpts can omit the product description that explains a comparison. The graph can select one qualifying result after company lookup and check eligible vendor pages after product workers finish. Both stages share up to two reads. The model cannot supply a destination. A continuous passage can replace the excerpt under its original source ID. The checks preserve the target offering, ticker evidence and existing rivals. A cited page retains its originating search for reuse. Page reads can leave less room for other searches.

**Verified.** On 25 December 2026 the user authorized one Zscaler search and one public Zscaler page read. Both returned HTTP 200 and together reported three Context.dev credits. No other search provider or model was called. A separate offline replay of these responses identified the offering but found no verified rival. Synthetic tests exercised recovery of a missing product description, issuer aliases, rejected pages, capped spending and cache reuse. All 539 offline tests and six existing benchmark runs passed. A fresh local Streamlit session displayed Context.dev and the unchecked scraping option.

**Still open.** The live check used a separately specified product URL and did not run a full adaptive comparison. Testing whether the optional reads improve verified rival discovery across markets would require matched searches and independent review. Pricing freshness still depends on the retrieved evidence.

**Evidence** · [Live measurements and replay](../../reports/context-dev-1.10.0.md) · [Setup](../setup.md#contextdev-search-and-page-reads) · [Search workflow](../plan.md#search-provider) · [Provider client](../../marketlens/context_dev.py) · [Page selection](../../marketlens/context_pages.py) · [Workflow tests](../../tests/test_context_research.py) · [Credit checks](../../tests/test_context_budget.py) · [UI checks](../../tests/test_context_controls.py)

---

## Release 1.11.0

### Did the evidence support the report, and did the report help the buyer?

**D46. Request a separate model judgment after research.** The earlier semantic check assesses candidate fit during discovery. The new judge reviews the completed briefing against saved excerpts using the seven criteria in the human review guide. Code validates scores and reference IDs and computes the weighted result. Critical findings stay visible regardless of the total. One explicit action authorizes a separate model request outside the research budget. Reusing a saved judgment for the same report, account provider, model and rubric limits repeat charges. Reports without excerpts remain eligible for user feedback.

**D47. Record user decisions separately from model scores.** Buyers rate usefulness and decision support and can flag issues or suggest a correction. Local SQLite storage keeps one editable response per session and briefing. The fingerprint ties both reviews to the original comparison while preserving its exports. A new session can represent a returning user. The offline summary counts responses and separates samples, archives, replays and live results by search provider and completion status. The model never sees feedback.

**Verified.** On 26 December 2026 all 562 offline tests passed. Simulated HTTP replies exercised the OpenAI and OpenRouter adapters, including rejected citations and invalid ratings. Streamlit tests checked separate sessions, edits, explicit requests, saved results, local write failures and unchanged report exports. All six archived or synthetic benchmark runs matched their saved results. Lint, formatting, type checks and offline lockfile validation passed. No live provider request or real user feedback was used to verify this release.

**Still open.** Compare model ratings with independent reviewers on unseen evidence before using thresholds for release decisions. Check whether low usefulness and recurring issue tags predict buyer problems on real briefings. A valid citation ID alone cannot establish that the passage supports the claim.

**Evidence** · [Guide](../briefing-evaluations.md) · [Human rubric](../../reports/human-evaluation.md#scoring-guide) · [Judge](../../marketlens/judge.py) · [Judge tests](../../tests/test_judge.py) · [Workspace checks](../../tests/test_eval_panel.py) · [Local storage](../../marketlens/eval_store.py) · [Storage checks](../../tests/test_eval_store.py) · [Summary tests](../../tests/test_feedback_summary.py)

---

## Release 1.12.0

### Did the agents take appropriate steps to reach the result?

**D48. Observe the path from input through comparison.** D46 and D47 evaluate a completed briefing. The new recorder checks each research run as well. The actual graph, model calls, scoped tool dispatches and retrieval workers emit local events. The recorder pairs a dispatch with the assigned specialist and model turn. It checks worker coverage, screening handoffs, citation ownership and request limits. Timeouts freeze unfinished work. An optional private archive stores traces separately from the report. This preserves the briefing fingerprint and avoids sending query history to a tracing provider.

**D49. Score retrieval against known evidence where labels exist.** Live search has no list of every relevant result. The reader shows subject mentions and exact passage retention by query, subject and agent. The offline benchmark uses labeled source IDs for precision and recall. Requiring both disputed offers rewards finding the conflict even though the final price should be withheld. A separate performance benchmark now tests the eight-search Quick Scan budget against the expected four feature fields, four positioning fields and two prices. Its old requirement for every price exceeded the intended scope.

**Verified.** On 26 December 2026 all 588 offline tests, six existing golden runs, six trajectory runs and six simulated performance scenarios passed. Each trajectory route retrieved 39 relevant sources among 43 judged results and all 39 labeled positives. The injected ClickUp search for “office furniture” triggered a runtime warning and a query mismatch while the briefing checks still passed. Streamlit tests exercised replay, a mocked Exa run, local archiving, reuse, failed input and restoration. Tests also exercised simulated Tavily and Context.dev retrieval, including page reads. Formatting, lint, type and offline lock checks passed. No paid or live provider request was used to validate this release.

**Follow-up measurement on 26 December 2026.** After release verification, one live Asana Deep Research request used Exa and OpenRouter. All 11 Exa requests succeeded. The [run report](../../reports/asana-exa-deep-2026-12-26.md) and [event record](../../reports/asana-exa-deep-2026-12-26.json) show 64/65 subject matches and 23/65 retained passages. Nine trajectory checks passed and three warned. Rejected tool inputs left monday.com without product research. The tool budget ended the comparison and local rules produced a partial briefing. Inspecting the saved evidence revealed a ClickUp automation value labeled as pricing and overlooked Gantt support on Wrike Team. These findings illustrate why passing citation ownership and handoff checks still requires claim review.

**Still open.** Collect independent relevance labels on new markets before comparing live providers. A company mention cannot establish buying relevance, and a correctly discarded passage can reduce retention. The topic vocabulary can miss paraphrases. Review these signals against human findings before making them acceptance thresholds.

**Evidence** · [Trajectory guide](../trajectory-evaluations.md) · [Recorded offline scores](../../reports/trajectory-1.12.0.json) · [Workflow checks](../../marketlens/trajectory_checks.py) · [Tool checks](../../tests/test_trajectory_tools.py) · [Retrieval checks](../../tests/test_trajectory_retrieval.py) · [Trace and workspace tests](../../tests/test_trajectory.py) · [Negative control](../../tests/test_trajectory_benchmark.py) · [Quick Scan benchmark](../../tests/test_quick_benchmark.py) · [Archive tests](../../tests/test_trace_store.py)

---

## Release 1.12.1

### How can every worker contribute without exhausting the comparison budget?

**D50. Protect one assignment per subject.** Give each company worker a single subject and a seven-tool allowance within the existing 48-tool limit. Strip exact repeats of the assigned dotted brand and news window before validating topic words. Check the entire proposed batch before combining redundant same-role delegations or searches for the same company topic. Preserve the two discovery angles. The comparison specialist chooses from eligible product references and the host validates its choice. This reduces redundant work while retaining rejected calls in the trace.

**D51. Review the meaning of a quoted price or capability.** Exclude quota values from prices. Preserve tier headings, stated regular rates and supported seat bands. Keep capability sentences through 300 characters and recognize product-owned plan lists and usage instructions. Continue withholding uncertain, conflicting or misattributed evidence. A product feature does not establish the terms of a specific price.

**D52. Measure empty handoffs and accepted comparisons separately.** Preserve worker counts and source ownership checks. Add separate checks for empty screened packets and delegated comparison evidence. Display workers without retrieval denominators and group direct graph searches separately. Reapply the checks to saved runs without changing their original scores.

**Verified.** On 26 December 2026 the same incident tests improved from 8/30 against V1.12.0 to 30/30. All 618 tests, six golden runs, six trajectory replays, the off-topic control, six simulated scenarios, lint, formatting, type and offline lock checks passed. With identical settings two intermediate live briefings were partial, and one additional model start failed before reaching Exa. The final live run passed 13 applicable checks, used 16 Exa requests, 17 model calls and 22 tools, and retained 25/90 passages. All four companies had Gantt evidence. The original run retained 23/65. Rechecking the original saved excerpts independently of live search recovered the ClickUp Core offer and Wrike Team capability.

**Still open.** Discovery changed the shortlist. The final run kept no passages from its second discovery query or its two gap searches. Use independently labeled cases before changing those budgets. Smartsheet’s rate, monday.com positioning and plan-specific comparability remain open.

**Evidence** · [Run comparison](../../reports/asana-exa-rerun-2026-12-26.md) · [Event and score record](../../reports/asana-exa-rerun-2026-12-26.json) · [Evaluation pipeline](../evaluation-pipeline.md#asana-regressions) · [Search controls](../../tests/test_search_phrase_regressions.py) · [Delegation controls](../../tests/test_deep_regressions.py) · [Pricing controls](../../tests/test_price_regressions.py) · [Capability controls](../../tests/test_capability_regressions.py)

---

## Release 1.13.0

### Which searches actually add useful evidence?

**D53. Give each paid query a distinct purpose.** Keep D50’s assignment and validation boundaries. Separate substitutes from trade-offs during delegated discovery. Select follow-ups from structured evidence gaps, including positioning and capability within product features. Check the proposed angle against prior queries before dispatch. A small synonym vocabulary keeps the decision inspectable but can miss paraphrases.

**D54. Share passage identity while preserving assignment ownership.** The graph indexes canonical URLs, excerpt fingerprints and dates in stable subject order. Each worker must independently qualify for the evidence. Rank eligible passages by subject, topic, direct support, authority, buyer scope, freshness and novelty. Keep all distinct evidence for verification, including conflicting prices. This leaves room for gaps when a high-ranked passage fails a claim check.

**D55. Report retention, field coverage and labeled ranking separately.** Keep D52’s worker denominators and direct graph follow-ups. Report checks on synthetic pairs separately from live observations. Fewer unique citations can coexist with more complete coverage. Neither outcome proves relevance without independent labels.

**Verified.** On 26 December 2026 all 629 tests passed, including 41 incident regressions. Six golden runs, six trajectory replays, the negative control, six simulated scenarios, lint, formatting, typing and the offline lock check passed. The synthetic ranking fixture chose the labeled passage in both orders for eight pairs. The requested live Exa run and the prior completed run each passed 13 checks with 16 searches, 17 model calls and 22 tools. Discovery URL overlap fell from six to one. Retention fell from 25/90 to 23/90. Field coverage rose from 18/20 to 19/20.

**Still open.** One live pair cannot separate query effects from provider variation. The second discovery query contributed no retained passages, and the Smartsheet pricing gap remained unresolved. Test independently labeled excerpts across markets before changing request budgets or ranking weights.

**Evidence** · [Live study](../../reports/asana-exa-retrieval-2026-12-26.md) · [Run scores](../../reports/asana-exa-retrieval-2026-12-26.json) · [Retrieval checks](../evaluation-pipeline.md#retrieval-regressions) · [Regression suite](../../tests/test_retrieval_regressions.py) · [Offline ranking results](../../reports/retrieval-1.13.0.json) · [Planning](../../marketlens/retrieval_plan.py) · [Evidence ranking](../../marketlens/evidence.py)

---

## Release 1.13.1

### When does one more search add evidence?

**D56. Check independent support before spending the second discovery lookup.** Preserve D53’s two proposed angles. Serialize only delegated Exa discovery. Require three ranked, identifiable direct rivals with explicit comparisons and two independent publishers each before skipping a lookup on an ordinary landscape request. Preserve both tools in the trace and validate both inputs. Serial execution can add latency when both requests are needed.

**D57. Verify buyer statements and split price cards before retrying.** The intermediate run found two explicit buyer statements that the verifier missed. Check the complete excerpt before routing. Narrow positioning retries when three official feature pages are already available. Try a contiguous Exa excerpt after a missing amount on a primary offer page. Continue to withhold incomplete and conflicting claims.

**D58. Compare new evidence per attempt alongside the shortlist.** Extend D55 with first observation of a retained passage per subject and topic, including across agent and graph lookups. Report all live attempts and a separate controlled synthetic comparison. This avoids counting a repeated excerpt as a second contribution.

**Verified.** On 26 December 2026 all 653 tests passed, including 24 new checks that scored 7/24 on V1.13.0. Six golden runs, six trajectory replays, the off-topic control, 16 ranking orders, six simulated scenarios, lint, formatting, typing and the offline lock check passed. The fixed synthetic case moved from 18 to 14 requests and from 16 to 20 fields. Both new live runs passed 13 trajectory checks. The interim run covered 17/20 fields in 17 searches. The final run covered 20/20 in 15, compared with 19/20 in 16 before this release. Reported final cost fell 6.2% while elapsed time increased by 2.86 seconds.

**Still open.** ClickUp replaced Smartsheet on the final shortlist. Smartsheet’s price remains unresolved. Both discovery searches contributed in the two new live runs, so the measured discovery skip is synthetic. Wrike still needed a follow-up. Compare more markets with independent passage labels before inferring general improvements in relevance.

**Evidence** · [Live comparison](../../reports/asana-exa-efficiency-2026-12-26.md) · [Live scores](../../reports/asana-exa-efficiency-2026-12-26.json) · [Controlled benchmark](../../benchmarks/efficiency.py) · [Offline results](../../reports/efficiency-1.13.1.json) · [Evaluation pipeline](../evaluation-pipeline.md#search-efficiency) · [Trace metrics](../trajectory-evaluations.md#inspect-a-repeated-lookup) · [Discovery](../../marketlens/search.py) · [Verification](../../marketlens/analysis.py) · [Contribution scoring](../../marketlens/retrieval.py)

---

## Release 1.14.0

### How can the app research a company outside its familiar markets?

**D59. Use product evidence before choosing rivals.** Extend D27, D33 and D37. A company’s product page could arrive after the graph had already assigned every rival. When the offering is unclear or a broad description has no matching comparison, move the scheduled product lookup into discovery. Keep its evidence with the target worker, recheck ownership after the website is resolved and credit the originating query. This can add time before parallel work starts. It preserves the request ceilings and avoids repeating that lookup.

**D60. Check the seller’s own activity across markets.** Extend D28, D29, D40 and D42. Use public descriptions, business lines, buyer context and attributed comparisons instead of adding a company-specific rule. A lone publisher can supply a search hint. A branded overview or independent corroboration can support a category. Keep website approval separate. Check headings and abbreviations against their sources, prefer an explicit offering over a longer slogan from the same page and label category suppliers as potential rivals. Ambiguous identities and weak evidence can still leave a gap.

**D61. Make cross-company scope reuse explicit.** Preserve D27’s separation of submitted and inferred scope. Clear unchanged copied filters when the company changes, including hidden comparison criteria. Keep manual edits and run limits. Provide an option to retain the copied criteria. A second submission during a running job keeps its draft and displays a warning. Retrying takes an explicit submission to avoid starting another billable job automatically.

**Verified.** On 27 December 2026, all 692 offline tests passed. The synthetic comparison went from 0/12 to 12/12 in six markets where only the product lookup identified the offering. Both archived evaluation paths matched their recorded results. Separate Streamlit replays retained cited shortlists for Baker Hughes, CrowdStrike and Zscaler. A credentials-disabled Streamlit check confirmed the copied-scope change. The earlier authorized live Baker Hughes observation predates this work. The 1.14.0 verification used no additional paid calls.

**Still open.** The fixtures exercise known failure modes. Sparse public evidence, unfamiliar wording, multiple businesses with the same name and divergent product lines can still require clarification. Review independently labelled, varied live cases before drawing conclusions about general coverage, latency or cost.

**Evidence** · [Cross-industry evaluation](../../reports/cross-industry-1.14.0.md) · [Earlier diagnosis](../../reports/baker-hughes-discovery-2026-12-27.md) · [Graph tests](../../tests/test_cross_industry_workflow.py) · [Offering tests](../../tests/test_unfamiliar_offerings.py) · [Evidence checks](../../tests/test_unfamiliar_evidence.py) · [Draft and concurrency tests](../../tests/test_research_drafts.py) · [Discovery sequence](../../marketlens/intelligence.py) · [Worker handoff](../../marketlens/workflow.py)

---

## Release 1.14.1

### What happens when Auto finds no competitors?

**D62. Give an empty shortlist one bounded discovery retry.** Auto can delegate two searches before product research when the user permits Deep Research. Keep the existing product reservations and count the initial planner on the same model budget. Recheck the combined sources before naming any rival. Later product follow-ups still require separate permission. The form labels the ceiling “Maximum allowed depth” and the progress window explains the choice and any fallback.

**Verified.** On 27 December 2026 the offline Gen Academy comparison moved from Quick Scan to one Deep Research assignment. The request counts changed from eight searches and one model call to ten searches and four model calls. Five remaining search slots allowed delegation after the target product lookup. Four did not. The Streamlit test used simulated Tavily and OpenRouter responses.

**Live verification.** On 27 December 2026 an authorized run with Tavily and OpenRouter verified zero initial rivals, one discovery assignment and two successful specialist searches. The final mode was Deep Research. Usage was ten Tavily credits and USD 0.0041784 for four GPT-4.1 Mini requests.

**Still open.** No competitor met the evidence threshold in this run. One live case confirms routing behavior but cannot measure the wider effect on shortlist quality. The Tavily dollar cost was unavailable.

**Evidence** · [Live and offline comparison](../../reports/auto-discovery-1.14.1.md) · [Live trace extract](../../reports/auto-discovery-live-1.14.1.json) · [Discovery tests](../../tests/test_auto_discovery.py) · [Form and transport tests](../../tests/test_openrouter.py) · [Workflow](../../marketlens/workflow.py) · [Controls](../../marketlens/controls.py)

---

## Release 1.15.0

### Can Standard Research recover a briefing without a direct comparison?

**D63. Check a scoped offering before repeating a competitor query.** Extend D60 and D62. When a publisher describes the requested offering but the website and comparisons remain unconfirmed, use one available search to seek a second account. Preserve the final competitor search. A single outside description can guide this lookup. It cannot establish the market by itself or authorize a price. Auto still respects the selected depth.

**Verified.** On 27 December 2026 a synthetic Exa run for The Gen Academy reproduced the reported error at Standard Research. The revised run used the same seven searches and one model call. Independent support produced a partial briefing with two citations. Missing, copied or unrelated descriptions still produced no briefing. A Streamlit form test used simulated provider responses. All 713 offline tests passed.

**Still open.** The original Exa excerpts were unavailable. A live result with these settings remains unverified. The earlier Tavily run used a different category and allowed Deep Research.

**Evidence** · [Exa reproduction](../../reports/gen-academy-exa-standard-2026-12-27.md) · [Discovery tests](../../tests/test_auto_discovery.py) · [Verification tests](../../tests/test_scoped_offering.py) · [Discovery logic](../../marketlens/intelligence.py) · [Depth limits](../../marketlens/workflow.py)

### What should a reader decide, and what should a developer inspect?

**D64. Put the recommendation and next step beside each other.** The owner chose the one-page design, Option A, on 27 December 2026. The former headings gave readers little guidance about the decision. Open with the question and scope, explain the recommendation and show the proposed action and what would change it. Keep the interactive comparison and its original plan terms together. Group the ranking, news for the requested period, methods and source register under Supporting evidence. Preserve D07 and the original Markdown and JSON downloads.

**D65. Separate the reader from the developer workspace.** The Examples menu offered four versions of the same Asana research. Keep the offline sample as the starting point. Put the archived run, replays, research decisions, activity, discovery notes, trajectory and D46 model review in an opt-in local workspace. Switching views keeps the same briefing in that session. Keep D47 reader feedback at the end of the page and make the usefulness rating optional. The developer setting applies to the entire server, so the launcher uses a separate local port.

**Verified.** On 27 December 2026 all 715 offline tests passed. Tests compared both downloads in both views for the curated Asana sample, the saved Tavily run and two offline replays, including filenames and contents. Local Streamlit sessions ran the Auto and Deep Agents simulations and returned to the reader with four supporting sections and no run diagnostics. The simulations used saved evidence and made no provider requests.

**Still open.** The Streamlit checks covered the rendered content and interactions. Browser access was unavailable for visual review. Check narrow screens and observe whether readers can identify the proposed action and find its evidence before changing the layout again.

**Evidence** · [Briefing and diagnostics](../../app.py) · [Decision and comparison](../../marketlens/workspace.py) · [Plan terms](../../marketlens/plan_details.py) · [Local launch](../../README.md#developer-workspace) · [Reader and export tests](../../tests/test_app.py) · [View controls](../../tests/test_controls.py) · [Feedback checks](../../tests/test_eval_panel.py)

---

## Release 1.15.1

### How can the owner inspect a run already open in the reader?

**D66. Put Developer workspace beside New research.** On 27 December 2026 the owner asked to keep both views in the current app. This supersedes the separate launcher and server setting in D65. A second server opened a new session without the current report. The regular app now starts in the reader and offers a header button to inspect the run. Back to briefing returns to the reader. The view choice stays within the session. Opening either view leaves the research and original exports unchanged.

**Verified.** On 27 December 2026 all 715 offline tests passed. Tests checked header order, independent sessions, preserved research settings and the two downloads across four saved examples. A local Streamlit session returned identical reader content after opening and closing the developer view. Desktop Chrome showed the button between Export and New research. No live searches or model reviews ran during these checks.

**Still open.** Anyone using the app can inspect their session and access the developer tools. Revisit access controls before sharing the app with people who should only read briefings. Narrow screens still need a visual check.

**Evidence** · [Header and view selection](../../app.py) · [Responsive layout](../../marketlens/workspace.css) · [Session tests](../../tests/test_controls.py) · [Export tests](../../tests/test_app.py) · [Launch instructions](../../README.md#developer-workspace)

---

## Release 1.15.2

### Where can a developer check the research process and the finished briefing?

**D67. Group both reviews under Evaluations.** The owner found that “Agent trajectory” hid the scope of the panel. Extend D46, D48, D49 and D66 by placing two full-width panels above Run details. Agent evals names Trajectory checks, Retrieval quality and Event timeline before opening. The longer label keeps the event count and any flagged checks visible. A briefing without a trace points to an offline replay. LLM as judge reviews the original briefing against saved sources. Opening it is free. Only Run LLM judge can start a paid request. A stopped run with a trace offers only Agent evals.

**Verified.** On 27 December 2026 all 716 offline tests passed. A local Streamlit check used an 85-event Deep Agents replay with archived evidence and scripted responses. It opened the trace, filtered tool events, opened the judge controls and returned to the reader. Desktop Chrome showed both panels above Run details on the sample and preserved the open 32-event Auto replay after a rerun. Tests covered a failed run and used simulated provider responses for judging. No live search or paid review ran.

**Still open.** The longer labels were checked visually on desktop. Check their wrapping on narrow screens and revisit the wording if users have trouble distinguishing run checks from a paid briefing review.

**Evidence** · [Workspace order](../../app.py) · [Evaluation group and judge](../../marketlens/eval_panel.py) · [Trace labels and tabs](../../marketlens/trace_panel.py) · [Replay and failure tests](../../tests/test_trajectory.py) · [Judge tests](../../tests/test_eval_panel.py) · [Session tests](../../tests/test_controls.py) · [Developer guide](../../README.md#developer-workspace)

### What can Standard Research keep when a product search misses the company description?

**D68. Recheck the company’s own description before stopping.** Extend D63. When there are no rivals, verified site or usable product claims, a matching LinkedIn organization page from discovery may supply one complete sentence about the named seller and requested offering. Run the normal evidence checks and credit the original query. Label the statement as self-reported. Keep pricing, identity and competitor thresholds unchanged.

**Verified.** On 27 December 2026 the authorized live Exa and OpenRouter test returned no briefing before the correction and a partial one afterward. Combined usage was 14 searches and two GPT-4.1 Mini calls at an estimated $0.1032336. Replaying either set of responses offline reproduced the change. All 731 offline tests passed.

**Still open.** One company description is insufficient for a comparison. No competitor or official price was verified. Other profiles and companies need separate evidence.

**Evidence** · [Live verification](../../reports/gen-academy-exa-standard-2026-12-27.md) · [Briefing](../../reports/gen-academy-exa-briefing-2026-12-27.md) · [Company statements](../../marketlens/target.py) · [Evidence screening](../../marketlens/workflow.py) · [Retrieval credit](../../marketlens/retrieval.py) · [Tests](../../tests/test_auto_discovery.py)

---

## Release 1.16.0

### Which settings help a reader start research and keep track of spending?

**D69. Ask the question before configuring the search.** On 27 December 2026 the owner approved the redesign of New research. Extend D05 and D64 by explaining the five existing objectives in buyer language. Each question puts the relevant criteria first and keeps the other options under Advanced settings. Blank team size retains the existing unspecified value in the research request. Auto still starts with a Standard ceiling. The developer workspace and the reader share the same draft under D66. The original briefing formats stay unchanged.

**D70. Separate run limits from account rates.** Group the deadline, search count, optional gap searches and estimated spending cap above the run actions. Keep provider and model choices under Advanced research settings. Put provider rates and model reservation details in Developer workspace. Positive caps require the applicable rates before submission. A zero cap permits cached results only. Show the remaining time budget, requests and estimated cost during research and a compact summary under the completed briefing. Mark unknown estimates, reservations, replays and reused reports explicitly.

**Verified.** On 27 December 2026 all 735 offline tests passed. A local Streamlit session switched between the five questions, retained a team size and news window, tested a zero cap and blocked all three run actions when a positive cap lacked a rate. Saving a synthetic Exa rate restored the actions without starting research. Desktop Chrome showed the uncapped warning and request limits above the run buttons. The usage tests covered simulated progress, concurrent requests, unavailable costs and replay labels.

**Notebook verification.** On 27 December 2026 the final offline suite passed all 736 tests. The notebook ran in Jupyter with the 1.16.0 code. It checked both Asana price scenarios and the original export, tested a synthetic spending cap and assessed all five objectives against the same archived profiles. Market entry flagged ten gaps and monitoring flagged two. The notebook read the saved Exa and Tavily results for The Gen Academy from disk. These checks made no live provider requests.

The expanded walkthrough ran all 37 code cells in Jupyter. The archived Deep replay produced six supervised assignments. Trace checks showed that screening waited for all four research jobs and verification waited for all four drafts. Limiting the outer graph to one worker preserved the recommendation and its citation IDs. The timelines measure local scheduling with scripted replies. In a separate synthetic Auto run, one targeted search supplied the missing price and reconciliation closed the gap.

**Still open.** Account rates last for the current Streamlit session. Estimates depend on the entered rates and provider receipts. The visual check covered desktop Chrome. Narrow screens and the clarity of the limits for first-time users still need review.

**Evidence** · [Question and scope](../../marketlens/research_scope.py) · [Limits and actions](../../marketlens/controls.py) · [Billing](../../marketlens/billing.py) · [Run counters](../../marketlens/runtime.py) · [Usage summary](../../marketlens/usage_display.py) · [Form tests](../../tests/test_research_form.py) · [Billing tests](../../tests/test_billing.py) · [Usage tests](../../tests/test_usage_display.py) · [Reader and export tests](../../tests/test_app.py) · [Offline graph checks](../../tests/test_runtime.py) · [Setup](../setup.md) · [Executed notebook](../../notebooks/marketlens.ipynb) · [Assessment rules](../../marketlens/routing.py) · [Worker timelines](../../notebooks/agent_timeline.py) · [Assignment setup](../../marketlens/autonomous.py) · [Synthetic follow-up](../../benchmarks/offline.py)

### Why did the saved Tavily run appear to do nothing?

**D71. Open saved reports directly in the reader.** The archive loaded, but Developer workspace kept showing diagnostics until the reader selected Back to briefing. Extend D66 so View saved Tavily run and View offline sample switch to the selected briefing in the same tab. Opening Developer workspace again shows its diagnostics. Auto and Deep Agents replays stay in Developer workspace so the steps are available immediately.

**Verified.** On 27 December 2026 the one-click checks reproduced the missing comparison before the fix. All 737 offline tests passed afterward. Desktop Chrome showed the archived Asana comparison and its 28-source register after one click. A separate Streamlit session retained the draft company when opening both saved reports. No live research ran.

**Still open.** The browser check covered desktop Chrome. Verify that both actions remain easy to find on narrow screens if the offline controls change.

**Evidence** · [Offline buttons](../../marketlens/controls.py) · [Reader and diagnostics](../../app.py) · [Archived Tavily briefing](../../samples/asana-tavily.md) · [Reader tests](../../tests/test_app.py) · [Draft and navigation tests](../../tests/test_controls.py) · [Feedback tests](../../tests/test_eval_panel.py)

### Why did the same build score 30/30 and 8/30?

**D72. Keep changes to the reference answers separate from changes to the product.** The original checks could pass a briefing even when a requested finding disappeared. A reviewer kept four answers and corrected 26. Preserve both datasets and run both builds against the same requests, fixtures and limits. Use the reviewed criteria for the product comparison and identify the code by revision because several builds share version 1.16.0.

**Verified.** On 28 December 2026 three offline replays reproduced the saved verdicts. For `75ae658` and `fc66274`, the original criteria gave 18 and 30 passes. The reviewed criteria gave four and eight. The published product comparison from `fc66274` to `fe89af9` recovered 21 cases with no regressions. A separate replay of `8428b6a` matched the 29/30 result, 173/173 scored citation pairs and 30/30 escalation decisions, including three required retries. Each side used 252 simulated searches and 16 scripted model calls. The later product fingerprint differs from the published one.

**Still open.** These are 30 development cases. Human review covered reference answers. The scorer checks outputs programmatically and cannot establish the meaning of every sentence. Independent assessment on unseen requests, live cost and live latency require separate evidence.

**Evidence** · [Original study](../../reports/week4/README.md) · [Reviewed baseline](../../reports/week4/v1.1.0/README.md) · [Published product comparison](../../reports/week4/working-tree/README.md) · [Reviewed checks](../../benchmarks/week4/review_checks.py) · [Dataset checks](../../tests/test_week4_reviewed.py) · [Reproduction steps](../../reports/week4/working-tree/README.md#reproduction) · [Local replay method](../../benchmarks/week4/working_tree.py)

### What can the buyer conclude from incomplete evidence?

**D73. Show the limits of a comparison and respect the search permission.** Extend D51 and D70. Cite the difference between general Gantt support and proof that the requested plan includes Gantt charts. Distinguish a supplier from an installer. Keep unverified leads out of the ranking and switching recommendation. When the buyer permits product follow-ups, give conflicts over a required capability priority over routine gaps.

**Verified.** On 28 December 2026 the archived Asana case W4-01 preserved the qualification about Gantt charts. Synthetic W4-03 still failed. Booking.com had conflicting cancellation-filter evidence and the request disabled follow-ups, so the run used 14 of 15 searches. A separate test enabled the option and assigned the last search to that conflict. The original scored request stayed unchanged.

**Still open.** Revisit W4-03 when the reviewer clarifies whether the reference should require a documented conflict or a request that permits another search. An extra lookup can still leave a claim unresolved.

**Evidence** · [Qualification rules](../../marketlens/qualification.py) · [Gap priorities](../../marketlens/routing.py) · [Qualification and permission tests](../../tests/test_qualification.py) · [W4-01](../../reports/week4/working-tree/traces/W4-01-improved.json) · [W4-03](../../reports/week4/working-tree/traces/W4-03-improved.json) · [Briefing template](../briefing-template.md)

### When does a repeated name warrant a search?

**D74. Use independent mentions to choose a comparison query.** Extend D59, D60 and D63. When a company name matches several businesses, offer a category the buyer can edit before submitting again. When one company has several offerings, a Quick Scan with a blank category and an empty shortlist can spend one available search on a promising pair. Count independent comparisons once and require a clear lead when topics compete. Recheck the returned evidence for a shared task. Exclude the target’s own ticker and comparison attributes from the ranking.

**Verified.** On 28 December 2026 a synthetic Northgate replay gave endpoint security two independent mentions and cloud security one. The comparison qualified Aster within eight searches and zero model calls. With the pair evidence removed, the search still ran and no rival qualified. A syndicated copy left a tie and prevented that search. In a separate synthetic feature matrix, Core Systems survived while Core and Rollout Window did not qualify as vendors.

**Still open.** Sparse evidence can leave a category or company unresolved. Check the recorded decisions on additional business lines before relaxing the independence or attribution rules.

**Evidence** · [Identity and market](../../marketlens/intelligence.py) · [Ranking](../../marketlens/search.py) · [Company choices](../../tests/test_company_search.py) · [Comparison headings](../../tests/test_company_discovery_regressions.py) · [Synthetic pair checks](../../tests/test_week4_live.py) · [Main walkthrough](../../notebooks/marketlens.ipynb)

### How can someone audit a rejected candidate?

**D75. Record discovery decisions and keep source excerpts private.** Extend D54 and D67. Record selected and rejected names, reasons and source IDs when available. Flag pages blocked for embedded instructions with opaque identifiers. Ordinary traces omit raw passages. The separate live evaluation command requires explicit case IDs and live authorization. It stores screened passages in a private file so a reviewer can follow retrieval IDs to the supporting text, including when a run yields no briefing.

**Verified.** On 28 December 2026 all 774 offline tests passed. Tests with simulated providers covered failed attempts, ordinary trace exclusions and explicit case selection. The expanded local notebooks ran all 60 code cells in Jupyter. The local Week 4 notebook checked 180 saved traces across three comparisons. At `8428b6a`, the published notebooks contained 45 code cells in total. The main walkthrough exercised the graph with archived or synthetic inputs. These checks made no live research or judge requests.

**Still open.** Traces can include a buyer’s inputs and queries. Private evidence also contains URLs and excerpts. Review retention and access before sharing any material from a live evaluation. A delivered briefing alone gives no verdict on accuracy.

**Evidence** · [Trace collection](../../marketlens/trajectory.py) · [Event timeline](../../marketlens/trace_panel.py) · [Live evaluator](../../benchmarks/week4/live.py) · [Offline runner tests](../../tests/test_week4_live.py) · [Storage guidance](../../README.md#week-4-evaluation) · [Week 4 notebook](../../notebooks/week4.ipynb)
