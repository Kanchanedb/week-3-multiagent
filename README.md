# MarketLens V1.8.0

[Read the decision history](docs/history/MarketLens-decisions.md) · [Record a new release](docs/history/README.md)

MarketLens compares one target with up to three competitors. The Competitive Workspace in Streamlit and its original Markdown and JSON briefings answer three questions.

1. **Who are we really competing against?** A ranked shortlist explains the shared use case, audience fit, geography and evidence gaps. The target stays outside the ranking.
2. **Why would customers choose them over us?** Compare the target and rivals on product capabilities, pricing terms and positioning. Each competitor has a potential advantage and a limitation to test.
3. **What is changing, and what should we do about it?** Read dated developments, a counterargument, a specific action and the evidence that would change that decision.

## V1.8.0 · Search with Exa

Add `EXA_API_KEY` to the local `.env` file. Open **New research → Search provider** and select **Exa**. With no explicit `SEARCH_PROVIDER`, MarketLens selects Exa when its key is present and Tavily otherwise. Set `SEARCH_PROVIDER=exa` to require Exa even if its key is missing. A run uses one search account throughout, including delegated searches and follow-ups. Your model account stays independent.

Use `.venv/bin/python check_connections.py config` for an offline configuration check. The optional `.venv/bin/python check_connections.py exa` makes one potentially billable search. See [Exa setup and spending controls](docs/setup.md#exa-search) and [verification results](reports/exa-search-1.8.0.md).

## V1.7.4 · Compare companies with several business lines

Enter the company name in **New research**. MarketLens checks the offerings in company descriptions, operating segments and direct comparisons. Where sources describe several businesses, it can use a cited rival to check which offering they share. You can still enter a category to focus on a particular division.

The [live Baker Hughes briefing](reports/baker-hughes-2026-12-25.md) found SLB and Halliburton for oilfield services and excluded BKR as the target's own ticker. The briefing records a single run. New searches use their own evidence.

## V1.7.3 · Recover a market from comparison headings

Company-only searches can use a shared task described by two independent sources, including comparison headings. A task mentioned for a rival can guide a follow-up search. It still needs evidence linking it to the target before ranking. When every cited mention of a brand refers to the same longer product name, the pair takes one slot.

If MarketLens finds only the target, the briefing shows **Partial results**. You can retry in **New research** without reusing the empty shortlist. See the [CrowdStrike check](reports/crowdstrike-2026-12-25.md) for the live failure and the two rivals recovered from saved responses.

## V1.7.2 · Give the model a chance to identify the market

For a company-only search, choose **Auto** with **Standard Research** as the maximum depth to allow model-assisted discovery. The selected search provider retrieves pages. The configured model can suggest search phrases and rivals from the excerpts. **Quick Scan** uses local checks only. See **Discovery notes** for the category evidence and **Research details** for call counts.

MarketLens now checks multiple descriptions of the company against available comparisons. A category you supply always takes priority. Read the [company discovery checks](reports/company-discovery-1.7.2.md) for the CrowdStrike, Baker Hughes and Genesys examples and their limitations.

## V1.7.1 · Keep a company’s own stock symbol out of the shortlist

When a source identifies a company’s ticker, MarketLens excludes that symbol from the rival list and links the evidence under **Discovery notes**. An unfamiliar uppercase name can still qualify as a company. If an earlier briefing contains a mistaken match, choose **New research**, confirm the intended scope and select **Refresh**. Fresh provider calls may use credits.

Search categories now follow the supplied scope or the company’s cited description. MarketLens removed company-specific category shortcuts and lists of brands to exclude by industry. It still uses product spelling and website hints, category vocabulary, evidence checks and search limits. The [adaptive search audit](reports/adaptive-search-1.7.1.md) explains the remaining rules and the limits of the offline tests.

## V1.7.0 · Start with any company name

Open **New research**, type a company name and select **Run live research**. Product category, target customers and market are optional. If several businesses share a name, add a product or service, a country or a region. The opening Asana example stays separate from a new search. **Use this scope** intentionally copies a displayed request.

MarketLens looks for a company overview and comparisons. When the category is blank, it can extract a product or service from a branded page or two independent descriptions. **Discovery notes** links the evidence for the inferred category. A single page can suggest a search direction while the website remains unconfirmed for pricing. An explicit category takes precedence.

When direct comparisons are scarce, MarketLens can search the category without the target’s name. **Potential competitors** are suppliers whose offerings appear in at least two independent sources. They need further verification and cannot lead a switching recommendation. Companies with little public coverage may have an incomplete profile or no usable results. See the [company search checks](reports/company-search-1.7.0.md) for examples and limits.

## V1.6.0 · Find competitors beyond the first results

In **New research**, start with **Auto** and a **Standard Research** ceiling. Try **Blitzy**, **AI SDLC**, **enterprise customers** and **United States**. The search limit slider controls the entire run. Lower it for a smaller search budget. A fresh search can use credits. Open **Examples** for offline runs.

When the first searches leave gaps, MarketLens can try different language for the buying task, check an unfamiliar company’s website and look for a second comparison. Standard and Deep can ask the selected model to suggest search terms and find product names in the initial excerpts. Quick Scan does this work locally. Direct competition requires a shared task and either an explicit comparison or two independent comparison publishers. Discovery notes explain additional searches and gaps.

Read **Relationship** alongside confidence. A direct rival addresses the same buyer task. An indirect rival covers part of the work or takes a different approach. An emerging rival has evidence of being a new entrant. Only direct rivals with sufficient product evidence can lead a new switching recommendation. Inspect the [offline trials and limitations](reports/discovery-1.6.0.md) before relying on the shortlist.

## V1.5.3 · Research AI software development

Use **blitzy** as the company, **AI SDLC** as the product category and **enterprise customers** as the audience. Discovery also checks software engineering, coding agents and code modernization. A match on one activity can identify a candidate. Confirm that the product covers the other stages your team needs before treating it as a replacement.

MarketLens now checks Blitzy’s official site for pricing. A missing public rate stays unverified. If a run stops, the usage summary separates Tavily credits from model requests. The [Blitzy briefing and replay notes](reports/blitzy-2026-12-25.md) explain how the public search results varied.

## V1.5.2 · Find PostgreSQL and data platform competitors

In **New research**, use **EDB** or **EnterpriseDB** with **enterprise PostgreSQL database**, or **Databricks** with **data and AI platform**. Choose the category that fits your buying decision. A previously saved briefing keeps its original shortlist. **Refresh** reruns the search and may use paid credits.

Discovery now recognizes product aliases and related terms such as Postgres, lakehouse and cloud data warehouse. V1.6.0 can expand on these first two searches. If the shortlist is empty, open **research notes** to see whether the search found usable results and comparisons. See the [public excerpt replay and its limits](reports/data-discovery-2026-12-25.md).

## V1.5.1 · Keep the requested company in view

Starting research hides the previous briefing and its downloads. If research stops without a result, the workspace shows the requested company, the reason and any request counts. Open **New research** to edit the draft or retry. **Show previous briefing** restores the earlier report without spending credits.

For categories such as “Process intelligence tool”, discovery also checks for process mining. The search directory includes Celonis, SAP Signavio, UiPath and ARIS. Every rival still needs comparison evidence, and prices require a supporting vendor source.

The [Celonis briefing from 25 December 2026](reports/celonis-2026-12-25.md) records a live Auto run that used 13 Tavily credits and no model calls. The three rivals had moderate evidence. No comparable prices were verified.

## V1.5.0 · Choose the model provider

Open **New research** to choose OpenRouter or direct OpenAI for Auto, Standard and Deep Research. Quick Scan uses only the search account. Set `LLM_PROVIDER=openrouter` and add `OPENROUTER_API_KEY` alongside your search key in the local `.env`. OpenRouter defaults to GPT-4.1 Mini. Choose GPT-4.1 Nano for a lower price ceiling. The two accounts are separate. A rejected request never switches to the other account.

Read the [setup and spending guide](docs/setup.md) before running paid research. Check local settings offline with `.venv/bin/python check_connections.py config`. Use `openrouter-auth` to contact the key endpoint only. Running the script without a service makes billable requests.

The new integration has been tested with simulated provider responses. A separate read-only key check succeeded. The included recordings show earlier workflows. No live model generation or new search was performed for this release.

## Public web validation · 25 December 2026

Start with the [review dashboard](reports/public-web.html), [claim checks and limitations](reports/public-web.md) or [captioned walkthrough](dist/MarketLens-public-demo.mp4) ([captions](dist/MarketLens-public-demo.srt)). The public review follows the archived demonstration at 1 minute 41 seconds.

Two public Quick Scans per company tested retrieval and briefing generation for Asana, Shopify and Airbnb. A temporary Codex search connector supplied the web results after anonymous Tavily reached its limit. See the [query and timing records](reports/public-web.json). No account API calls were made. The second pass filled seven of nine rival slots. Retrieval changed between runs and automatic news coverage remains incomplete.

The [blind form](reports/reviewer.html) covers two unseen companies. Open it locally, use public sources and download the judgments before running the model. This standalone form is separate from the historical evidence workbook. Neither exercise currently has independent results.

Reproduce the archived positioning check offline with `.venv/bin/python -m benchmarks.positioning`. It evaluates four additional first-party passages separately from the frozen archive. To try a fresh, anonymous search, run `.venv/bin/python -m benchmarks.public_web asana --out /tmp/marketlens-asana-public` with a new output directory. The other supported subjects are `shopify` and `airbnb`. This explicit command uses the [Tavily keyless endpoint](https://docs.tavily.com/documentation/keyless), a zero-dollar budget and no model. If the service refuses the request, it stops without using account credentials. The regular Streamlit live button still uses the configured providers. Keep draft excerpts local until reviewed.

## V1.4.1 offline submission

Start with the [captioned walkthrough](dist/MarketLens-public-demo.mp4) ([English subtitles](dist/MarketLens-public-demo.srt)) or open the [evidence scorecard](reports/index.html) locally. The [assessment](reports/evaluation.md) links to three offline comparison briefs. Asana uses archived excerpts. Shopify and Airbnb use invented inputs for regression testing. The full [Asana Auto briefing](samples/asana-auto.md) includes citations to the original pages.

See the [one-page architecture](docs/architecture.pdf) for the four roles and evidence checks. In the [curated comparison](samples/asana.md), the saved offers explicitly list Gantt charts for only Asana and ClickUp. Wrike and monday.com retain quoted unit rates without comparable annual totals. ClickUp lists Gantt charts and forms without specifying their limits. Buyer fit is labelled as analyst interpretation. All four products lack verified vendor positioning.

**Offline results.** On these development cases each route matched 9/9 rival names, 6/6 synthetic rank positions and 9/9 dated event sentences. Asana's reference order is unknown. Each route recovered 38 supported fields and withheld 10 others. Auto used zero model calls. Deep Agents used 51 scripted calls across three cases. The [rubric](docs/evaluation.md) explains why these regression results cannot establish real-world accuracy, latency or spend.

**Independent review is pending.** Give each reviewer only the [blank workbook](review/MarketLens-review.xlsx) until they have recorded their own answers. The [human evaluation report](reports/human-evaluation.md) explains the two stages, proposed scoring rules and how to record disagreements. All evidence is supplied locally.

Run `uv run --locked python -m benchmarks.evaluate --check` to reproduce the six graph runs and compare all generated reports. No provider keys are needed for the demo or offline tests.

## Research accuracy and trust

The **Evidence coverage** line counts the target and all returned rivals. It shows how many products have an official price, an affirmative feature, buyer positioning and dated news. A missing field stays visible. These counts describe available evidence and do not measure market share or the probability that a claim is true.

Set a required capability to screen replacement options. A product can remain a competitor on the landscape even if it fails this screen. The matrix, Markdown and JSON show **supported**, **unsupported**, **unverified** or **conflicting** for new runs. Only supported rivals with sufficient product and comparison evidence can lead a recommendation. Check that the intended plan, market and seat count qualify before purchase.

[Review the checks and limitations](docs/review.md) or run the [offline regression cases](tests/test_trust.py). Earlier saved briefings retain their original judgments.

## Start locally

In this workspace, double-click **Start MarketLens.command** on macOS. Alternatively, from the project directory run the commands below. A fresh checkout needs [uv](https://docs.astral.sh/uv/getting-started/installation/).

```sh
uv sync --locked
uv run --locked streamlit run app.py
```

Open the local URL printed in Terminal. Stop the server with Control+C.

### Explore the Competitive Workspace

The app opens on the [curated Asana example](samples/asana.md). The date and research mode identify the briefing. Reading, comparing and downloading use the existing report and consume no provider credits.

1. **Start with the executive summary.** For the ten-seat Asana example, switch between ClickUp’s $9 offer and its $12 regular rate. The comparison moves from $238.80 less to $121.20 more per year. Confirm renewal terms before acting. This is a display scenario for the reviewed example.
2. **Compare options side by side.** Keep the target as the unranked baseline. Choose a rival or compare all three on a wide screen. On smaller screens, choose one rival beside the target. **Differences only** hides identical supported values. Unverified fields stay visible.
3. **Check the evidence.** Choose a company name for its original plan, features, positioning and recent developments. Choose a citation number for the archived excerpt and a link to its publisher. Press Escape to return. Research notes identify gaps and limitations.
4. **Decide what to test.** Select a challenger under the table to see why buyers might switch, what could keep them and a suggested test. Expand **What would change the decision?** for the criteria. The tests are proposals. They do not represent completed customer studies.
5. **Inspect or share the briefing.** Open **Research details** for the original ranking, product terms, dated news, strategic recommendation, methodology and sources. **Export** downloads the full original briefing as Markdown or JSON. Display filters, alternate prices and suggested pairwise tests stay in the workspace.

Use a recent browser with native HTML popovers and CSS `:has()` support. The interface uses only local artwork and styles. The research engine does not run when a reading control changes.

### Try Auto without API keys

Open **Examples**, choose **Replay Auto**, then expand **Research decision and remaining gaps**. The [Asana example](samples/asana-auto.md) runs the production graph on archived excerpts. Its score is 3 out of 14. The offer and feature passages support a shortlist, but the archive cannot settle every positioning and Gantt question. Auto finishes with Quick Scan, records 14 simulated searches and uses zero model calls. The [JSON](samples/asana-auto.json) contains the request, routing decision, citations and activity.

### Try Deep Agents without API keys

1. Choose **Replay Deep Agents** under **Examples**. It runs LangGraph and the installed Deep Agents SDK using scripted model replies and the curated Asana source summaries. The replay uses a fixed buyer scope. It ignores the live research form and makes no provider requests.
2. Open **View steps** and **Simulated activity**. Discovery runs once, research runs for Asana and three rivals, then the comparison specialist selects verified evidence. The script uses 14 search responses, 17 model responses and 30 tool calls. The four private notes stay out of the briefing.
3. Review the three questions, inspect the source register, then download Markdown or JSON. The activity numbers are simulated. Neither download starts another run.

The original **View offline sample** and **View saved Tavily run** buttons still load saved reports without keys.

## Read the examples

| Example | Origin | What it demonstrates |
|---|---|---|
| [Deep Agents replay](samples/asana-deep-replay.md) · [JSON](samples/asana-deep-replay.json) | Real orchestration, scripted providers | Asana compared with ClickUp, monday.com and Wrike. The replays retain all four dated updates. Buyer positioning remains unverified for all four products. |
| [Asana decision briefing](samples/asana.md) · [JSON](samples/asana.json) | Curated from cited sources | Ten US seats and a Gantt requirement. Asana Starter is the reference for ClickUp, Wrike and monday.com. Comparable totals appear only for Asana and ClickUp. |
| [Asana search briefing](samples/asana-tavily.md) · [JSON](samples/asana-tavily.json) | Replayed from 14 live Tavily responses with the V1 rules | A broader small-team search ranks ClickUp, monday.com and Trello. ClickUp's canonical price and Trello's recent news are unverified in this evidence set. |
| [Three industry scenarios](tests/test_sectors.py) | Simulated responses | Asana uses seat pricing, Shopify compares storefront subscriptions and Airbnb tests marketplace fees against nightly prices. Fixture numbers are invented test inputs, never market findings. |

The curated and Tavily examples use different scopes and evidence. The saved Tavily export includes citations and selected passages. Raw search payloads are excluded.

## Run new research

1. Follow the [connection guide](docs/setup.md), then open **New research**. Choose **Exa** or **Tavily** under **Search provider**. With **Auto** selected, set **Maximum depth** to **Quick Scan** to block all model calls. The default **Standard Research** ceiling permits one discovery request and one comparison from the selected model. A **Deep Research** ceiling requires an explicit selection.
2. Enter the company. Add a product category, audience or market when you want to narrow the results. **Use this scope** replaces the draft with the displayed briefing’s scope. It keeps the chosen mode and maximum depth and turns follow-up searches off. Choose a landscape scan, product and pricing comparison, market entry, strategic decision or market monitoring. Monitoring checks the selected news window once per run.
3. In **Comparison settings**, add a capability, seats and any known complexity factors. Leave seats at zero for products billed by other units. **Search once more for gaps** is off by default. It allows at most one extra search per affected company.
4. Check the provider notice before clicking **Run live research**. Use public terms only. The selected search provider receives search queries. Model-assisted paths share the research scope and selected public evidence with the selected provider. OpenRouter forwards this input to an upstream model provider.
5. Inspect the decision, activity, missing evidence and source register. Download Markdown or JSON before refreshing the browser.

| Research mode | Maximum searches | Maximum model requests | How the mode spends |
|---|---:|---:|---|
| Offline examples | 0 | 0 | Saved evidence, no network fallback |
| Auto · Quick Scan ceiling | 8 | 0 | Expand queries and check evidence locally |
| Auto · Standard ceiling, default | 15 | 2 | Optional discovery assistance and one comparison if warranted |
| Auto · Deep ceiling | 25 | 36 | Discovery assistance and optional delegation for permitted follow-up |
| Quick Scan | 8 | 0 | Local discovery and verification |
| Standard Research | 15 | 6 | Optional discovery, up to four profile selections and one comparison |
| Deep Research | 25 | 36 | Delegated discovery, company research and comparison with one shared allowance |

Set the search limit from **3** to the selected maximum. Opting into follow-up keeps that limit in place. When space is tight, MarketLens prioritizes product features. **Update news** puts dated coverage first. Archived examples retain their recorded budgets. Deep Agents permits at most six turns per agent loop and 48 tool calls per run. Failed requests count. These limits measure requests. Charges depend on provider usage and model tokens.

#### How Auto decides

LangGraph checks the first comparisons and can request model assistance before finalizing the shortlist. It then scores the verified profiles to choose the depth for follow-up and synthesis. An Auto report can finish at Quick Scan after using a model during discovery. The activity section records those requests. Scoring is deterministic and provisional. A score of 0–3 suggests Quick, 4–7 Standard and 8–14 Deep. The graph checks whether more work can help, the allowed depth and the remaining budget. An unanswered factual question alone cannot justify a model comparison. Auto can go directly to a Deep specialist without a Standard call. The shortlist, baseline, sources and search allowance stay with the same run.

An unavailable model or failed validation leaves checked findings in place and records the fallback. Explicit manual modes stay pinned. A missing key in a pinned model mode stops before paid searches. If no evidence is usable, the app explains why the run stopped and keeps the previous briefing available for explicit restoration.

The Python entry point accepts `marketlens.workflow.run_research(ResearchRequest(company="Your company"))`. The zero-argument `ResearchRequest()` retains the original Asana example. The default mode is `"auto"`. Use `ResearchRequest(max_depth="tavily")` to disable model use in Auto. Passing `mode="tavily"`, `"openai"` or `"deepagents"` pins the corresponding V1 path. The `max_depth` option applies only to Auto. The historical `tavily` depth ID means Quick Scan with whichever search provider you select. Set `SEARCH_PROVIDER=exa` in the environment or pass `control=RunControl(RunPolicy(search_provider="exa"))` for one run. The JSON export records the choice in `usage.metrics.policy.search_provider`.

### Time and spending limits

Open **New research → Time and spending limits**. Each live run starts with a 120-second deadline, adjustable from 1 to 900 seconds. **Stop research** closes admission for new provider requests and stops waiting for outstanding responses. Local verification and report assembly can finish after the deadline. A request already sent can still incur charges. If the search returned useful evidence, the briefing marks the result partial. Otherwise the workspace shows the reason and request counts.

The USD limit is optional. With a positive limit, enter your highest applicable [Exa rate](https://exa.ai/docs/admin/pricing) for an auto search with highlights and up to ten results in **USD per Exa search**. For Tavily, enter the [Tavily rate](https://www.tavily.com/pricing) in **USD per basic search**. Each [basic search](https://help.tavily.com/articles/6938147944-basic-vs-advanced-search-what-s-the-difference) uses one credit. For direct OpenAI enter the full context size and upper input and output rates per million tokens. OpenRouter applies the [preset ceilings](docs/setup.md#openrouter-spending-controls) automatically. Entering zero for the spending limit permits only cached results. Without a USD limit, the request ceilings still apply. Without prices, the app reports activity and marks unavailable estimates explicitly.

A capped run reserves each search and, before each model request, the full declared context plus the output ceiling of 1,200 tokens for Standard or 1,600 for Deep. Reservation is atomic across workers. A missing rate or bound blocks the affected paid path. This conservative check may decline a call whose final cost would have fit. Reported usage releases unused funds. Missing usage keeps its reservation. The estimate depends on the submitted contract rates and model limits. Use provider-side billing controls for account-wide protection. Incorrect rates, smaller declared contexts and plan-specific billing can make the invoice differ. JSON exports include the entered rates.

### Avoid paying for repeated work

**Run live research** can reuse the latest successful matching report for up to ten minutes in the same session. The research scope, mode, providers, objective, ceiling, search limit, spending settings and deadline must match. A report cannot outlive an underlying cached search. Switching examples has no cost. Partial reports remain eligible for a retry.

| Action | Behavior |
|---|---|
| Run live research | Reuse a matching complete report or verify fresh matching search results again. Fetch missing and expired evidence. |
| Update news | Invalidate the target’s news results. Recheck the other categories and request missing results. |
| Refresh | Invalidate the target’s saved searches before discovery. Run again within the selected limits. |

The last two actions may use model calls. Search reuse requires the same session, provider account, target, query, date and filters. The in-memory cache retains up to 96 search responses that contributed at least one citation. News expires after 10 minutes, prices and discovery after 30 minutes, and product features after two hours. Expiry never extends on a hit. Reused excerpts pass through the ordinary evidence checks. Failed and empty searches can be retried.

Open **Run activity** for request counts, provider-reported tokens, the USD estimate, time by stage, reused searches and the change in verified fields after initial verification. Markdown and JSON carry the same measurements. Field coverage counts one category per product. It cannot assess whether an interpretation was useful. The counts belong to the original run. No additional provider calls are needed to render or export it. The activity limit describes the active provider path. The research decision also records the original ceiling, the suggested level and the depth that delivered the result.

## Interpret and verify

The [Auto decision](docs/ADR-002-auto-research.md), [Deep Agents decision](docs/ADR-001-deep-agents-and-langgraph.md) and [implementation notes](docs/plan.md) explain the four roles, screening rules and limits. The [briefing template](docs/briefing-template.md) documents the decision structure. Verification checks links, passages, dates and plan evidence. Buyer preferences, switching friction and competitive position remain judgments to validate with customers.

Run the complete offline test suite in the extracted project directory.

```sh
uv run --locked python -m unittest discover -s tests -v
```

Read the [review and benchmark results](docs/review.md) for measured changes, remaining limitations and the live acceptance checklist. You can reproduce the checks with the optional quality tools.

~~~sh
uv sync --locked --group quality
uv run --locked --group quality ruff check .
uv run --locked --group quality ruff format --check .
uv run --locked --group quality mypy
uv run --locked python -m benchmarks.offline
~~~

Never include local credentials, virtual environments, browsing profiles or raw provider responses in a shared ZIP.
