# MarketLens | Week 4 evaluation

[Open the interactive comparison locally](index.html) · [Review workbook](MarketLens-Week-4.xlsx) · [Executed notebook](../../notebooks/week4.ipynb) · [Narrated walkthrough](MarketLens-Week-4.mp4) · [Recording script](walkthrough.md)

**When should a competitor research agent keep looking?** On the same 30 offline requests, MarketLens v1.13.1 met 18 reference outcomes and v1.16.0 met 30. The newer version used 35 more simulated searches and nine more scripted model calls. One passing case lost its only product claim.

The regression study is complete. **Human label review remains open.** The examples come from development material, including failures that motivated the changes. These scores describe this test set. They do not estimate accuracy on unfamiliar companies.

## Evaluation design

We measured research outcomes, source matching, retry decisions, latency and search usage for MarketLens Auto on 30 labeled cases. The automated checks use frozen inputs and reference behaviors. A buyer should be able to identify relevant competitors, distinguish partial evidence from verified comparisons and see when the search budget rules out another attempt.

The [dataset v1.0.0](../../benchmarks/week4/cases.json) contains 15 typical requests, 9 edge cases, 4 known failures and 2 adversarial inputs. Each case has an ID, origin, public scope, search limit, provider or archive, evidence, expected output and explanation. Some requests deliberately differ only in budget or available evidence. The distribution is by scenario, not by distinct company.

- **Evidence.** W4-01 uses the curated Asana archive. W4-02 and W4-03 use the existing synthetic Shopify and Airbnb archives. The other 27 use synthetic or adapted test responses. Fixtures describing a named company are not market findings. Archived evidence and labels have their own fingerprints.
- **Execution.** Both releases run the real research graph in isolated Python processes. The runner extracts source from Git, supplies archived results or intercepts provider lookups, scripts the planner and specialist replies, and blocks network connections. All 60 runs use the same evaluator. There were no paid requests.
- **Decision rule.** A pass requires the expected outcome, competitors, linked evidence, scope, search limit and retry behavior. Optional checks cover category, price withholding, relationship, forbidden text and the reason for stopping. The three original archives also use the [existing detailed evaluator](../../benchmarks/evaluate.py). Ranking is checked only where ordered reference labels exist.
- **Unit of analysis.** A complete briefing, a partial briefing or an appropriate decision to stop can each pass. A workflow trace marked failed can represent the correct decision to withhold a report. Unrelated exceptions stop the experiment.

## Results

![Offline case comparison and failure groups](overview.png)

| Measure | Target | v1.13.1 | v1.16.0 | Change |
|---|---:|---:|---:|---:|
| Cases meeting reference behavior | ≥85% | 18/30 | 30/30 | +40 percentage points |
| Extracted claim and citation pairs matching the source text | ≥95% | 68/68 | 77/77 | 0 points, 9 more matches |
| Correct retry decisions | 100% | 27/30 | 30/30 | +10 percentage points |
| Required retries actually made | Diagnostic | 0/3 | 3/3 | +3 retries |
| Replay latency, inclusive p95 | Descriptive | 31.32 ms | 40.32 ms | +9.00 ms |
| Simulated searches per case | Descriptive | 7.23 | 8.40 | +1.17 |
| Total simulated searches | Per-case limits | 217 | 252 | +35 |
| Scripted model calls | Descriptive | 7 | 16 | +9 |

The 12 recovered cases include six typical requests, two edge cases and all four known failures. Both adversarial cases passed in both versions. All 18 previous passes remained passes. Of the 30 newer outcomes, 20 were briefings, 7 were partial and 3 correctly stopped. The three archived cases account for 42 lookups in each version.

**Live targets remain open.** The proposed limits are 120 seconds at p95 and $0.15 per attempted live run on average. The local experiment measures neither. For context, the [earlier live Asana study](../asana-exa-rerun-2026-12-26.md#every-live-attempt) reported four receipts totaling $0.4070184, or $0.10175 per receipted run. One failed start lacked a receipt. These runs covered one scope and different releases. Missing charges are unknown.

## Where the 12 baseline failures came from

Each failing case counts once, under its first unmet check. See [all discrepancies](results.json) for overlapping issues. Search and model counts show the work spent on each group. No dollar rate was assigned to a simulated call.

| Primary cause and example traces | Cases | Share of failures | Searches before → after | Model calls before → after |
|---|---:|---:|---:|---:|
| Missing or overly broad company category · W4-04 [before](traces/W4-04-baseline.json) / [after](traces/W4-04-improved.json) | 7 | 58.3% | 36 → 56 | 0 → 0 |
| Missed specialist retry · W4-26 [before](traces/W4-26-baseline.json) / [after](traces/W4-26-improved.json) | 3 | 25.0% | 21 → 32 | 3 → 12 |
| Available evidence omitted · W4-27 [before](traces/W4-27-baseline.json) / [after](traces/W4-27-improved.json) | 2 | 16.7% | 13 → 15 | 1 → 1 |

### Four implemented changes and their effects

These were existing fixes. The hypotheses below explain what each change was intended to improve. We compared complete releases retrospectively. Individual effects are grouped by case, so the table cannot isolate the effect of a single code change.

| Intervention | Expected effect | Observed outcome |
|---|---|---|
| Read the target product page before finalizing an uncertain category | Recover a more precise offering before ranking | W4-04 through W4-09 and W4-28 went from 0/7 to 7/7. Windglass resolved to industrial heat pumps. |
| Allow one specialist pass when the shortlist is empty and depth and budget permit | Recover missed retries without overrunning limits | W4-23, W4-25 and W4-26 went from 0/3 to 3/3. Only W4-26 supplied a supported rival. |
| Check independent supplier descriptions for potential peers | Keep a plausible alternative with the right qualification | [W4-20](traces/W4-20-improved.json) went from no rival to Northbay labeled potential. Copied supplier text still failed to qualify in W4-21. |
| Reuse a matching company description after an empty product lookup | Support a partial report while withholding unsupported prices and rivals | W4-27 went from no briefing to a partial briefing with one matched statement. W4-24 still correctly stopped on an incomplete statement. |

**Budget boundary.** In [W4-22](traces/W4-22-improved.json) and [W4-23](traces/W4-23-improved.json), discovery began with the same target and evidence. Four remaining searches fell below the five needed for a retry and reserved product lookups. At exactly five, Auto delegated. The Standard ceiling in W4-27 prevented a Deep retry despite spare budget.

![Side-by-side local timeline for W4-26](trace-comparison.png)

![Comparison of two local specialist traces](../../notebooks/images/week4-retry.png)

![Comparison of target profile recovery](../../notebooks/images/week4-recovery.png)

## What the pass rate missed

[W4-19 before](traces/W4-19-baseline.json) and [after](traces/W4-19-improved.json) both preserved the submitted company, German market and rival AltaWorks. The product passage reached analysis in event 14 in both versions. In the newer version it disappeared from the verified output. The reference asked for the shortlist and scope, so this loss did not change the pass label.

The citation score checks each distinct company, extracted product claim and source ID against both the cited excerpt and a frozen passage at that URL. It normalizes whitespace, case and trailing periods. It excludes strategic recommendations. Five of the 27 returned reports had zero scored product claims (W4-13, W4-14, W4-16, W4-18 and W4-19). They add no credit or penalty to that percentage. A literal match does not establish completeness or accuracy of interpretation.

**Next experiment.** Have a reviewer label which useful claims should survive, starting with the missing Windglass statement. Check whether the legal suffix should affect source attribution. Add coverage recall in a new dataset version, keep this benchmark fixed and test the change against previously unseen requests.

**Monitoring.** Link local scores to version, case ID and trace ID. Investigate any unauthorized retry or budget overrun immediately. Review weekly samples when outcome accuracy falls below 85% or source matching below 95%. For live traffic, track p95 latency and cost per attempted run separately, flag unavailable receipts and examine the highest-cost traces before changing limits.

## How to review or reproduce

1. Open the [workbook](MarketLens-Week-4.xlsx). On **Review**, follow the column B links to each evidence packet and judge the reference before looking at actual outputs. Record the decision, initials and any correction in columns F–H. Preserve the original dataset if a reviewer changes a reference. Version the correction and rerun both releases before reporting revised scores.
2. Open [index.html](index.html) locally for the dashboard. Choose **Recovered** under **Case results** or compare the local events and quotations for any case. Each run has a full JSON record in [traces](traces/). The [executed notebook](../../notebooks/week4.ipynb) recomputes the comparison from [saved results](results.json).
3. With the project dependencies installed and the full Git history available, run the commands below. A new run writes to `dist/week4/` so the published comparison and review workbook stay intact. Wall-clock time and event ordering can vary. The [summary](summary.json) and raw records remain readable without a checkout.

~~~sh
python -m benchmarks.week4
python -m unittest tests.test_week4 -v
~~~

The [runner](../../benchmarks/week4/__main__.py) pins [75ae658](https://github.com/Kanchanedb/week-3-multiagent/commit/75ae658cff43d1922d3de9f34bdb069b38952592) and [fc66274](https://github.com/Kanchanedb/week-3-multiagent/commit/fc66274491ef0d9142c991db9c4bd0fa90dfd6db). The saved case file has SHA-256 `2e2c646daeb27c09e51fdd7e9069725038772a81368b50d89bb87c296b6aaec8`. Each trace records the case ID, release, expected and observed behavior, discrepancies, usage, timing and evidence checks.
