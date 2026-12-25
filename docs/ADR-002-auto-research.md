# ADR 002 · Auto research depth and spending controls

**Project** MarketLens V1.1  
**Decision date** 24 December 2026  
**Status** Accepted · Implementation in progress

## Decision

Make **Auto** the default for new research. LangGraph chooses the least expensive path that can address the buyer’s question, subject to the user’s spending ceiling. Routing uses local rules and costs no model calls. This extends [ADR 001](ADR-001-deep-agents-and-langgraph.md) while keeping verification, source ownership and completion under LangGraph control.

The user chooses a research objective, such as competitive landscape, product and pricing comparison, market entry, a strategic decision or market monitoring. The interface shows the permitted providers and maximum requests before submission. Enabling a model-assisted path permits the research scope and selected public evidence to be sent to OpenAI. A user must be able to keep Auto at zero model calls.

## Manual control and budget

| Choice | What it permits | Model ceiling per run |
|---|---|---:|
| Quick Scan | Tavily searches and local evidence extraction | 0 |
| Standard Research | Interpret collected passages with OpenAI and validate the selections | 5 |
| Deep Research | Delegate scoped investigation to Deep Agents | 36 |

Auto defaults to a **Standard Research ceiling** of five model calls. Select a Quick Scan ceiling to keep model use at zero, or explicitly allow a Deep Research ceiling for more complex work. Auto may finish below the ceiling. When Deep is warranted and permitted, Auto can go directly from the verified first pass to Deep without spending calls on Standard. A manual selection pins the requested path. An unavailable provider triggers a clear error or a disclosed partial result. A manual selection never silently upgrades to a more expensive path. Existing explicit mode identifiers remain supported.

All stages share one search budget. Up to two discovery searches and three per subject allow **14 basic searches** for a target and three competitors. Opting into a single follow-up for each affected subject raises the ceiling to **18**. A subject may use fewer searches. Deep Agents also has limits of 48 tool calls and six model turns per agent loop. Reserve attempts before dispatch, count failures and carry prior usage forward across every transition. For example, after four model calls a 36-call ceiling leaves at most 32. Request counts are operational limits. Actual provider charges depend on usage.

## Routing rules

1. **Collect evidence once.** Research the unranked target and up to three ranked rivals. Keep source IDs, excerpts, dates, verified claims and remaining budgets together. Preserve the three decision questions.
2. **Check what matters to the objective.** A missing news item may be central to market monitoring and incidental to a feature comparison. Distinguish a missing source from a passage that needs interpretation.
3. **Choose the next useful action.** Finish with Quick Scan when the evidence suffices. Choose Standard when relevant passages are present and model-assisted selection could help. Use Deep for a material unresolved question that scoped delegation can address. Skip unnecessary intermediate work.
4. **Respect the remaining allowance.** Reuse existing research. Ask only for unresolved evidence and authorize additional searches only within the enabled pass. If no extra search is permitted, preserve missing facts as gaps. Never restart a full research pass to escalate.
5. **Verify and explain.** Apply the same company, domain, passage, date, price and citation checks at every depth. Report the requested and executed depth, reasons, limits, usage, fallbacks and unresolved gaps in the interface and both exports. Preserve verified work on failure.

## Initial scoring hypothesis

| Supported signal | Points |
|---|---:|
| Unfamiliar or emerging market | 2 |
| Complex pricing or business model | 2 |
| Multiple buyer segments or markets | 2 |
| Material conflict or insufficient evidence | 3 |
| Strategic or high-impact decision | 3 |
| Detailed recommendation requested | 2 |

The proposed bands are 0–3 for Quick, 4–7 for Standard and 8–14 for Deep. Each signal counts once. These are provisional recommendations. Record which signals fired and what action could improve the result. Evidence sufficiency, a manual selection, provider availability and hard limits govern actual execution. A score alone never authorizes spending or establishes confidence in a claim.

## Examples and acceptance checks

| Scenario | Expected behavior |
|---|---|
| Clear head-to-head evidence for a landscape scan | Complete the brief without a model call. |
| Relevant competing plan terms are hard to interpret | Use existing passages for Standard within the ceiling. Verify the full conditions. |
| Market-entry decision with conflicting local fee schedules | If Deep and follow-up are permitted, investigate only the unresolved offer. Retain the prior shortlist and citations. |
| No official price source and no remaining search allowance | Flag the missing price. Withhold unsupported savings. |
| OpenAI quota exhausted during escalation | Keep verified findings and disclose the interruption. Never restart the paid workflow. |
| A user repeats or changes a request | Match the entire scope, objective, mode and budget before reuse. Honor explicit refresh and preserve offline examples. |

Validate with the same Asana, Shopify and Airbnb scenarios across modes. Check that cumulative limits hold under concurrency, manual choices stay pinned, citations resolve and exports match. Assess routing quality using evidence coverage, incorrect escalations, missed gaps, elapsed time and provider usage. Keep scripted tests separate from funded live measurements.

[Implementation notes](plan.md) · [Review and benchmark](review.md) · [Briefing template](briefing-template.md)
