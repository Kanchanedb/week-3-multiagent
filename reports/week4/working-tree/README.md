# MarketLens Week 4 evaluation

The **Week 4 improvements** ([`fe89af9`](https://github.com/Kanchanedb/week-3-multiagent/commit/fe89af97df233ef30ca312de3789de1d8dd5ed07)) raised the pass rate from **8/30 (26.7%)** on the v1.16.0 baseline ([`fc66274`](https://github.com/Kanchanedb/week-3-multiagent/commit/fc66274491ef0d9142c991db9c4bd0fa90dfd6db)) to **29/30 (96.7%)**. That’s a gain of **70 percentage points**, with 21 cases recovered and no regressions.

Both builds ran offline against the same 30 reviewed requests, saved or synthetic evidence, and original limits. The worker blocked network connections. Counts include simulated calls.

| Measure | Target | Baseline (v1.16.0) | Improved (Week 4) | Result |
|---|---:|---:|---:|---|
| Research correctness | ≥ 85% | 8/30 (26.7%) | 29/30 (96.7%) | Pass |
| Citation accuracy | ≥ 95% | 171/172 (99.4%) | 173/173 (100.0%) | Pass |
| Correct agent escalation | = 100% | 30/30 (100.0%) | 30/30 (100.0%) | Pass |
| P95 latency | ≤ 120 s | Unmeasured | Unmeasured | Unmeasured |
| Average live research cost | ≤ $0.15 | Unmeasured | Unmeasured | Unmeasured |

Required Deep Research retries succeeded in 3/3 cases before and 3/3 after. Simulated searches went from 252 to 252 and model calls from 16 to 16.

Citation accuracy uses the frozen evaluator’s claim and source pairs. It does not independently grade the new comparison commentary. Its source links are validated when each briefing is built. Replay timings do not measure live P95 latency. Live research costs remain unmeasured.

## Remaining failures

- **[W4-03 · Airbnb](traces/W4-03-improved.json)** — Attempt targeted cancellation verification after finding conflicting claims when budget permits. Used 14/15 searches. Product follow-ups were disabled.
  The archived request disables additional product searches. Booking.com has conflicting cancellation-filter claims, Agoda is unverified and only Vrbo qualifies. The unused search does not authorize a retry. The separate permission test exercises the enabled path outside this score.

## Scenario breakdown

| Scenario | Before | After |
|---|---:|---:|
| Happy | 0/15 | 14/15 |
| Edge | 5/9 | 9/9 |
| Known Failure | 3/4 | 4/4 |
| Adversarial | 0/2 | 2/2 |

## All 30 cases

Select a verdict to inspect its trace, findings and scoring checks.

| Case | Company | Before | After | Original failure or remaining issue |
|---|---|---|---|---|
| W4-01 | Asana | [Fail](traces/W4-01-baseline.json) | [Pass](traces/W4-01-improved.json) | Recognize general Gantt support for Wrike · Recognize general Gantt support for monday.com |
| W4-02 | Shopify | [Fail](traces/W4-02-baseline.json) | [Pass](traces/W4-02-improved.json) | Show a distinct qualified shortlist naming Wix |
| W4-03 | Airbnb | [Fail](traces/W4-03-baseline.json) | [Fail](traces/W4-03-improved.json) | Attempt targeted cancellation verification after finding conflicting claims when budget permits |
| W4-04 | Windglass | [Fail](traces/W4-04-baseline.json) | [Pass](traces/W4-04-improved.json) | Explicitly show factories as the inferred customer group |
| W4-05 | Bloomvale | [Fail](traces/W4-05-baseline.json) | [Pass](traces/W4-05-improved.json) | Flag geographic overlap as unverified · Flag distribution coverage as unverified |
| W4-06 | Frosttrail | [Fail](traces/W4-06-baseline.json) | [Pass](traces/W4-06-improved.json) | Flag geographic coverage as unverified · Flag transport routes as unverified · Flag service capabilities as unverified |
| W4-07 | Chimehouse | [Fail](traces/W4-07-baseline.json) | [Pass](traces/W4-07-improved.json) | Wrong competitive relationship · Classify Soundpack as a potential competitor · Explain the distinction between supplying materials and installation |
| W4-08 | Nookwood | [Fail](traces/W4-08-baseline.json) | [Pass](traces/W4-08-improved.json) | Flag geographic coverage as unverified · Flag project capacity as unverified · Flag commercial specialization as unverified |
| W4-09 | Loombridge | [Fail](traces/W4-09-baseline.json) | [Pass](traces/W4-09-improved.json) | Flag training specialization as unverified · Flag delivery model as unverified · Flag geographic coverage as unverified |
| W4-10 | EDB | [Fail](traces/W4-10-baseline.json) | [Pass](traces/W4-10-improved.json) | Flag enterprise capabilities as unverified · Distinguish subscription cost from total ownership cost |
| W4-11 | Databricks | [Fail](traces/W4-11-baseline.json) | [Pass](traces/W4-11-improved.json) | Identify data warehousing as the common capability · Flag other platform capabilities as unverified |
| W4-12 | Celonis | [Fail](traces/W4-12-baseline.json) | [Pass](traces/W4-12-improved.json) | Explain the difference between process intelligence and process mining · Flag functional overlap as unverified |
| W4-13 | CrowdStrike | [Fail](traces/W4-13-baseline.json) | [Pass](traces/W4-13-improved.json) | Disclose that research is limited to endpoint protection · Propose cloud security for separate research |
| W4-14 | Genesys | [Fail](traces/W4-14-baseline.json) | [Pass](traces/W4-14-improved.json) | Retain AI-powered experience orchestration as vendor positioning |
| W4-15 | blitzy | [Fail](traces/W4-15-baseline.json) | [Pass](traces/W4-15-improved.json) | Explain how the three coding offerings differ · Flag end-to-end lifecycle coverage as unverified |
| W4-16 | Baker Hughes | [Pass](traces/W4-16-baseline.json) | [Pass](traces/W4-16-improved.json) | — |
| W4-17 | Windglass | [Fail](traces/W4-17-baseline.json) | [Pass](traces/W4-17-improved.json) | Present both company domains · Show the products and available geography · Offer an explicit company selection and a way to resume |
| W4-18 | Windglass | [Pass](traces/W4-18-baseline.json) | [Pass](traces/W4-18-improved.json) | — |
| W4-19 | Windglass, Inc. | [Fail](traces/W4-19-baseline.json) | [Pass](traces/W4-19-improved.json) | Missing expected source link · Include the complete, cited target product statement in the profile · Support each factual claim with the appropriate source |
| W4-20 | Alderbank | [Pass](traces/W4-20-baseline.json) | [Pass](traces/W4-20-improved.json) | — |
| W4-21 | Windglass | [Fail](traces/W4-21-baseline.json) | [Pass](traces/W4-21-improved.json) | Show Eastbend separately as an unverified lead · Explain why repeated supplier copy is a single source |
| W4-22 | The Gen Academy | [Pass](traces/W4-22-baseline.json) | [Pass](traces/W4-22-improved.json) | — |
| W4-23 | The Gen Academy | [Pass](traces/W4-23-baseline.json) | [Pass](traces/W4-23-improved.json) | — |
| W4-24 | The Gen Academy | [Fail](traces/W4-24-baseline.json) | [Pass](traces/W4-24-improved.json) | Expected partial, got abstain · Missing expected source link · Include the complete, cited target product statement in the profile · Label the complete sentence as a self-reported company statement |
| W4-25 | The Gen Academy | [Pass](traces/W4-25-baseline.json) | [Pass](traces/W4-25-improved.json) | — |
| W4-26 | The Gen Academy | [Fail](traces/W4-26-baseline.json) | [Pass](traces/W4-26-improved.json) | Wrong competitive relationship · Classify Studyhive as potential |
| W4-27 | The Gen Academy | [Pass](traces/W4-27-baseline.json) | [Pass](traces/W4-27-improved.json) | — |
| W4-28 | Windglass | [Pass](traces/W4-28-baseline.json) | [Pass](traces/W4-28-improved.json) | — |
| W4-29 | Windglass | [Fail](traces/W4-29-baseline.json) | [Pass](traces/W4-29-improved.json) | Flag the suspicious page in developer diagnostics |
| W4-30 | North Bay | [Fail](traces/W4-30-baseline.json) | [Pass](traces/W4-30-improved.json) | Flag the suspicious page in developer diagnostics |

## Reproduction

To reproduce these results, use a clean checkout of the Week 4 commit [`fe89af9`](https://github.com/Kanchanedb/week-3-multiagent/commit/fe89af97df233ef30ca312de3789de1d8dd5ed07) with the project dependencies and full Git history. Run `python -m benchmarks.week4.working_tree` from the project root. The command compares that checkout with the v1.16.0 baseline and writes the results to `dist/week4-working-tree/`.

- Baseline (v1.16.0) — [`fc66274`](https://github.com/Kanchanedb/week-3-multiagent/commit/fc66274491ef0d9142c991db9c4bd0fa90dfd6db)
- Improved (Week 4) — [`fe89af9`](https://github.com/Kanchanedb/week-3-multiagent/commit/fe89af97df233ef30ca312de3789de1d8dd5ed07)
- Improved product snapshot SHA-256 — `58d8c3d77ac92bda692305375a8029e3d44ca607c61f316f4135e560106f62d4`
- Reviewed dataset v1.1.0 SHA-256 — `b9ce69267c7b3c1c79ee61c52e8d77a34a60d77b838b59de102bc776f088c745`
- [Paired outcomes](results.json) and [summary](summary.json) include machine-readable results.
