# Researching unfamiliar companies in MarketLens 1.14.0

**27 December 2026 · Offline evaluation of the local changes**

A company name reached the search provider. The problem was often the order of the work. The graph could lock in a shortlist before the only useful description of the company arrived. For example, one test found a page saying that Windglass manufactured industrial heat pumps. When that page arrived after ranking, the app could neither rank AltaWorks nor extract a relevant product claim.

## What changed

- [Discovery](../marketlens/intelligence.py) checks identity and the offering. When the offering is missing or a broad description has no matching comparison, it can bring the scheduled product search forward. The [graph](../marketlens/workflow.py) sends that evidence to the target worker only. It screens the pages again against the final vendor identity. The [search allocator](../marketlens/search.py) skips the already attempted product lookup and keeps room for the other companies. News refresh keeps its priority.
- [Company identification](../marketlens/target.py) uses literal descriptions, compares supported business lines and uses a supplied buyer or region to break ties. One outside seller statement may guide a further lookup. An inferred category requires a screened branded overview or corroboration by separate publishers. A user's category stays in the request. Pricing requires an approved vendor domain.
- A [planner](../marketlens/discovery.py) can see newly retrieved descriptions and comparisons within its existing allowance. The [verifier](../marketlens/semantic.py) can compare different words for a similar buyer need. Quick Scan uses local checks. The [supplier check](../marketlens/peers.py) requires two independent descriptions and labels these leads as potential competitors. A header, customer, integration partner or copied paragraph cannot supply a second independent vote.
- The [research form](../marketlens/controls.py) clears unchanged copied constraints on a company change unless the user chooses to retain them. It preserves edits and warns when another job prevents a submission. It leaves the draft available for an explicit retry.

## Controlled comparison

The [graph tests](../tests/test_cross_industry_workflow.py) use invented names, passages and search responses. I ran the same tests against a local copy made after the initial [Baker Hughes corrections](baker-hughes-discovery-2026-12-27.md) and against 1.14.0. The earlier copy already excluded table headers. This isolates the broader changes from that first repair.

For each row the original name search provided a credible comparison. Only the product lookup described the target's actual offering. The two runs used a simulated Tavily Quick Scan and a simulated Exa Auto run with a scripted planner. Each had an eight-search ceiling.

| Synthetic target | Offering | Expected rival | Before | 1.14.0 |
|---|---|---|---|---|
| Windglass | Industrial heat pumps | AltaWorks | 0/2 | 2/2 |
| Bloomvale | Edible flowers | FloretFields | 0/2 | 2/2 |
| Frosttrail | Refrigerated freight | Coldway | 0/2 | 2/2 |
| Chimehouse | Acoustic insulation | Soundpack | 0/2 | 2/2 |
| Nookwood | Furniture restoration | Grainwork | 0/2 | 2/2 |
| Loombridge | Workforce training | Studyhive | 0/2 | 2/2 |

All 12 previously stopped with no usable evidence. All 12 now retain the original request, cite the category, rank the expected rival, assign it product research and recover a target feature with one target product lookup. The checks also exercise JSON round trips, Markdown citations, retrieval accounting and limits.

Separate cases cover a three-search cap, different seller and buyer terminology, a repeated URL, broad headings on confirmed and unconfirmed sites, and abstention on unrelated pages. The scripted verifier selects the supplied example pair. Its success measures evidence delivery and validation. Actual model judgments and web coverage remain unmeasured.

## Archived replays and app checks

Replaying the 20 initial Exa results from the earlier authorized Baker Hughes test through Streamlit produced **Halliburton and SLB** for oilfield services and equipment. All four variants passed, including Quick Scan and removal of the misleading headers. Later searches in those variants returned empty fixtures. The original failed session was unavailable.

Separate local replays used previously captured results for matching queries and returned empty results for new queries. At both eight and fifteen search limits, CrowdStrike yielded Bitdefender GravityZone and SentinelOne, Baker Hughes yielded SLB and Halliburton, and Zscaler yielded Netskope. These private captures are outside the repository. The reproducible tests above use only synthetic evidence.

The [form tests](../tests/test_research_drafts.py) cover copied settings, explicit reuse, edits, retries and overlapping jobs. An isolated Streamlit session with provider credentials disabled and a zero spending limit confirmed that changing the copied example to Baker Hughes retained the edited country and cleared the copied category, customer, capability and seat count. It stopped at the expected missing-credential check.

## Verification and limits

All 692 offline tests passed. The existing evaluation matched both archived outputs, including 9/9 rivals and 38/38 claims on each path. Ruff lint, formatting, mypy and the offline lockfile check passed. No new live search or model calls were made for this change.

Run the checks from the repository root.

```sh
.venv/bin/python -m unittest tests.test_cross_industry_workflow tests.test_unfamiliar_offerings tests.test_unfamiliar_evidence tests.test_company_discovery_regressions tests.test_research_drafts
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m benchmarks.evaluate --check
.venv/bin/ruff check marketlens tests app.py
.venv/bin/ruff format --check marketlens tests app.py
.venv/bin/python -m mypy
uv lock --check --offline
python3 docs/history/check.py
```

These are deliberately constructed regressions. They do not estimate success rates across the web. The parser still relies on recognizable wording, primarily English. A company with little public evidence, multiple plausible identities or unrelated business lines may still require a product or market. Search and model ceilings remain unchanged. Timing and actual spend may differ as the search path changes.
