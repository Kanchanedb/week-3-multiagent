# MarketLens decision history

**25 December 2026 · Foundation through V1.4.1**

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

### Where we stand

**V1.4.1 passed offline verification.** The release includes a captioned demo, a tested ZIP, a four-role architecture diagram and a workbook for independent review. The human evaluation is still pending.

**Public web scans are complete.** The [second pass](../../reports/public-web.md) filled seven of nine rival slots across three markets. The separately funded Asana pilot remains on hold. Its proposed $0.42 cap is an estimate only.

> **How to use this record.** Each decision has an ID from D01 to D16. The two architecture records, dated 24 December 2026, describe the original plans. Where the shipped behavior differs, this history follows the implementation. Test counts come from separate reviews.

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
