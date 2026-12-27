# Why MarketLens missed Baker Hughes competitors

**27 December 2026 · Diagnosis of MarketLens 1.13.1 and local corrections**

This report records the investigation before the broader workflow change. See the [1.14.0 follow-up](cross-industry-1.14.0.md) for the later changes to discovery order, research drafts and evidence checks.

MarketLens received the company name and searched for it. The mistake happened when the app decided **what the company sells and which names deserve a research assignment**. A table heading passed as a rival. With a different reading of the same pages, the app could instead reject all the real rivals.

The original failed session was unavailable. The findings below separate the new live observation from controlled replays.

## What happened in the live test

I submitted `Baker hughes` through the Streamlit form, with the other text fields blank, Auto mode and a Standard Research ceiling. I limited the run to eight Exa searches and two OpenRouter calls. The app used eight searches and one model call in 14.8 seconds. It reported an estimated $0.056 for Exa and $0.0029496 for OpenRouter, about $0.059 combined. There were no cache hits or provider failures.

| Where the eight searches went | Searches | Result |
|---|---:|---|
| Company overview and comparisons | 2 | 20 initial results, including the relevant vendor heading and comparison pages |
| Verify the identity of “Company” | 1 | No official site for this supposed rival |
| Baker Hughes features, pricing and news | 3 | Two feature passages, no verified price or news |
| “Company” features and news | 2 | Zero verified product claims |

The app marked this run complete. Its [workflow checks](../marketlens/trajectory_checks.py) verified that the workers processed the assigned subjects. They did not establish whether each subject was a real business. The model proposed Halliburton and TechnipFMC. The local name parser introduced “Company”.

## How the mistake happened

1. **A heading became a business.** The [name parser](../marketlens/search.py) read the first column of Markdown tables in the retrieved [Stratrix](https://www.stratrix.com/data/companies/baker-hughes/competitors) and [GNG Research](https://www.gngresearch.com/stock/BKR/competitors/) excerpts. It then counted occurrences of the ordinary noun “company” near “energy technology” on other pages. Three sites appeared to agree, enough to suppress further comparison searches.
2. **The right product was easy to miss.** The [category selector](../marketlens/target.py) checks up to eight alternatives locally. Homepage language could fill those slots before a specific product heading was considered. In the Quick Scan replay, the app even used “Baker Hughes” as the category.
3. **The abbreviation was read incorrectly.** [Baker Hughes’s product heading](https://www.bakerhughes.com/oilfield-services-and-equipment-ofse) explicitly pairs Oilfield services and equipment with OFSE. Taking one initial per word produced OSAE. The app missed the category in [Hudson Labs](https://www.hudson-labs.com/research/baker-hughes-competitors-bkr-peer-comparison-2026) and in the Stratrix list. The two publishers may draw on the same underlying filing.

These links identify the pages in the recorded search results. The analysis used the returned excerpts. It did not independently audit the full pages or verify product parity.

## What changed locally

The parser now skips table headers, rejects standalone labels such as “Company”, and keeps real names such as “Northline Company”. Category selection excludes self-identification and reserves room for product headings alongside descriptions. If one URL returns two passages, an actual offering takes precedence over a longer slogan when the category is unknown and issuer evidence is equal.

The app checks the abbreviation printed in a branded heading, allowing connectors to be skipped and one internal letter in a compound word. It associates named competitors with the category in their own statement or list. The same corroboration and citation checks still apply. The correction contains no Baker Hughes, OFSE or competitor lookup table.

## Replaying the failure

I replayed the original 20 discovery results through the form and graph, using the recorded planner response when allowed. All later lookups returned empty fixtures, so this tests discovery and assignment only. The header-removal case changes only the table headings in the captured input. Caps count simulated searches.

| Offline case | Before | After |
|---|---|---|
| Baker hughes, Auto with Standard ceiling, cap 8 | “Company” | Halliburton and SLB |
| Same case with the “Company” header rows removed | No competitors verified | Halliburton and SLB |
| Baker hughes, Auto with Quick Scan ceiling, cap 8 | No competitors verified | Halliburton and SLB |
| Baker Hughes, Auto with Standard ceiling, cap 15 | “Company” | Halliburton and SLB |

Both recovered candidates had moderate confidence, with two comparison citations and the vendor heading. The app assigned feature research to both, excluded the target’s ticker BKR, displayed both names and made both export controls available. No second live run was made. This replay cannot establish fresh prices, product coverage or performance on other companies. A separate [earlier Tavily report](baker-hughes-2026-12-25.md) also found these two candidates.

## A second partial result in the open app

An existing Tavily report for an education provider showed seven searches and one OpenRouter call. The planner proposed four names. The [comparison review](../marketlens/semantic.py) skipped them because discovery could not establish a task the requested company offered. The report later showed one positioning source describing AI training and workshops. That did not establish which rivals deliver the same service.

The form used “AI teaching”. “AI training and workshops” is a closer description of the cited service, if that is the intended comparison. The report alone cannot prove that this wording caused the failure or that rewording would yield a shortlist. I read the existing result without starting another search.

## Why a different company can still produce an empty report

- The [opening report and Examples](../marketlens/controls.py) use saved or scripted Asana content. **New research** starts with blank company fields. **Use this scope** copies the current briefing, including comparison settings. Replacing just the name can carry the prior company’s product requirements into the new search. A submission during an active job also rejoins that job. Wait for completion or stop it first.
- The [discovery step](../marketlens/intelligence.py) needs evidence of the target’s offering before it can verify proposed competitors. If it has evidence for the target alone, it can show a partial report. If no citable evidence survives for either side, [verification](../marketlens/workflow.py) stops the report. In a separate synthetic test, the only clear product description arrived during later feature research. The current graph does not reopen the shortlist at that point.
- For a diversified company, **New research** can take the name alone. A specific product category such as **oilfield services and equipment** focuses the comparison on one line of business. Check **Discovery notes** to see which category the app used. Model suggestions by themselves do not verify a competitor.

## Verification

The original 653 offline tests passed before the investigation. All 662 passed with the local changes, including [nine new synthetic checks](../tests/test_company_discovery_regressions.py). The archived and synthetic evaluations matched their expected results. Ruff lint and formatting, mypy, and the Markdown history check passed. No release was published.

```sh
.venv/bin/python -m unittest tests.test_company_discovery_regressions -v
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m benchmarks.evaluate --check
.venv/bin/ruff check marketlens tests
.venv/bin/ruff format --check marketlens tests
.venv/bin/python -m mypy
python3 docs/history/check.py
```
