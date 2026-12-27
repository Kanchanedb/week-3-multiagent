# The Gen Academy with Exa and Standard Research

27 December 2026 · Live verification and offline investigation

## Live result after the correction

**MarketLens produced a [partial briefing](gen-academy-exa-briefing-2026-12-27.md) for The Gen Academy.** The [company profile](https://linkedin.com/company/the-gen-academy) describes tailored AI training and workshops for teams. The same statement supports both the offering and its positioning. This is one self-reported source. The run did not verify a rival, an official site, a price or dated news.

The authorized test used the scope below with buyer and market blank, product follow-up off and a fresh cache on each attempt. Both attempts shared a hard limit of 15 Exa searches and two OpenRouter GPT-4.1 Mini requests. The second attempt had a separate guard for the remaining eight searches and one model request.

| Code tested | Outcome | Exa searches | OpenRouter calls | Exa estimate | OpenRouter reported | Total estimate |
|---|---|---:|---:|---:|---:|---:|
| Before correction | No briefing | 7 | 1 | $0.049 | $0.0027836 | $0.0517836 |
| With correction | Partial briefing | 7 | 1 | $0.049 | $0.0024500 | $0.0514500 |
| Combined | Within limits | 14 | 2 | $0.098 | $0.0052336 | $0.1032336 |

The model’s first discovery hint described expert-led AI sessions. The previous change required the literal category “AI training” in that hint, so neither live attempt triggered the additional profile lookup. Exa had already returned a complete matching sentence in the company identification search. The product search omitted it. The revised screening step passed just that sentence through the ordinary product and citation checks. This recovery requires the company page URL, title, named seller and offering to match. It gives no authority to infer rivals, the official domain or a price.

Auto finished at **Quick Scan** under the **Standard Research** ceiling. One model request helped discovery on each attempt. Event 5 in the successful run supplied the only cited passage. Eight trace checks passed, one was inapplicable and the completion check flagged the partial result.

**Controlled replay.** Replaying each set of screened responses and model proposals with the network blocked produced the same contrast. Both sets failed on the prior code. Both returned a partial briefing on the revised code with all seven original queries preserved. The local Streamlit reader displayed the citation, the developer diagnostics showed the self-report warning and returning to the reader preserved the export. All 731 offline tests passed.

[Run records and usage](gen-academy-exa-verification-2026-12-27.json) · [Briefing data](gen-academy-exa-briefing-2026-12-27.json) · [Profile screening](../marketlens/target.py) · [Regression tests](../tests/test_auto_discovery.py)


## Why the original reported run stopped

The submitted scope used **The Gen Academy**, **AI training**, **Auto**, **Maximum allowed depth of Standard Research**, **Exa** with a 15-search limit and **GPT-4.1 Mini** via OpenRouter.

The reported error tells us that discovery returned results, but the comparison check found no passage identifying both the target and a comparison. The model found no additional supported names. The official website remained unconfirmed, so MarketLens skipped pricing. No cited evidence survived for the company or its competitors. A briefing about the company alone would have been possible with verified evidence.

Standard Research permits the initial discovery model. The additional specialist pass requires permission for Deep Research and enough remaining searches. The 15-search limit alone cannot authorize that pass. The [earlier live verification](auto-discovery-1.14.1.md) used Tavily with Deep Research enabled and a different category.

## Earlier change tested offline

When an independent publisher describes the requested offering, the company website is unconfirmed and no direct comparison appears, discovery can use one of two remaining exploration slots to look for an independent company profile. This replaces a similar competitor query. The second slot remains available for competitors. The verification rules for company identity, prices and competitors stay in place. If evidence is still insufficient, the message explains how to refine the scope or allow a deeper retry.

## Offline evidence

The test supplied a synthetic description of the training business during discovery. The product lookup returned nothing. Only the company profile query could find a separate publisher confirming the offering. Both the original and revised workflows used the same simulated providers and limits.

| Simulated case | Search attempts | Model calls | Observed outcome |
|---|---:|---:|---|
| Original workflow | 7 | 1 | Two similar competitor queries. Reproduced the reported error. |
| Revised workflow with independent support | 7 | 1 | Partial briefing citing both publishers, zero verified rivals and no price. |
| Revised workflow with a missing, copied or unrelated description | 7 | 1 | No briefing. The error identifies the Standard limit and explains how to adjust the scope. |

A separate Streamlit form check exercised the same settings with simulated HTTP replies from Exa and OpenRouter. The supported case displayed the partial briefing. The missing-source case displayed the revised message. No test delegated to Deep Research under the Standard limit. The smaller-budget regression also preserves the last comparison lookup.

The original user-reported Exa excerpts and actual request count were unavailable for this offline investigation. This test demonstrates a recoverable scenario. It cannot establish whether the original search included a usable company description or whether a live retry would yield a briefing. The offline tests incurred no charges. The subsequent live attempts are recorded above.

[Workflow tests](../tests/test_auto_discovery.py) · [Evidence safeguards](../tests/test_scoped_offering.py) · [Discovery logic](../marketlens/intelligence.py) · [Depth limits and verification](../marketlens/workflow.py)

Run the offline checks from the project root.

```sh
.venv/bin/python -B -m unittest tests.test_auto_discovery tests.test_scoped_offering
```
