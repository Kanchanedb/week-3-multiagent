# Auto escalation for The Gen Academy

27 December 2026 · MarketLens 1.14.1 · Live and offline verification

**Auto delegated competitor discovery to Deep Research when the first pass returned zero competitors.** The final score was still 3/14. The score describes the evidence for a comparison. The executed mode records the work performed, including discovery.

## Live verification

The live run used **Auto** with **Maximum allowed depth** set to **Deep Research**. The company was The Gen Academy and the category was “AI or Agentic trainings”. The competitive landscape request left buyer and market blank and product follow-up off. Tavily handled searches and OpenRouter served GPT-4.1 Mini.

| Stage | Observed in the [live trace extract](auto-discovery-live-1.14.1.json) |
|---|---|
| Initial discovery, event 2 | Zero verified competitors. There were 18 searches remaining and five required for the retry and product reservations. |
| Delegation, events 11–16 | The supervisor assigned the competitor discovery specialist once. It took two supervisor turns and one worker turn. |
| Searches, events 17–20 | The specialist completed two uncached Tavily searches for the offering and competing providers. Each returned ten results. The assignment retained 15 distinct sources. |
| Decision, event 27 | The score suggested Quick Scan. The workflow recorded Deep Research as the executed mode. |
| Final result | Partial. Eleven checks passed. The sole warning was incomplete coverage. |

**Why the shortlist remained empty.** Only one of 45 discovery results mentioned both the target and a comparison. No rival had a matching use case supported by a direct comparison or two independent sites. The official site could not be corroborated. The run bypassed price lookup and left unsupported comparisons out of the report.

**Usage.** The run took 14.2 seconds, with 10 of 25 searches, four of 36 model requests and four of 48 tool calls. Tavily reported ten credits. OpenRouter reported USD 0.0041784 for all four model requests. The Tavily dollar rate was unavailable, so the combined dollar cost is unknown.

## Offline scope and evidence

The original report showed Auto with a Deep Research limit, eight Tavily searches, one OpenRouter request and no verified competitors. The offline comparison used the same company, product category (“AI or Agentic trainings”), competitive landscape objective, empty buyer and market fields, and the 25-search limit. The optional product follow-up was off.

Both versions ran the same synthetic search fixture. It supplies the target’s training description and no comparison pages. The Deep Agents SDK ran with a scripted model. The form test also exercised the OpenRouter client for GPT-4.1 Mini with simulated provider replies. There were no billable requests or live measurements. The fixtures test the routing rule and citation checks. They cannot establish which competitors a current web search would find.

## Offline results

| Offline case | Search limit | Searches remaining at decision | Executed | Searches used | Model calls | Discovery delegations |
|---|---:|---:|---|---:|---:|---:|
| Prior implementation | 25 | — | Quick Scan | 8 | 1 | 0 |
| Empty shortlist | 25 | 18 | Deep Research | 10 | 4 | 1 |
| Exactly enough budget | 12 | 5 | Deep Research | 10 | 4 | 1 |
| One search short | 11 | 4 | Quick Scan | 8 | 1 | 0 |

The target product search had already run, leaving three slots to reserve for possible competitors. The specialist could use two further searches. These five slots explain the boundary. When the target product search is still pending, the threshold is six. Unused reservations remain in the shared budget.

The empty case stayed partial and retained the original source. A separate synthetic fixture supplied a comparison during the second pass. The workflow cited it, assigned the newly identified rival one product lookup and reused the target lookup. Other checks covered lower ceilings, an existing shortlist, an unavailable planner, unsuccessful delegated searches, missing evidence and an enabled product follow-up after a failed delegation.

## Reproduce offline

Run from the project root.

```sh
.venv/bin/python -B -m unittest -v tests.test_auto_discovery tests.test_openrouter.RouterTests.test_academy_form_delegates_empty_discovery_with_one_shared_budget
```

See the [workflow tests](../tests/test_auto_discovery.py), [Streamlit and transport test](../tests/test_openrouter.py) and [routing implementation](../marketlens/workflow.py).
