# MarketLens V1.16.0

[Start locally](#start-locally) · [Open the notebook](notebooks/marketlens.ipynb) · [Run new research](#run-new-research) · [Developer workspace](#developer-workspace) · [Decision history](docs/history/MarketLens-decisions.md)

MarketLens compares one target with up to three competitors. The Competitive Workspace in Streamlit and its original Markdown and JSON briefings answer three questions.

1. **Who are we really competing against?** A ranked shortlist explains the shared use case, audience fit, geography and evidence gaps. The target stays outside the ranking.
2. **Why would customers choose them over us?** Compare the target and rivals on product capabilities, pricing terms and positioning. Each competitor has a potential advantage and a limitation to test.
3. **What is changing, and what should we do about it?** Read dated developments, a counterargument, a specific action and the evidence that would change that decision.

## Week 4 evaluation

[Week 4 evaluation report](reports/week4/working-tree/README.md) · [Paired results and traces](reports/week4/working-tree/results.json)

The Week 4 improvements ([`fe89af9`](https://github.com/Kanchanedb/week-3-multiagent/commit/fe89af97df233ef30ca312de3789de1d8dd5ed07)) passed 29 of 30 reviewed cases, up from 8 for the v1.16.0 baseline ([`fc66274`](https://github.com/Kanchanedb/week-3-multiagent/commit/fc66274491ef0d9142c991db9c4bd0fa90dfd6db)). The same offline inputs and scoring criteria produced 21 improvements and no regressions. All three required Deep Research retries succeeded. W4-03 still expects an extra search when the saved request disables follow-ups. A [separate permission test](tests/test_qualification.py) verifies that the last available search goes to the conflicting cancellation filter when enabled.

To reproduce the published comparison, follow the [report instructions](reports/week4/working-tree/README.md#reproduction). To evaluate the current checkout against v1.16.0, run `python -m benchmarks.week4.working_tree`. This offline replay writes to `dist/week4-working-tree/` and leaves live cost and latency unmeasured.

For a fresh, billable run of specific reviewed cases, use `python -m benchmarks.week4.live --live W4-13 W4-16`. Each case uses its saved scope, provider, depth ceiling and search cap, with Auto, a cold cache and a 120-second deadline. The runner measures elapsed time through the final response, including partial and failed attempts. A live briefing count measures delivery. The offline pass count evaluates the reviewed expectations against fixed evidence.

The command prints a private folder under `.marketlens/evaluations/`. Each case has a summary, a trace with queries and discovery decisions, screened excerpts in `evidence.json`, and a briefing when available. Match a retrieval event’s `passage_ids` to evidence keys and candidate source IDs to the corresponding pages. The local evidence includes URLs and source text. Keep it out of shared reports and delete the run folder when no longer needed. Ordinary traces omit the evidence file.

[Reviewed comparison](reports/week4/v1.1.0/index.html) · [Case failures and methods](reports/week4/v1.1.0/README.md) · [Golden dataset v1.1.0](benchmarks/week4/cases-v1.1.0.json)

The reviewer accepted four reference answers and corrected 26. On the same 30 offline requests, MarketLens v1.13.1 met 4 reviewed expectations and v1.16.0 met 8. The newer release made all 30 escalation decisions correctly. W4-19 lost the cited Windglass product claim. Live latency and cost remain unmeasured.

Run `python -m benchmarks.week4 --reviewed` with project dependencies and the full Git history to write a fresh comparison to `dist/week4-v1.1.0/`. Network access is blocked during scoring. Both releases run against saved or synthetic sources.

The [original study](reports/week4/README.md), [dashboard](reports/week4/index.html), [review workbook](reports/week4/MarketLens-Week-4.xlsx), [notebook](notebooks/week4.ipynb) and [video](reports/week4/MarketLens-Week-4.mp4) use v1.0.0 references. Run `python -m benchmarks.week4` to reproduce those historical results.

## Try the offline walkthrough

**Should Asana match ClickUp’s price?** The [executed notebook](notebooks/marketlens.ipynb) compares the offer with the regular rate for ten seats, then shows what to test before recommending a discount. You can read the saved outputs on GitHub or run the cells from a local checkout.

~~~sh
uv run --locked --cache-dir .uv-cache --with jupyterlab jupyter lab notebooks/marketlens.ipynb
~~~

From the project root, run the command above and select **Run All** in JupyterLab. The first launch may download dependencies. The exercises use saved evidence and scripted providers. They need no keys and make no live research or judge requests.

- **For readers**, start with the price comparison, original exports and research limits. Section 6 shows how changing just the question changes the evidence checks.
- **For developers**, build the supervisor and specialists in section 1. In section 2, compare the measured timelines for four workers and one worker, then trace a ClickUp citation from a search to the final recommendation. Section 6 shows how the graph rechecks an extra price quote in a synthetic example.

Keep the full checkout when running the notebook. Its [diagrams](notebooks/images/parallel-work.png), [timeline code](notebooks/agent_timeline.py), archived evidence and research modules are local to this repository.

## V1.16.0 · Choose the question and check the limits

[New research](#run-new-research) starts with the question you want to answer. The selected question brings the most relevant comparison settings forward. **Research limits** shows time, requests and the spending cap above the run buttons. The countdown and usage summary use the submitted limits. Enter account rates in [Developer workspace](#developer-workspace) when setting a positive cap.

## V1.15.2 · Review the run and the briefing together

In [Developer workspace](#developer-workspace), **Evaluations** appears above **Run details**. **Agent evals** shows how the agents worked. **LLM as judge** offers a separate review of the briefing against its sources. Opening either panel is free.

## V1.15.1 · One app for reading and inspecting a briefing

Choose [Developer workspace](#developer-workspace) beside **New research** to inspect the current run. **Back to briefing** returns to the same report. Both views use the usual **Start MarketLens.command** launcher.

## V1.15.0 · One-page briefing

The [reader](#explore-the-competitive-workspace) starts with a decision, a recommendation and a next step. The comparison keeps plan terms close to prices. **Supporting evidence** groups the ranking, dated news, methods and source register. The optional feedback question follows the evidence. The original Markdown and JSON downloads still include the full research record.

## Evaluation pipeline

Start with the [pipeline diagram and evaluation guide](docs/evaluation-pipeline.md). It connects the input, agent assignments, tools, retrieval, claim verification and final answer to the offline benchmarks, user feedback, optional LLM judge and independent review.

The [live Asana study using Exa](reports/asana-exa-deep-2026-12-26.md) follows one partial run through all 111 events. All 11 Exa requests succeeded, yet one worker reached no sources and the comparison needed a fallback. The report includes every check, per-agent scores and two extraction errors found by inspecting the evidence.

## V1.14.1 · Retry an empty shortlist with Deep Research

Select **Auto** and set **Advanced research settings → Maximum allowed depth** to **Deep Research**. If the first discovery pass verifies no competitors and the budget allows it, Auto delegates a second pass. To start with a specialist immediately, select **Deep Research** under **Research depth**. The [recorded Tavily retry](reports/auto-discovery-1.14.1.md) and [Exa run with a Standard ceiling](reports/gen-academy-exa-standard-2026-12-27.md) show why a verified company description can still leave the shortlist empty.

## V1.14.0 · Research an unfamiliar company

Open **New research**, enter the company name and select **Run live research**. The other text fields are optional. When the first results leave the offering unclear, MarketLens checks the company's products and services before it chooses rivals. It can use a product description to find comparisons or look for suppliers in the same market. **Methods and assumptions** links the evidence for the inferred category. A category you enter takes priority.

**Potential competitors** have evidence of a similar offering. They still need a buyer fit check. A shared name or sparse evidence can leave the report partial or prompt you to narrow the search. See the [cross-industry tests and their limits](reports/cross-industry-1.14.0.md).

## V1.13.1 · Measure what each provider attempt contributes

[Compare the Asana runs](reports/asana-exa-efficiency-2026-12-26.md) or [inspect every agent and query](reports/asana-exa-efficiency-2026-12-26.json). The final live run retained new evidence from 14 of 15 searches. The prior run retained new evidence from 12 of 16. The shortlist changed. To hold the products constant, run `.venv/bin/python -m benchmarks.efficiency` for a free scripted test of discovery, company research, targeted follow-ups and verification. The [evaluation guide](docs/evaluation-pipeline.md#search-efficiency) lists all 24 new regressions.

## V1.13.0 · Evaluate what each search adds

The [Asana retrieval study](reports/asana-exa-retrieval-2026-12-26.md) compares every worker with the previous complete run. Retention fell from 25/90 to 23/90 while field coverage rose from 18/20 to 19/20. The [retrieval controls](docs/evaluation-pipeline.md#retrieval-regressions) cover distinct discovery intents, targeted follow-ups, shared evidence and passage ranking. Run `.venv/bin/python -m benchmarks.retrieval` for the offline ranking checks.

## V1.12.1 · Check each worker’s evidence

The [Asana before and after report](reports/asana-exa-rerun-2026-12-26.md) compares the baseline and three live briefings under the same scope and limits, plus a failed start. The [incident regressions](docs/evaluation-pipeline.md#asana-regressions) cover scoped Exa queries, duplicate requests, missing evidence, claim extraction and comparison validation. Run them offline with `.venv/bin/python -m unittest discover -s tests -p 'test_*regressions.py'`.

## V1.12.0 · Inspect every research run

In the [developer workspace](#developer-workspace), choose **Offline runs · Asana → Replay Deep Agents** for a free walkthrough. Open **Evaluations → Agent evals** to review the input, delegation, tool arguments, retrieval results, handoffs and final checks. The same local recorder runs during live research. **New research → Advanced research settings → Save new traces on this computer** optionally archives future submissions.

Run `.venv/bin/python -m benchmarks.trajectory` to exercise the six fixed runs and a deliberately off-topic search. The [trajectory guide](docs/trajectory-evaluations.md) explains the live measurements and [offline results](reports/trajectory-1.12.0.json).

## V1.11.0 · Evaluate completed briefings

At the end of the briefing, answer **Did this help you decide what to do next?** and choose **Save feedback**. A usefulness rating, issue tags and a comment are optional. In the developer workspace, **Evaluations → LLM as judge** uses the seven existing review criteria and explains its ratings against the saved sources. Only **Run LLM judge** can start a separate paid review. A saved judgment for the same report, provider, model and rubric is reused.

Run `.venv/bin/python -m benchmarks.feedback` to summarize local evaluations. The [evaluation guide](docs/briefing-evaluations.md) covers the scoring method, privacy, billing, exports and per-briefing results.

## V1.10.0 · Search and read pages with Context.dev

Set `CONTEXT_DEV_API_KEY` in the local `.env`. In **New research → Advanced research settings → Search provider**, choose **Context.dev**. Set `SEARCH_PROVIDER=context` to make that choice the default. With no preference, MarketLens checks for Exa, Tavily and Context.dev keys in that order. It uses a single search account throughout a run.

**Scrape up to 2 relevant public pages** is optional and starts off. MarketLens can read a company overview or comparison before ranking, then use spare requests to check eligible vendor pages for missing facts. Each read uses a slot in the selected request limit. A page and its search excerpt cannot provide two independent votes. See the [setup and cost guide](docs/setup.md#contextdev-search-and-page-reads) and the [live Zscaler connection check](reports/context-dev-1.10.0.md).

## V1.9.1 · Match product abbreviations in comparison sources

MarketLens can learn an abbreviation from a branded offering and match it to a specific rival’s description. With a broad category, it also checks the product type on the same target page. A navigation heading cannot establish a buyer task. A stopped search now explains which review requirement was missing. See the [Zscaler check](reports/zscaler-2026-12-25.md) for the live failure and the corrected offline results.

## V1.9.0 · Semantic competitor verification

When sources use different words for the same work, MarketLens can ask the selected model whether a buyer could choose one offering in place of the other. For example, the [synthetic tests](tests/test_semantic.py) compare “endpoint protection” with “endpoint security”. Open **Developer workspace → Discovery notes** to see whether the review ran. The shortlist cites each description separately. A single independent head-to-head comparison earns weak confidence and cannot support a switching recommendation on its own.

This check runs automatically on eligible proposals in model-enabled modes. It uses existing search results and at most one request from the current model allowance. With **Auto → Standard Research**, planning and review can use both requests. Local rules then produce the final comparison. **Quick Scan** stays model-free. See the [verification rules](docs/plan.md#semantic-competitor-verification).

## V1.8.0 · Search with Exa

Add `EXA_API_KEY` to the local `.env` file. Open **New research → Advanced research settings → Search provider** and select **Exa**. With no explicit `SEARCH_PROVIDER`, MarketLens selects Exa when its key is present. Set `SEARCH_PROVIDER=exa` to require Exa even if its key is missing. A run uses one search account throughout, including delegated searches and follow-ups. Your model account stays independent.

Use `.venv/bin/python check_connections.py config` for an offline configuration check. The optional `.venv/bin/python check_connections.py exa` makes one potentially billable search. See [Exa setup and spending controls](docs/setup.md#exa-search) and [verification results](reports/exa-search-1.8.0.md).

## V1.7.4 · Compare companies with several business lines

Enter the company name in **New research**. MarketLens checks the offerings in company descriptions, operating segments and direct comparisons. Where sources describe several businesses, it can use a cited rival to check which offering they share. You can still enter a category to focus on a particular division.

The [live Baker Hughes briefing](reports/baker-hughes-2026-12-25.md) found SLB and Halliburton for oilfield services and excluded BKR as the target's own ticker. The briefing records a single run. New searches use their own evidence.

## V1.7.3 · Recover a market from comparison headings

Company-only searches can use a shared task described by two independent sources, including comparison headings. A task mentioned for a rival can guide a follow-up search. It still needs evidence linking it to the target before ranking. When every cited mention of a brand refers to the same longer product name, the pair takes one slot.

If MarketLens finds only the target, the briefing shows **Partial results**. You can retry in **New research** without reusing the empty shortlist. See the [CrowdStrike check](reports/crowdstrike-2026-12-25.md) for the live failure and the two rivals recovered from saved responses.

## V1.7.2 · Give the model a chance to identify the market

For a company-only search, choose **Auto** with **Standard Research** as the maximum depth to allow model-assisted discovery. The selected search provider retrieves pages. The configured model can suggest search phrases and rivals from the excerpts. **Quick Scan** uses local checks only. See **Methods and assumptions** for the category evidence and **Developer workspace → Run activity** for call counts.

MarketLens now checks multiple descriptions of the company against available comparisons. A category you supply always takes priority. Read the [company discovery checks](reports/company-discovery-1.7.2.md) for the CrowdStrike, Baker Hughes and Genesys examples and their limitations.

## V1.7.1 · Keep a company’s own stock symbol out of the shortlist

When a source identifies a company’s ticker, MarketLens excludes that symbol from the rival list and links the evidence under **Methods and assumptions**. An unfamiliar uppercase name can still qualify as a company. If an earlier briefing contains a mistaken match, choose **New research**, confirm the intended scope and select **Refresh**. Fresh provider calls may use credits.

Search categories now follow the supplied scope or the company’s cited description. MarketLens removed company-specific category shortcuts and lists of brands to exclude by industry. It still uses product spelling and website hints, category vocabulary, evidence checks and search limits. The [adaptive search audit](reports/adaptive-search-1.7.1.md) explains the remaining rules and the limits of the offline tests.

## V1.7.0 · Start with any company name

Open **New research**, type a company name and select **Run live research**. Product category, target customers and market are optional. If several businesses share a name, add a product or service, a country or a region. The opening Asana example stays separate from a new search. **Use this scope** intentionally copies a displayed request.

MarketLens looks for a company overview and comparisons. When the category is blank, it can extract a product or service from a branded page or two independent descriptions. **Methods and assumptions** links the evidence for the inferred category. A single page can suggest a search direction while the website remains unconfirmed for pricing. An explicit category takes precedence.

When direct comparisons are scarce, MarketLens can search the category without the target’s name. **Potential competitors** are suppliers whose offerings appear in at least two independent sources. They need further verification and cannot lead a switching recommendation. Companies with little public coverage may have an incomplete profile or no usable results. See the [company search checks](reports/company-search-1.7.0.md) for examples and limits.

## V1.6.0 · Find competitors beyond the first results

In **New research**, start with **Auto** and a **Standard Research** ceiling. Try **Blitzy**, **AI SDLC**, **enterprise customers** and **United States**. The search limit slider controls the entire run. Lower it for a smaller search budget. A fresh search can use credits. Use the [developer workspace](#developer-workspace) to replay offline runs.

When the first searches leave gaps, MarketLens can try different language for the buying task, check an unfamiliar company’s website and look for a second comparison. Standard and Deep can ask the selected model to suggest search terms and find product names in the initial excerpts. Quick Scan does this work locally. Direct competition requires a shared task and either an explicit comparison or two independent comparison publishers. The developer workspace includes discovery notes that explain additional searches and gaps.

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

Start with the [review dashboard](reports/public-web.html) or [claim checks and limitations](reports/public-web.md). In the original local distribution, the public review starts at 1 minute 41 seconds in `dist/MarketLens-public-demo.mp4`. English captions are in `dist/MarketLens-public-demo.srt`.

Two public Quick Scans per company tested retrieval and briefing generation for Asana, Shopify and Airbnb. A temporary Codex search connector supplied the web results after anonymous Tavily reached its limit. See the [query and timing records](reports/public-web.json). No account API calls were made. The second pass filled seven of nine rival slots. Retrieval changed between runs and automatic news coverage remains incomplete.

The [blind form](reports/reviewer.html) covers two unseen companies. Open it locally, use public sources and download the judgments before running the model. This standalone form is separate from the historical evidence workbook. Neither exercise currently has independent results.

Reproduce the archived positioning check offline with `.venv/bin/python -m benchmarks.positioning`. It evaluates four additional first-party passages separately from the frozen archive. To try a fresh, anonymous search, run `.venv/bin/python -m benchmarks.public_web asana --out /tmp/marketlens-asana-public` with a new output directory. The other supported subjects are `shopify` and `airbnb`. This explicit command uses the [Tavily keyless endpoint](https://docs.tavily.com/documentation/keyless), a zero-dollar budget and no model. If the service refuses the request, it stops without using account credentials. The regular Streamlit live button still uses the configured providers. Keep draft excerpts local until reviewed.

## V1.4.1 offline submission

Open the historical [evidence scorecard](reports/index.html) locally or use the [notebook](notebooks/marketlens.ipynb) for the current walkthrough. The [assessment](reports/evaluation.md) links to three offline comparison briefs. Asana uses archived excerpts. Shopify and Airbnb use invented inputs for regression testing. The full [Asana Auto briefing](samples/asana-auto.md) includes citations to the original pages.

See the [one-page architecture](docs/architecture.pdf) for the four roles and evidence checks. In the [curated comparison](samples/asana.md), the saved offers explicitly list Gantt charts for only Asana and ClickUp. Wrike and monday.com retain quoted unit rates without comparable annual totals. ClickUp lists Gantt charts and forms without specifying their limits. Buyer fit is labelled as analyst interpretation. All four products lack verified vendor positioning.

**Offline results.** On these development cases each route matched 9/9 rival names, 6/6 synthetic rank positions and 9/9 dated event sentences. Asana's reference order is unknown. Each route recovered 38 supported fields and withheld 10 others. Auto used zero model calls. Deep Agents used 51 scripted calls across three cases. The [rubric](docs/evaluation.md) explains why these regression results cannot establish real-world accuracy, latency or spend.

**Independent review is pending.** Give each reviewer only the [blank workbook](review/MarketLens-review.xlsx) until they have recorded their own answers. The [human evaluation report](reports/human-evaluation.md) explains the two stages, proposed scoring rules and how to record disagreements. All evidence is supplied locally.

Run `uv run --locked python -m benchmarks.evaluate --check` to reproduce the six graph runs and compare all generated reports. No provider keys are needed for the demo or offline tests.

## Research accuracy and trust

Open **Evidence coverage** under the comparison. It counts the target and all returned rivals. It shows how many products have an official price, an affirmative feature, buyer positioning and dated news. A missing field stays visible. These counts describe available evidence and do not measure market share or the probability that a claim is true.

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

1. **Read the recommendation and next step.** For the ten-seat Asana example, switch between ClickUp’s $9 offer and its $12 regular rate. The comparison moves from $238.80 less to $121.20 more per year. Confirm renewal terms before acting. This is a display scenario for the reviewed example.
2. **Compare options side by side.** Keep the target as the unranked baseline. Choose a rival or compare all three on a wide screen. On smaller screens, choose one rival beside the target. **Differences only** hides identical supported values. Unverified fields stay visible.
3. **Check the evidence.** Choose a company name for its original plan, features, positioning and recent developments. Choose a citation number for the archived excerpt and a link to its publisher. Press Escape to return. Check unverified fields before relying on an offer.
4. **Decide what to test.** Open **Reasons to switch or stay** to compare buyer trade-offs, or **How buyers might choose** for a shortlist that includes indirect or potential competitors. Expand **What would change the decision?** for the criteria. The tests are proposals. They do not represent completed customer studies.
5. **Inspect or share the briefing.** Use **Plan terms** under the comparison for the original offers. Open **Supporting evidence** for the ranking, dated news, methods and source register. **Export** downloads the full original briefing as Markdown or JSON. Display filters, alternate prices and suggested pairwise tests stay in the workspace.

Use a recent browser with native HTML popovers and CSS `:has()` support. The interface uses only local artwork and styles. The research engine does not run when a reading control changes.

After viewing another report, **New research → View offline sample** returns to the saved Asana briefing without using credits.

### Developer workspace

Select **Developer workspace** beside **New research**. The same tab shows diagnostics for the current run, offline replays and the optional model review. Select **Back to briefing** to return. Changing views keeps your report and downloads in place and makes no provider requests. Anyone using the app can open this view for their own session.

Under **Evaluations**, choose the part of the work you want to check.

- **[Agent evals](docs/trajectory-evaluations.md)** includes **Trajectory checks**, **Retrieval quality** and **Event timeline**. If the briefing has no recorded trace, choose an offline replay to inspect an example.
- **[LLM as judge](docs/briefing-evaluations.md)** checks the original briefing against saved excerpts. Only **Run LLM judge** starts a new paid review.

Under **Offline runs · Asana**, choose **View saved Tavily run** or **View offline sample** to open the selected briefing immediately in the same tab. **Replay Auto** and **Replay Deep Agents** run the workflow on saved evidence and keep the steps visible in Developer workspace. After a replay, choose **Back to briefing** to read the result. All four options work offline.

### Try Auto without API keys

In the developer workspace, open **Offline runs · Asana**, choose **Replay Auto**, then expand **Research decision and remaining gaps**. The [Asana example](samples/asana-auto.md) runs the production graph on archived excerpts. Its score is 3 out of 14. The offer and feature passages support a shortlist, but the archive cannot settle every positioning and Gantt question. Auto finishes with Quick Scan, records 14 simulated searches and uses zero model calls. The [JSON](samples/asana-auto.json) contains the request, routing decision, citations and activity.

### Try Deep Agents without API keys

1. Choose **Replay Deep Agents** under **Developer workspace → Offline runs · Asana**. It runs LangGraph and the installed Deep Agents SDK using scripted model replies and the curated Asana source summaries. The replay uses a fixed buyer scope. It ignores the live research form and makes no provider requests.
2. Open **View steps** and **Simulated activity**. Discovery runs once, research runs for Asana and three rivals, then the comparison specialist selects verified evidence. The script uses 14 search responses, 17 model responses and 30 tool calls. The four private notes stay out of the briefing.
3. Select **Back to briefing**, inspect the source register, then download Markdown or JSON. The activity numbers are simulated. Neither download starts another run.

## Read the examples

| Example | Origin | What it demonstrates |
|---|---|---|
| [Deep Agents replay](samples/asana-deep-replay.md) · [JSON](samples/asana-deep-replay.json) | Real orchestration, scripted providers | Asana compared with ClickUp, monday.com and Wrike. The replays retain all four dated updates. Buyer positioning remains unverified for all four products. |
| [Asana decision briefing](samples/asana.md) · [JSON](samples/asana.json) | Curated from cited sources | Ten US seats and a Gantt requirement. Asana Starter is the reference for ClickUp, Wrike and monday.com. Comparable totals appear only for Asana and ClickUp. |
| [Asana search briefing](samples/asana-tavily.md) · [JSON](samples/asana-tavily.json) | Replayed from 14 live Tavily responses with the V1 rules | A broader small-team search ranks ClickUp, monday.com and Trello. ClickUp's canonical price and Trello's recent news are unverified in this evidence set. |
| [Three industry scenarios](tests/test_sectors.py) | Simulated responses | Asana uses seat pricing, Shopify compares storefront subscriptions and Airbnb tests marketplace fees against nightly prices. Fixture numbers are invented test inputs, never market findings. |

The curated and Tavily examples use different scopes and evidence. The saved Tavily export includes citations and selected passages. Raw search payloads are excluded.

## Run new research

Follow the [connection guide](docs/setup.md), then select **New research**. Only **Company** is required. Product category, target customers and market help distinguish similar companies.

**A fresh draft** starts with **Who are my competitors?**, the past 30 days, a blank team size and no required capability. All four optional checkboxes and **Search once more for gaps** start off. **Auto** has a **Standard Research** ceiling, a 120-second deadline, up to 15 search or page requests and up to two AI calls. **There is no spending cap by default.** Live requests can incur charges.

### Choose the question

Each question changes what the [research workflow checks](marketlens/routing.py). Open **Refine your research (optional)** for the most relevant settings. Its **Advanced settings** section keeps the other criteria available. Switching questions preserves your edits.

| Question | Settings shown first | What the workflow checks |
|---|---|---|
| Who are my competitors? | Required capability, multiple segments or markets | Which rivals qualify and where evidence about buyers or product fit is missing |
| How do products and prices compare? | Team size, required capability, complex pricing | Whether the plans, billing terms and seat counts support a comparison |
| Should we enter this market? | Emerging market, multiple segments or markets | Whether an offer applies in the specified market and which claims need confirmation |
| How should we respond to competitors? | Detailed recommendations | Which buyer trade-offs warrant further analysis within the selected depth |
| What has changed recently? | News window | Which dated updates are verified in the window. This runs once. |

### Review the run

1. Choose **Research depth**. Under **Advanced research settings**, check the search provider, model and maximum allowed depth. A Quick Scan ceiling prevents AI calls. Search charges can still apply.
2. Check [Research limits](#time-and-spending-limits) above the run buttons. Select **Edit limits** to change the deadline, spending cap or request count. **Search once more for gaps** permits at most one extra lookup per affected company within that count.
3. Read the provider notice before selecting **Run live research**. Use public terms only. The search provider receives search queries. If page reads are enabled, Context.dev also receives selected public result URLs. Model-assisted paths share the research scope and selected public evidence with the model provider. OpenRouter forwards this input to an upstream provider.
4. Watch the time remaining, requests, AI calls and estimated cost. A short usage summary follows the supporting evidence. **Estimate unavailable** means the total is unknown. Check unverified fields and the source register before acting. Download Markdown or JSON before refreshing the browser.

**Use this scope** copies the displayed briefing’s settings and turns follow-up searches off. If you change the company, the form keeps your edits and clears unchanged copied criteria on submission. Turn on **Keep copied settings if I change companies** to reuse the same criteria. Your chosen depth and ceiling stay in place.

| Research depth | Maximum search and page requests | Maximum model requests | How the mode spends |
|---|---:|---:|---|
| Offline examples | 0 | 0 | Saved evidence, no network fallback |
| Auto · Quick Scan ceiling | 8 | 0 | Expand queries and check evidence locally |
| Auto · Standard ceiling, default | 15 | 2 | Optional planning, then semantic verification or final comparison within the cap |
| Auto · Deep ceiling | 25 | 36 | One delegated retry for an empty shortlist and optional follow-up on evidence gaps |
| Quick Scan | 8 | 0 | Local discovery and verification |
| Standard Research | 15 | 6 | Planning, verification, up to four profile selections and a comparison if budget remains |
| Deep Research | 25 | 36 | Delegated discovery, company research and comparison with one shared allowance |

Set the search limit from **3** to the selected maximum. Opting into follow-up keeps that limit in place. When space is tight, MarketLens prioritizes product features. **Update news** puts dated coverage first. Archived examples retain their recorded budgets. Deep Agents permits at most six turns per agent loop and 48 tool calls per run. Failed requests count. These limits measure requests. Charges depend on provider usage and model tokens.

### How Auto decides

Auto checks for an empty shortlist before it scores the profiles. With Deep Research allowed, it reserves two searches for a discovery specialist and one product search per possible subject. That requires six remaining searches, or five when the target product lookup already ran. A blocked provider, unavailable model, cancellation or spending limit can prevent the retry. The specialist looks for the target’s offering and independent comparisons. The same checks apply to every candidate. The optional **Search once more for gaps** switch controls subsequent searches for missing company facts. It can remain off during this discovery retry.

LangGraph checks the first comparisons and can request model assistance before finalizing the shortlist. It then scores the verified profiles to choose the depth for follow-up and synthesis. An Auto report can finish at Quick Scan after using a model during discovery. The developer workspace records those requests in **Run activity**. Scoring is deterministic and provisional. A score of 0–3 suggests Quick, 4–7 Standard and 8–14 Deep. The graph checks whether more work can help, the allowed depth and the remaining budget. An unanswered factual question alone cannot justify a model comparison. Auto can go directly to a Deep specialist without a Standard call. The shortlist, baseline, sources and search allowance stay with the same run.

An unavailable model or failed validation leaves checked findings in place and records the fallback. Explicit manual modes stay pinned. A missing key in a pinned model mode stops before paid searches. If no evidence is usable, the app explains why the run stopped and keeps the previous briefing available for explicit restoration.

The Python entry point accepts `marketlens.workflow.run_research(ResearchRequest(company="Your company"))`. The zero-argument `ResearchRequest()` retains the original Asana example. The default mode is `"auto"`. Use `ResearchRequest(max_depth="tavily")` to disable model use in Auto. Passing `mode="tavily"`, `"openai"` or `"deepagents"` pins the corresponding V1 path. The `max_depth` option applies only to Auto. The historical `tavily` depth ID means Quick Scan with whichever search provider you select. Set `SEARCH_PROVIDER=exa` in the environment or pass `control=RunControl(RunPolicy(search_provider="exa"))` for one run. To opt in to Context.dev page reads, pass `control=RunControl(RunPolicy(search_provider="context", context_scrape=True))`. The JSON export records the provider in `usage.metrics.policy.search_provider`.

### Time and spending limits

Open **New research → Research limits → Edit limits**. Each live run starts with a 120-second deadline, adjustable from 1 to 900 seconds. **Stop research** closes admission for new provider requests and stops waiting for outstanding responses. Local verification and report assembly can finish after the deadline. A request already sent can still incur charges. If the search returned useful evidence, the briefing marks the result partial. Otherwise the workspace shows the reason and request counts.

A blank cap allows paid requests within the request limits. Enter zero for cached results only. A positive cap disables all three run actions until the necessary rates are available. **Open billing settings** takes you to **Developer workspace → Billing settings**. Choose **Save billing settings**, then return to **New research**. The current draft stays in place. Saved rates apply to this session only. Editing rates does not alter previous reports.

For Context.dev enter the highest applicable USD price per [credit](https://docs.context.dev/account/credits), allowing for Burst Mode. With a positive limit, enter your highest applicable [Exa rate](https://exa.ai/docs/admin/pricing) for an auto search with highlights and up to ten results in **USD per Exa search**. For Tavily, enter the [Tavily rate](https://www.tavily.com/pricing) in **USD per basic search**. Each [basic search](https://help.tavily.com/articles/6938147944-basic-vs-advanced-search-what-s-the-difference) uses one credit. For direct OpenAI enter the full context size and upper input and output rates per million tokens. OpenRouter applies the [preset ceilings](docs/setup.md#openrouter-spending-controls) automatically. Entering zero for the spending limit permits only cached results. Without a USD limit, the request ceilings still apply. Without prices, the app reports activity and marks unavailable estimates explicitly.

A capped run reserves each search and, before each model request, the full declared context plus the output ceiling of 1,200 tokens for Standard or 1,600 for Deep. Reservation is atomic across workers. A missing rate or bound blocks the affected paid path. This conservative check may decline a call whose final cost would have fit. Reported usage releases unused funds. Missing usage keeps its reservation. The estimate depends on the submitted contract rates and model limits. Use provider-side billing controls for account-wide protection. Incorrect rates, smaller declared contexts and plan-specific billing can make the invoice differ. JSON exports include the entered rates.

### Avoid paying for repeated work

**Run live research** can reuse the latest successful matching report for up to ten minutes in the same session. The research scope, mode, providers, objective, ceiling, search limit, spending settings and deadline must match. A report cannot outlive an underlying cached search. Switching examples has no cost. Partial reports remain eligible for a retry.

| Action | Behavior |
|---|---|
| Run live research | Reuse a matching complete report or verify fresh matching search results again. Fetch missing and expired evidence. |
| Update news | Invalidate the target’s news results. Recheck the other categories and request missing results. |
| Refresh | Invalidate the target’s saved searches before discovery. Run again within the selected limits. |

The last two actions may use model calls. Search reuse requires the same session, provider account, target, query, date and filters. The in-memory cache retains up to 96 contributing search and page responses. A cited page retains its originating search and can be read from the cache only when scraping is enabled. News expires after 10 minutes, prices and discovery after 30 minutes, and product features after two hours. Expiry never extends on a hit. Reused excerpts pass through the ordinary evidence checks. Failed and empty searches can be retried.

Open **Developer workspace → Run activity** for request counts, provider-reported tokens, the USD estimate, time by stage, reused searches and the change in verified fields after initial verification. Markdown and JSON carry the same measurements. Field coverage counts one category per product. It cannot assess whether an interpretation was useful. The counts belong to the original run. No additional provider calls are needed to render or export it. The activity limit describes the active provider path. The research decision also records the original ceiling, the suggested level and the depth that delivered the result.

## Interpret and verify

Use the [decision history](docs/history/MarketLens-decisions.md) to trace a change to its tests and examples. Follow the [release instructions](docs/history/README.md) when recording a new version.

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

Never include the local `.marketlens/` evaluation directory, credentials, virtual environments, browsing profiles or raw provider responses in a shared ZIP.
