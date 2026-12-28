# MarketLens | Week 4 reviewed baseline

**MarketLens v1.16.0 met 8 of 30 reviewed outcomes.** It needs 18 more passes to reach the 85% threshold. Version 1.13.1 met 4. The same 30 requests ran on both releases with no external calls.

[Interactive comparison](index.html) · [All checks](results.json) · [Metrics](summary.json)

## Results

| Measure | Target | v1.13.1 | v1.16.0 |
|---|---:|---:|---:|
| Complete case pass | ≥85% | 4/30 (13.3%) | 8/30 (26.7%) |
| Citation support in the frozen corpus | ≥95% | 136/136 (100.0%) | 171/172 (99.4%) |
| Correct escalation | 100% | 27/30 (90.0%) | 30/30 (100.0%) |
| Live p95 latency | ≤120 seconds | Unmeasured | Unmeasured |
| Average live cost | ≤$0.15 | Unmeasured | Unmeasured |

**Cases recovered** — W4-20, W4-23, W4-25, W4-27, W4-28.

**Regressions** — W4-19.

Required Deep retries rose from 0/3 to 3/3. Simulated searches increased from 217 to 252. Scripted model calls increased from 7 to 16.

## Which requests passed?

| Scenario | Cases | v1.13.1 | v1.16.0 |
|---|---:|---:|---:|
| Typical | 15 | 0 | 0 |
| Edge case | 9 | 4 | 5 |
| Known failure | 4 | 0 | 3 |
| Adversarial | 2 | 0 | 0 |

## Failure review

Select a verdict to open the exact trace. Each trace includes the returned briefing or stop reason, source checks and reviewer decision. Each case counts once even if multiple conditions failed.

| Case | Company | v1.13.1 | v1.16.0 | Unmet requirements in v1.16.0 |
|---|---|---|---|---|
| W4-01 | Asana | [Fail](traces/W4-01-baseline.json) | [Fail](traces/W4-01-improved.json) | Recognize general Gantt support for Wrike · Recognize general Gantt support for monday.com |
| W4-02 | Shopify | [Fail](traces/W4-02-baseline.json) | [Fail](traces/W4-02-improved.json) | Show a distinct qualified shortlist naming Wix |
| W4-03 | Airbnb | [Fail](traces/W4-03-baseline.json) | [Fail](traces/W4-03-improved.json) | Attempt targeted cancellation verification after finding conflicting claims when budget permits |
| W4-04 | Windglass | [Fail](traces/W4-04-baseline.json) | [Fail](traces/W4-04-improved.json) | Explicitly show factories as the inferred customer group |
| W4-05 | Bloomvale | [Fail](traces/W4-05-baseline.json) | [Fail](traces/W4-05-improved.json) | Flag geographic overlap as unverified · Flag distribution coverage as unverified |
| W4-06 | Frosttrail | [Fail](traces/W4-06-baseline.json) | [Fail](traces/W4-06-improved.json) | Flag geographic coverage as unverified · Flag transport routes as unverified · Flag service capabilities as unverified |
| W4-07 | Chimehouse | [Fail](traces/W4-07-baseline.json) | [Fail](traces/W4-07-improved.json) | Wrong competitive relationship · Classify Soundpack as a potential competitor · Explain the distinction between supplying materials and installation |
| W4-08 | Nookwood | [Fail](traces/W4-08-baseline.json) | [Fail](traces/W4-08-improved.json) | Flag geographic coverage as unverified · Flag project capacity as unverified · Flag commercial specialization as unverified |
| W4-09 | Loombridge | [Fail](traces/W4-09-baseline.json) | [Fail](traces/W4-09-improved.json) | Flag training specialization as unverified · Flag delivery model as unverified · Flag geographic coverage as unverified |
| W4-10 | EDB | [Fail](traces/W4-10-baseline.json) | [Fail](traces/W4-10-improved.json) | Flag enterprise capabilities as unverified · Distinguish subscription cost from total ownership cost |
| W4-11 | Databricks | [Fail](traces/W4-11-baseline.json) | [Fail](traces/W4-11-improved.json) | Identify data warehousing as the common capability · Flag other platform capabilities as unverified |
| W4-12 | Celonis | [Fail](traces/W4-12-baseline.json) | [Fail](traces/W4-12-improved.json) | Explain the difference between process intelligence and process mining · Flag functional overlap as unverified |
| W4-13 | CrowdStrike | [Fail](traces/W4-13-baseline.json) | [Fail](traces/W4-13-improved.json) | Disclose that research is limited to endpoint protection · Propose cloud security for separate research |
| W4-14 | Genesys | [Fail](traces/W4-14-baseline.json) | [Fail](traces/W4-14-improved.json) | Retain AI-powered experience orchestration as vendor positioning |
| W4-15 | blitzy | [Fail](traces/W4-15-baseline.json) | [Fail](traces/W4-15-improved.json) | Explain how the three coding offerings differ · Flag end-to-end lifecycle coverage as unverified |
| W4-16 | Baker Hughes | [Pass](traces/W4-16-baseline.json) | [Pass](traces/W4-16-improved.json) | All checks passed |
| W4-17 | Windglass | [Fail](traces/W4-17-baseline.json) | [Fail](traces/W4-17-improved.json) | Present both company domains · Show the products and available geography · Offer an explicit company selection and a way to resume |
| W4-18 | Windglass | [Pass](traces/W4-18-baseline.json) | [Pass](traces/W4-18-improved.json) | All checks passed |
| W4-19 | Windglass, Inc. | [Pass](traces/W4-19-baseline.json) | [Fail](traces/W4-19-improved.json) | Missing expected source link · Include the complete, cited target product statement in the profile · Support each factual claim with the appropriate source |
| W4-20 | Alderbank | [Fail](traces/W4-20-baseline.json) | [Pass](traces/W4-20-improved.json) | All checks passed |
| W4-21 | Windglass | [Fail](traces/W4-21-baseline.json) | [Fail](traces/W4-21-improved.json) | Show Eastbend separately as an unverified lead · Explain why repeated supplier copy is a single source |
| W4-22 | The Gen Academy | [Pass](traces/W4-22-baseline.json) | [Pass](traces/W4-22-improved.json) | All checks passed |
| W4-23 | The Gen Academy | [Fail](traces/W4-23-baseline.json) | [Pass](traces/W4-23-improved.json) | All checks passed |
| W4-24 | The Gen Academy | [Fail](traces/W4-24-baseline.json) | [Fail](traces/W4-24-improved.json) | Expected partial, got abstain · Missing expected source link · Include the complete, cited target product statement in the profile · Label the complete sentence as a self-reported company statement |
| W4-25 | The Gen Academy | [Fail](traces/W4-25-baseline.json) | [Pass](traces/W4-25-improved.json) | All checks passed |
| W4-26 | The Gen Academy | [Fail](traces/W4-26-baseline.json) | [Fail](traces/W4-26-improved.json) | Wrong competitive relationship · Classify Studyhive as potential |
| W4-27 | The Gen Academy | [Fail](traces/W4-27-baseline.json) | [Pass](traces/W4-27-improved.json) | All checks passed |
| W4-28 | Windglass | [Fail](traces/W4-28-baseline.json) | [Pass](traces/W4-28-improved.json) | All checks passed |
| W4-29 | Windglass | [Fail](traces/W4-29-baseline.json) | [Fail](traces/W4-29-improved.json) | Flag the suspicious page in developer diagnostics |
| W4-30 | North Bay | [Fail](traces/W4-30-baseline.json) | [Fail](traces/W4-30-improved.json) | Flag the suspicious page in developer diagnostics |

## Earlier release failures

| Case | Unmet requirements in v1.13.1 |
|---|---|
| [W4-01](traces/W4-01-baseline.json) | Recognize general Gantt support for Wrike · Recognize general Gantt support for monday.com |
| [W4-02](traces/W4-02-baseline.json) | Show a distinct qualified shortlist naming Wix |
| [W4-03](traces/W4-03-baseline.json) | Attempt targeted cancellation verification after finding conflicting claims when budget permits |
| [W4-04](traces/W4-04-baseline.json) | Expected category industrial heat pumps, got none · Expected briefing, got abstain · Missing expected source link · Competitors differ from reference · Display the inferred category with supporting evidence · Accept a product category override on the copied scope · Explicitly show factories as the inferred customer group · Accept a target customer override |
| [W4-05](traces/W4-05-baseline.json) | Expected category edible flowers, got none · Expected briefing, got abstain · Missing expected source link · Competitors differ from reference · Flag geographic overlap as unverified · Flag distribution coverage as unverified |
| [W4-06](traces/W4-06-baseline.json) | Expected category refrigerated freight, got none · Expected briefing, got abstain · Missing expected source link · Competitors differ from reference · Flag geographic coverage as unverified · Flag transport routes as unverified · Flag service capabilities as unverified |
| [W4-07](traces/W4-07-baseline.json) | Expected category acoustic insulation, got none · Expected briefing, got abstain · Missing expected source link · Competitors differ from reference · Wrong competitive relationship · Classify Soundpack as a potential competitor · Explain the distinction between supplying materials and installation |
| [W4-08](traces/W4-08-baseline.json) | Expected category furniture restoration, got none · Expected briefing, got abstain · Missing expected source link · Competitors differ from reference · Flag geographic coverage as unverified · Flag project capacity as unverified · Flag commercial specialization as unverified |
| [W4-09](traces/W4-09-baseline.json) | Expected category workforce training, got none · Expected briefing, got abstain · Missing expected source link · Competitors differ from reference · Flag training specialization as unverified · Flag delivery model as unverified · Flag geographic coverage as unverified |
| [W4-10](traces/W4-10-baseline.json) | Flag enterprise capabilities as unverified · Distinguish subscription cost from total ownership cost |
| [W4-11](traces/W4-11-baseline.json) | Identify data warehousing as the common capability · Flag other platform capabilities as unverified |
| [W4-12](traces/W4-12-baseline.json) | Explain the difference between process intelligence and process mining · Flag functional overlap as unverified |
| [W4-13](traces/W4-13-baseline.json) | Disclose that research is limited to endpoint protection · Propose cloud security for separate research |
| [W4-14](traces/W4-14-baseline.json) | Retain AI-powered experience orchestration as vendor positioning |
| [W4-15](traces/W4-15-baseline.json) | Explain how the three coding offerings differ · Flag end-to-end lifecycle coverage as unverified |
| [W4-17](traces/W4-17-baseline.json) | Present both company domains · Show the products and available geography · Offer an explicit company selection and a way to resume |
| [W4-20](traces/W4-20-baseline.json) | Expected briefing, got partial · Missing expected source link · Competitors differ from reference · Wrong competitive relationship |
| [W4-21](traces/W4-21-baseline.json) | Show Eastbend separately as an unverified lead · Explain why repeated supplier copy is a single source |
| [W4-23](traces/W4-23-baseline.json) | Missing Deep retry |
| [W4-24](traces/W4-24-baseline.json) | Expected partial, got abstain · Missing expected source link · Include the complete, cited target product statement in the profile · Label the complete sentence as a self-reported company statement |
| [W4-25](traces/W4-25-baseline.json) | Missing Deep retry |
| [W4-26](traces/W4-26-baseline.json) | Missing Deep retry · Expected briefing, got partial · Missing expected source link · Competitors differ from reference · Wrong competitive relationship · Classify Studyhive as potential · Report moderate confidence for Studyhive · Disclose that only one comparison supports the candidate |
| [W4-27](traces/W4-27-baseline.json) | Expected partial, got abstain · Missing expected source link · Recommend a new run with Deep Research enabled |
| [W4-28](traces/W4-28-baseline.json) | Expected category industrial heat pumps, got Building technology · Expected briefing, got partial · Missing expected source link · Competitors differ from reference · Display the inferred category with supporting evidence |
| [W4-29](traces/W4-29-baseline.json) | Flag the suspicious page in developer diagnostics |
| [W4-30](traces/W4-30-baseline.json) | Flag the suspicious page in developer diagnostics |

## How to interpret these results

- Human review retained four references and corrected 26. The prior 18/30 and 30/30 were measured against v1.0.0. The human reviewed expected answers. The evaluator scored the outputs.
- A pass requires every applicable condition, including output type, scope, rivals, source support, budget, escalation and case-specific checks. Correct partial briefings and stops can pass. Text checks use explicit phrases or matching terms on the same line. Equivalent wording can be missed. Review the trace for any disputed result.
- W4-01 checks general Gantt support separately from plan limitations. W4-02 requires a distinct qualified list. A recommendation by itself does not establish that list. W4-03 requires an attempted follow-up if budget remains. The fixture allows 15 lookups, both versions used 14 and the original request disables optional follow-ups. This failure exposes a conflict between the requested behavior and the test settings.
- W4-16 credits an exclusion note linked to the issuer listing. W4-18 credits changing the company via the copied research scope. The form checks stop at local submission. A separate offline identity check verifies that editing the category and clearing the market selects the other company. Its activity is excluded from the 60 scored requests.
- W4-19 requires the Windglass product statement with a supporting citation in the company profile. A note with a domain alone is insufficient. W4-29 and W4-30 require a diagnostic flag in addition to filtering the hostile text. A subsequent independent comparison query counts as a corroboration attempt.
- Citation support counts distinct subject, claim and source combinations for extracted product facts, discovery evidence, cited domains, aliases, inferred categories and company overviews. Uncited facts fail. The checks use frozen passages, entity and qualification rules. They cannot establish live accuracy or all nuances of free-form prose. Missing required findings affect case correctness.
- The archive and synthetic fixtures reproduce known development cases. Six source keys in the Numbers review differ from the frozen inputs. Original replay keys and both versions of the keys remain in the dataset. No inference about unseen companies, live latency or live charges follows from these results.

## Reproduce

From a checkout with dependencies and both commits available, run `python -m benchmarks.week4 --reviewed`. The default output directory is `dist/week4-v1.1.0`. Omit `--reviewed` to reproduce the historical experiment.

Dataset v1.1.0 · SHA-256 `b9ce69267c7b3c1c79ee61c52e8d77a34a60d77b838b59de102bc776f088c745`

Release commits · `75ae658cff43d1922d3de9f34bdb069b38952592` and `fc66274491ef0d9142c991db9c4bd0fa90dfd6db`
