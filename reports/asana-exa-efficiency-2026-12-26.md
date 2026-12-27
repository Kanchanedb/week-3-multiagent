# Asana alternatives · what each Exa search contributed

**26 December 2026, local time** · [Live scores by run, agent and query](asana-exa-efficiency-2026-12-26.json) · [Fixed offline case](efficiency-1.13.1.json) · [Evaluation guide](../docs/evaluation-pipeline.md#search-efficiency)

The final Deep Research run used **15 Exa searches**. Fourteen returned at least one new passage retained in the briefing, up from 12 of 16 in the [previous completed run](asana-exa-retrieval-2026-12-26.md). The second discovery search supplied two retained passages. One follow-up found Wrike’s missing positioning statement.

**The shortlist changed.** MarketLens ranked ClickUp, monday.com and Wrike, all with moderate comparison confidence. Start with ClickUp for a trial of rescheduling dependent tasks. The four products including Asana had evidence of Gantt charts. Check the proposed plan, renewal terms and eligibility for ten seats before comparing costs. The evidence did not support comparable annual totals.

## What improved on the same products

The three shared products were Asana, monday.com and Wrike. Their company workers and follow-ups retained **15/50 → 15/48** passages, covering **15/15 fields both times**. They used ten searches in both runs. Wrike’s initial features search still supplied no retained passage. Its positioning follow-up supplied two, from three results instead of five. The other shared workers retained the same number as before.

The extra field and one fewer search in the overall comparison came from a change in the fourth product. ClickUp supplied all five fields in three searches. Smartsheet previously supplied four fields in four searches. **Smartsheet pricing remains unresolved**, including on the intermediate run. The final run never researched it.

## Scores by worker

Retention is the number of distinct screened passages in the final register divided by distinct screened passages returned to that worker. Contribution counts provider attempts that first returned a retained passage for that subject and topic. A dash means no lookup. Direct graph searches stay separate from company agents.

| Worker | Previous retention | Final retention | Contributing attempts, previous → final | Model / tool calls, previous → final |
|---|---:|---:|---:|---:|
| Supervisor | — | — | — | 7 / 7 → 7 / 7 |
| Competitor discovery | 4/20 · 20.0% | 5/20 · 25.0% | 1/2 → 2/2 | 1 / 2 → 1 / 2 |
| Asana | 6/15 · 40.0% | 6/15 · 40.0% | 3/3 → 3/3 | 2 / 3 → 2 / 3 |
| monday.com | 4/15 · 26.7% | 4/15 · 26.7% | 3/3 → 3/3 | 2 / 3 → 2 / 3 |
| Wrike | 3/15 · 20.0% | 3/15 · 20.0% | 2/3 → 2/3 | 2 / 3 → 2 / 3 |
| Smartsheet | 4/15 · 26.7% | — | 2/3 → — | 2 / 3 → — |
| ClickUp | — | 5/15 · 33.3% | — → 3/3 | — → 2 / 3 |
| Wrike positioning follow-up | 2/5 · 40.0% | 2/3 · 66.7% | 1/1 → 1/1 | 0 / 0 → 0 / 0 |
| Smartsheet pricing follow-up | 0/5 · 0% | — | 0/1 → — | 0 / 0 → — |
| Comparative analysis | — | — | — | 1 / 1 → 1 / 1 |
| **Total** | **23/90 · 25.6%** | **25/83 · 30.1%** | **12/16 → 14/15** | **17 / 22 → 17 / 22** |

The supervisor delegated six assignments. The comparison specialist submitted a supported comparison in both runs. Neither issued a search. Every worker with results in these two runs had 100% subject mentions. All four analysis handoffs matched their screened inputs, with no rejected or failed tools. The graph’s routing check counts later Auto investigations. The follow-ups here ran inside manual Deep research nodes before routing.

## All observed runs

The baseline is V1.13.0, the most recent completed run before this change. V1.12.1 is included for continuity. The two new runs are shown in execution order. Both started after midnight UTC on 27 December, still 26 December locally. All used the same research date, US small project teams, ten seats, project management software, Gantt charts, a 30-day news window and follow-ups enabled. Each used manual Deep Research, Exa and OpenRouter `openai/gpt-4.1-mini`, without cache hits. Limits were 25 searches, 36 model calls, 48 tool calls and 300 seconds.

| Measure | Earlier V1.12.1 | Before V1.13.0 | Interim | Final V1.13.1 |
|---|---:|---:|---:|---:|
| Run prefix | `456b31bae83c` | `f8120edbd3e7` | `6ab95f58d3ce` | `257c41fbe704` |
| Trajectory checks passed | 13/13 | 13/13 | 13/13 | 13/13 |
| Searches / models / tools | 16 / 17 / 22 | 16 / 17 / 22 | 17 / 17 / 22 | 15 / 17 / 22 |
| Subject mentions | 90/90 | 90/90 | 90/91 | 83/83 |
| Contributing attempts | 12/16 · 75.0% | 12/16 · 75.0% | 13/17 · 76.5% | 14/15 · 93.3% |
| All retained | 25/90 · 27.8% | 23/90 · 25.6% | 23/91 · 25.3% | 25/83 · 30.1% |
| First discovery retained | 4/10 | 4/10 | 2/10 | 3/10 |
| Second discovery retained | 0/10 | 0/10 | 2/10 | 2/10 |
| Second discovery URLs previously seen | 6/10 | 1/10 | 2/10 | 2/10 |
| Initial company retained | 21/60 | 17/60 | 19/60 | 18/60 |
| Follow-up retained | 0/10 | 2/10 | 0/11 | 2/3 |
| Follow-up gaps resolved | Unrecorded | 1/2 | 0/3 | 1/1 |
| Verified fields | 18/20 | 19/20 | 17/20 | 20/20 |
| Fields per search | 1.125 | 1.188 | 1.000 | 1.333 |
| Elapsed seconds | 26.19 | 21.73 | 24.17 | 24.59 |
| Exa USD | 0.112 | 0.112 | 0.119 | 0.105 |
| OpenRouter USD | 0.0121388 | 0.0116888 | 0.0110948 | 0.0110184 |
| Combined reported USD | 0.1241388 | 0.1236888 | 0.1300948 | 0.1160184 |

The final provider total fell 6.2% versus V1.13.0. Elapsed time rose 2.86 seconds. Both new runs together reported **$0.2461132**. All requests had receipts. The last briefing also shows a conservative budget estimate of $0.1167096. Its [budget calculation](../marketlens/runtime.py) uses the higher of the token estimate and the provider charge for each model call.

## Why the second search still ran

Neither new first search produced three direct rivals meeting the independent corroboration rule. Each additional search returned ten results, including two previously seen URLs. Each contributed two retained passages. The measured savings in the final run came from fewer follow-ups. The conditional discovery skip ran in the fixed offline case below.

The interim run ranked ClickUp, monday.com and Smartsheet. ClickUp and monday.com each retained 4/15 initial passages and 0/3 follow-up passages. Smartsheet retained 5/15 initially and 0/5 on its pricing retry. Asana retained 6/15. All three follow-ups failed to repair the selected field. Switching to a contiguous pricing excerpt still produced no verified amount.

Replaying only the retained initial product sources revealed two positioning statements that the verifier missed. ClickUp described a tool designed for small business owners. monday.com associated Gantt charts with a team’s projects. The revised rules accept those complete statements while withholding speculation, negation, fragments and generic slogans. Both gaps cleared in a local replay and in the final live run. These are vendor positioning claims. They do not establish an exact match to the ten-seat buyer.

## Controlled regression results

The [fixed benchmark](../benchmarks/efficiency.py) sends scripted model calls through the Deep graph and intercepts Exa at the HTTP boundary. It holds Asana, Trello, Wrike and Smartsheet constant. Two independent synthetic publishers cover each rival. The fixture includes split price cards, explicit buyer language and a synthetic amount available only in page text. It exercises behavior on constructed examples and cannot validate Smartsheet’s real price.

| Fixed evidence | V1.13.0 | V1.13.1 |
|---|---:|---:|
| Mocked discovery / company / follow-up requests | 2 / 12 / 4 | 1 / 12 / 1 |
| Total requests | 18 | 14 |
| Verified fields | 16/20 | 20/20 |
| Resolved follow-ups | 0/4 | 1/1 |
| Trajectory checks | 13/13 | 13/13 |
| New regression methods passed | 7/24 | 24/24 |

The same 24 test methods ran against the original and updated code. One failed baseline method checks the previously absent contribution metric. The set tests both existing safeguards and new behavior. See the [commands and breakdown](../docs/evaluation-pipeline.md#search-efficiency). Six separate labeled trajectory replays retained 90.7% precision and 100% recall per mode. The eight synthetic ranking pairs passed in both orders. These exercises share developer labels.

## Reading the measurements

The five fields are verified pricing, features, positioning, recent news and supported Gantt charts. Coverage does not establish comparable prices or full suitability. A repeated URL can carry a different passage. Contribution uses the same passage identity as retention and credits the earliest lookup in trace order for that company and topic. The archived scores were recomputed with this rule and checked against the original retention and trajectory results. No historical trace was rewritten.

The [portable record](asana-exa-efficiency-2026-12-26.json) contains all worker scores, per-query counts, check details and receipt totals. Raw traces and briefings stay in the private archive. A single run per version cannot separate query design, changing search rankings, model wording or latency. No independent relevance labels, new human ratings or LLM judge scores were collected for these live runs.
