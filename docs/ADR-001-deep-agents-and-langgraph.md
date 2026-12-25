# ADR 001 · Deep Agents for research, LangGraph for control

**Project** MarketLens V1  
**Decision date** 24 December 2026  
**Status** Accepted · Implemented and verified offline · Funded validation pending

## Decision

Add an opt-in autonomous research mode using the LangChain Deep Agents SDK. A research supervisor plans the investigation and delegates to three specialists. LangGraph owns the run from request to export. It decides which evidence can enter the briefing, how much work is allowed and when the run ends.

Keep the saved examples, Tavily-only workflow and existing model-assisted analysis available. Opening a saved briefing or downloading a report must make no provider calls.

## Why this split matters

A fixed search sequence works well when the first results contain the right facts. It struggles when a vendor advertises a discounted price, omits the renewal term or places a required feature on another plan. The research supervisor can choose which question to investigate next. The application must still enforce a predictable budget and apply the same evidence rules to every company.

For example, if a vendor lists a promotional seat price, the researcher can look for renewal terms on the vendor’s plan page. If those terms remain unclear, MarketLens should show the offer and flag the missing renewal price. It should withhold any conclusion about long-term savings.

## Responsibilities

| Component | Decision it owns | Output |
|---|---|---|
| LangGraph control layer | Which stage may run, which jobs can proceed in parallel, whether a follow-up is allowed and when to stop | Typed run state, progress, verified findings and a final briefing |
| Deep Agents supervisor | Which questions matter, how to delegate them and which unresolved issue merits attention | Scoped plans and specialist assignments within each graph stage |
| Discovery specialist | Which direct substitutes fit the buyer’s task, audience and market | Comparison pages for deterministic ranking and shortlist selection |
| Research specialist | Which Tavily web or news queries and primary sources can resolve each question | Company-specific evidence with source IDs, URLs, excerpts and dates |
| Analysis specialist | How the offers compare and what could change the decision | A proposed challenger and checked evidence IDs for the briefing renderer |

The supervisor and three specialists are the four research roles. Verification is a deterministic LangGraph stage. LangChain connects the model to scoped tools and structured responses. Pydantic validates the data passed between stages. Streamlit presents progress and the same findings exported to Markdown and JSON.

## Run and verification

```mermaid
flowchart TD
    A[Streamlit request] --> B[LangGraph sets scope and limits]
    B --> C[Deep Agents supervisor plans and delegates]
    C --> D[Discovery ranks up to three rivals]
    D --> E[Research target and rivals in parallel]
    E --> F{Material gap and optional pass enabled?}
    F -->|Yes, within budget| H[At most one further search per affected subject]
    H --> G[LangGraph verifies passages, dates and domains]
    F -->|No| G
    G --> K[Comparison specialist proposes evidence IDs if supported]
    K --> I[Validate the selection and compile the findings and gaps]
    I --> J[Streamlit, Markdown and JSON]
```

- **Baseline.** Research the target separately using the same evidence rules as its rivals. It never occupies a ranked slot. Return fewer than three rivals if the evidence is insufficient.
- **Provenance.** Match each factual claim to the correct company, source and supporting passage. Require vendor pricing or fee pages for price claims and a publication date inside the selected window for news. Label inferences, assumptions and unresolved gaps.
- **Comparability.** Check capabilities, currency, market, quantity, unit, billing cadence and promotional terms before comparing costs. Show the inputs to derived totals.
- **Limits.** Share one search budget across all delegates. Reserve calls before network access, including failed attempts. Preserve the V1 ceilings of 14 searches by default and 18 with one optional follow-up pass. Revisit only affected subjects. Expose and enforce separate model-call and iteration limits before a run starts.
- **Isolation.** Keep working notes private to the run. Give agents only the research tools they need. Keep credentials, host files and shell access outside their reach. Treat web content as untrusted evidence.
- **Recovery.** If a provider fails or the budget is exhausted, preserve verified findings, identify missing evidence and disclose any fallback. Never present a saved example as fresh research.

## Three questions every briefing must answer

1. **Who are we really competing against?** Explain the shortlist in terms of the buyer’s task and the evidence for substitution. Search frequency alone cannot establish competitive strength.
2. **Why would customers choose them over us?** Show a credible advantage and limitation for each rival against the target. Identify any missing comparison data.
3. **What is changing, and what should we do about it?** Connect dated developments to an action, the strongest counterargument and an observable result that would change the recommendation.

## Alternatives and trade-offs

| Option | Advantage | Reason for the decision |
|---|---|---|
| Fixed LangGraph workflow alone | Predictable cost and easy replay | Retain for routine research. Its predefined searches limit investigation of unexpected gaps. |
| Deep Agents alone | Flexible planning and delegation | MarketLens needs independent controls for evidence acceptance, shared budgets and completion. |
| Hybrid approach · selected | Adaptive investigation with enforceable limits | Extra model calls, latency and integration complexity justify a separate opt-in mode and regression tests. |

## Acceptance criteria

The [implementation notes](plan.md) distinguish scripted tests, saved Tavily evidence and live validation.

- [x] Exercise the actual Deep Agents SDK with scripted model and tool responses. Observe delegation, tool use and a targeted follow-up.
- [x] Prove concurrent workers cannot exceed search, model-call or iteration limits. Test provider failures and exhausted budgets.
- [x] Reject cross-company citations, unsupported prices, incompatible costs and stale news. Preserve partial results and explain gaps.
- [x] Verify the unranked target, up to three rivals and all three questions across Streamlit, Markdown and JSON.
- [x] Retest saved examples and existing research modes across the Asana, Shopify and Airbnb scenarios. Identify which inputs are simulated.
- [ ] Validate a funded live run separately. Compare its citations, recommendations, call counts and elapsed time with the existing workflow.

## Related project documents

[Implementation and validation notes](plan.md) · [Briefing template](briefing-template.md) · [Setup guide](setup.md)
