# Auto escalation for The Gen Academy

27 December 2026 · MarketLens 1.14.1 · Offline verification

**Auto delegated competitor discovery to Deep Research when the first pass returned zero competitors.** The final score was still 3/14. The score describes the evidence for a comparison. The executed mode records the work performed, including discovery.

## Scope and evidence

The original report showed Auto with a Deep Research limit, eight Tavily searches, one OpenRouter request and no verified competitors. The offline comparison used the same company, product category (“AI or Agentic trainings”), competitive landscape objective, empty buyer and market fields, and the 25-search limit. The optional product follow-up was off.

Both versions ran the same synthetic search fixture. It supplies the target’s training description and no comparison pages. The Deep Agents SDK ran with a scripted model. The form test also exercised the OpenRouter client for GPT-4.1 Mini with simulated provider replies. There were no billable requests or live measurements. The fixtures test the routing rule and citation checks. They cannot establish which competitors a current web search would find.

## Results

| Offline case | Search limit | Searches remaining at decision | Executed | Searches used | Model calls | Discovery delegations |
|---|---:|---:|---|---:|---:|---:|
| Prior implementation | 25 | — | Quick Scan | 8 | 1 | 0 |
| Empty shortlist | 25 | 18 | Deep Research | 10 | 4 | 1 |
| Exactly enough budget | 12 | 5 | Deep Research | 10 | 4 | 1 |
| One search short | 11 | 4 | Quick Scan | 8 | 1 | 0 |

The target product search had already run, leaving three slots to reserve for possible competitors. The specialist could use two further searches. These five slots explain the boundary. When the target product search is still pending, the threshold is six. Unused reservations remain in the shared budget.

The empty case stayed partial and retained the original source. A separate synthetic fixture supplied a comparison during the second pass. The workflow cited it, assigned the newly identified rival one product lookup and reused the target lookup. Other checks covered lower ceilings, an existing shortlist, an unavailable planner, unsuccessful delegated searches, missing evidence and an enabled product follow-up after a failed delegation.

## Standard Research checks

The offline Exa tests use the AI training category with a 15-search ceiling. When a publisher names the requested offering, one available lookup checks for an independent account while preserving a search for competitors. If discovery and product research leave the company without evidence, the app can check a complete sentence from its own LinkedIn organization page. The page title, company URL, seller and requested offering must match. The partial briefing labels that evidence as self-reported. It gives no authority to add a rival or verify pricing.

## Reproduce offline

Run from the project root.

```sh
.venv/bin/python -B -m unittest -v tests.test_auto_discovery tests.test_openrouter.RouterTests.test_academy_form_delegates_empty_discovery_with_one_shared_budget
```

See the [workflow tests](../tests/test_auto_discovery.py), [Streamlit and transport test](../tests/test_openrouter.py) and [routing implementation](../marketlens/workflow.py).
