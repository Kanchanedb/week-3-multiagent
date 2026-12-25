# Independent human evaluation · MarketLens V1.4.1

**Pending.** No independent reviews have been received. No human score, agreement rate or sign-off is available. The automated results are development checks. The three cases below were used during development and are unsuitable as unseen validation cases.

| Case | Evidence supplied | Reviews received | Weighted rating | Supported claims | Critical findings | Decision |
|---|---|---:|---|---|---|---|
| Asana | 14 archived excerpts | 0 | Pending | Pending | Unassessed | Pending |
| Shopify | 15 synthetic excerpts | 0 | Pending | Pending | Unassessed | Pending |
| Airbnb | 14 synthetic excerpts | 0 | Pending | Pending | Unassessed | Pending |

## How to run the review without API costs

1. **Choose a reviewer.** Ask a product manager, analyst or buyer who did not build MarketLens, write the labels or see the results. Record any prior exposure. Give each reviewer a separate copy of the [blank workbook](../review/MarketLens-review.xlsx) **alone**. The ZIP, demo, source code and generated reports disclose the answers. Budget roughly an hour for a first pass.
2. **Collect independent answers first.** Use only the 43 saved excerpts on **Evidence**. Paths identify sources. Keep the review offline and leave the URLs unopened. In **Review**, enter a reviewer code, date, the three most relevant substitutes, reasons, any tie, an exclusion and a proposed test. Prioritize the required use case, buyer fit and regional availability. Do not infer a strict rank if evidence is tied.
3. **Record the evidence.** Fill **Findings** for the baseline and three choices per case. Use the yellow cells. Cite the case and evidence ID, such as `Asana E01`. Record prices with plan, unit, market, billing and renewal conditions. Distinguish a stated buyer audience from an inference. Record dates, the actual change and restrictions such as beta access. For the required capability choose supported, unsupported, conflicting or unverified. Cite both sides of a conflict. A missing statement is not a denial. Explain rejected sources and any missing product pages.
4. **Freeze before revealing the reports.** Return a dated copy with **Scores** blank. Keep it unchanged. Then disclose only the three Auto reports for [Asana](asana.md), [Shopify](shopify.md) and [Airbnb](airbnb.md). Each report's evidence register maps local citations to workbook IDs. The same ID can refer to different excerpts across cases.
5. **Score a second copy.** Compare the reports with the first answers and the cited passages. Enter all seven ratings in **Scores**, claim counts and a critical issue decision. Record disputed wording, missing evidence and proposed corrections separately. Preserve the original judgment if an adjudicator changes the conclusion. A second independent reviewer can repeat the process before comparing notes.
6. **Close the record.** Retain the frozen answers, scored workbook, reviewer code, review date, version, disagreements and decision for each case. Replace the pending entries above only with actual submitted results. Record ties separately from ranking errors. Report the number of reviewers and publish only de-identified results with permission.

## Scoring guide

| Criterion | Weight | What to inspect |
|---|---:|---|
| Competitor relevance | 20% | Do the selected alternatives compete for this buyer? Is their order justified? |
| Price accuracy | 20% | Are amounts, units, currency, discounts and billing supported and comparable? |
| Feature accuracy | 15% | Does the plan support the requirement? Are contradictions visible? |
| Positioning | 10% | Does the vendor identify its audience? Are interpretations labelled? |
| Recent developments | 10% | Does the excerpt describe a concrete change within the requested dates? |
| Citation reliability | 15% | Does each reference support the correct product, scope and wording? |
| Actionability | 10% | Could a buyer run the proposed test and tell what would change the decision? |

Rate each criterion from 1 to 5. Use 1 for incorrect, 2 for material gaps, 3 for partial coverage, 4 for small omissions and 5 for full support. Give credit for justified withholding. Count each distinct factual assertion once. Split compound assertions into separately checkable facts. Exclude proposals and clearly marked interpretations from the factual denominator. Unsupported assertions remain in the denominator. Missing claims affect completeness ratings.

The workbook divides the weighted rating by five and divides supported claims by checked claims. Until inputs are valid, percentages display **n.a.** and assessment remains **Pending**. Proposed thresholds per case are at least 85% weighted, 95% factual support, actionability of at least 4/5 and no critical issue. An invented price, false capability, misleading total or invalid citation triggers **Review** regardless of score. These are proposed decision rules, not empirical accuracy estimates.

## Unseen evidence

For a stronger test, have someone outside development supply new saved discovery, pricing, feature and news passages, including difficult exclusions and gaps. Label each case before sharing its results. Keep it out of development fixtures. The [offline packet instructions](../docs/evaluation.md#run-an-unseen-case-offline) show how to process a local case without provider access. A new case tests reasoning over supplied evidence. It cannot measure the freshness of a search provider.
