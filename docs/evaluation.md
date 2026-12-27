# MarketLens V1.4.1 · Offline evaluation

The [evaluation pipeline](evaluation-pipeline.md) connects these offline answer checks with [trajectory and retrieval scoring](trajectory-evaluations.md), [user feedback and LLM judging](briefing-evaluations.md) and independent review. The [live Asana study](../reports/asana-exa-deep-2026-12-26.md) uses fresh Exa evidence outside this benchmark.

Open the [scorecard](../reports/index.html) locally or read the [results table](../reports/evaluation.md). Each case links to an Auto briefing. The [JSON ledger](../reports/evaluation.json) contains the input passages, per-product output, source IDs, decisions, expected fields and any failures for both routes.

## Release decision

The offline workflow is ready to demonstrate on these three cases. Use Auto for the first pass on this evidence. Running the scripted Deep Agents route on the same passages recovered no additional fields. Its 51 model calls are simulations across three cases. A different search corpus or a real model could change the result.

The evaluation involved zero provider requests. Live retrieval quality, model reasoning, invoices and production latency remain unmeasured. No independent human reviewer has certified the labels. These development cases cannot establish an accuracy rate for a new market.

## What changed

The curated Asana comparison separates analyst interpretation from vendor positioning. It limits annual comparisons to plans that explicitly support the requested capability. The shared verifier extracts a release's concrete change and preserves qualifiers such as early access and beta. It rejects generic release-note titles without a supported event. The English rules can miss differently phrased announcements.

Each synthetic discovery case now includes a fourth plausible substitute, an adjacent service and one geographically excluded option. The reference order prioritizes the required workflow, buyer segment and market in discovery excerpts. A new [regression suite](../tests/test_release_141.py) reverses page and mention order, swaps ranks, and substitutes headlines or truncated events. The labels are developer judgments. A reviewer may reasonably propose another ordering.

The [negative controls](../tests/test_evaluation.py) include headlines from guides, off-domain pages, future dates, wrong products on shared hosts, speculative copy, unrelated events, changed dates, extra claims, missing profiles and altered price evidence. A field should remain blank if the evidence is inadequate.

## Reading the scores

The [inputs and labels](../benchmarks/cases.py) are fixed before running the graph. The [architecture diagram](architecture.pdf) shows the four roles. The archive adapter exposes only matching evidence to the graph. It uses the same two discovery results for each route, then routes the product-specific pages by title. Both routes perform ranking, extraction, verification, comparison and reporting. Deep Agents uses the installed SDK and scripted decisions. The two runs per industry share data and must never be combined as independent observations.

| Measure | Unit and rule |
|---|---|
| Shortlist | Set of three expected names per case. Check the unranked target separately. A cited discovery passage must name each rival. Asana's archive supplies no reliable exact order. Its ranking is unscored. |
| Ranked positions | Compare each position against the synthetic order for Shopify and Airbnb, six slots in total. Report separately from set membership. |
| Events | Nine in-window developments require the full dated event sentence and correct source. A release-note title or fragment receives no credit. |
| Field precision | Correct claims divided by all returned claims in the 48 labelled slots per route. Each slot permits at most one claim. Extra copies count against precision. |
| Field recall | Correct claims divided by 38 fields with sufficient evidence. Each slot represents one price or fee, feature, positioning statement or news item. |
| Correct withholding | Blank fields divided by 10 slots without acceptable evidence. An absent product cannot earn credit. |
| Capability | All 12 products must match the expected status and exact cited evidence. A conflict requires both passages. Unverified requires no proof. |
| Decision checks | Summary and next action must name the supported rival and cite both product features. The cases prohibit annual totals, require both conflicting offer sources, and check currency and stay warnings. These checks do not judge the persuasive quality of prose. |

For each allowed field, the scorer matches the original title, URL, excerpt, date and type before checking the full passage against the labelled source. The fixtures label the first statement for price and feature and the second statement on applicable buyer pages for positioning. News requires an in-window publication date and the opening event sentence from the labelled passage. Event checks are a subset of the field scores. The metric measures extraction on supplied material, with no test of independent web coverage.

## Case review

| Case | Required interpretation | Remaining unknown |
|---|---|---|
| [Asana](../reports/asana.md) · curated | ClickUp is the only rival with explicit support for “Gantt charts” in these excerpts. All four dated updates qualify. | All four buyer-positioning fields stay empty. Confirm renewal price, plan eligibility and exact Gantt support before choosing. |
| [Shopify](../reports/shopify.md) · synthetic | Compare the supported challenger Wix without converting currencies. Withhold the conflicting BigCommerce prices and a blog-only WooCommerce offer. | Verify a canonical rate. A stale event, a future event and a missing buyer statement are excluded. |
| [Airbnb](../reports/airbnb.md) · synthetic | Compare Vrbo on workflow. Keep the Booking.com contradiction. Exclude undated news. | A percentage fee and nightly rates cannot establish total trip cost without identical booking terms. |

The invented e-commerce and travel data test the software only. They must never inform a vendor purchase. The archived Asana briefing is dated and should be rechecked before use.

## Reproduce and review

From a project with the locked environment installed, run the following local checks. No provider keys are required.

```sh
.venv/bin/python -m benchmarks.evaluate --check
.venv/bin/python -m unittest discover -s tests
```

The first command reruns six graph executions, exits nonzero on a mismatch and leaves existing reports alone. To inspect changes separately use `--out /tmp/marketlens-review` in place of `--check`. Regenerate the checked-in reports with `python -m benchmarks.evaluate` only after reviewing the differences. The separate `benchmarks.offline` tests simulated delays.

## Independent review

Use the [review workbook](../review/MarketLens-review.xlsx) before revealing the comparison reports. Follow the [human evaluation protocol](../reports/human-evaluation.md) for independent labels, subsequent scoring and adjudication. The 43 excerpts cover one dated archive and two simulated cases. Source paths identify the supplied text. Keep them offline. These examples were used during development.

## Run an unseen case offline

1. Ask an independent curator for new saved evidence and a buyer request. Use [the Asana input](../review/asana.json) as a structural example. Replace all evidence and the request. Record provenance, a fixed as-of date, unique source IDs, two discovery pages, and any pricing, features and news pages. For product pages, prefix titles with the exact company name followed by ` · `. Retain dates and original passages. Use `max_depth` of `tavily` and `follow_up` of `false`.
2. Keep expected answers, ranks, acceptable ties and exclusions separate. Have the reviewer record them before anyone examines the resulting briefing. Freeze the input, answers and code version. Keep the case outside the development suite.
3. With the locked environment installed, run the command below from the project directory. The runner provides a closed archive to Auto, limits it to Quick Scan and rejects model use. It writes only the requested JSON output. Choose an unused filename.

```sh
.venv/bin/python -m benchmarks.review /path/to/unseen.json > /path/to/unseen-result.json
```

4. Have a reviewer score the JSON against the frozen answers using the same rubric and document disagreements. Preserve the first score even if you later revise the software. If used to tune a future release, retire that case from unseen evaluation.

No independent holdout result is included in V1.4.1. These checks cannot establish the quality of fresh retrieval or actual OpenAI behavior.
