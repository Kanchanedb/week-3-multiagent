# Asana alternatives · retrieval before and after

**26 December 2026 · Deep Research · Exa · OpenRouter `openai/gpt-4.1-mini`**

[Portable results](asana-exa-retrieval-2026-12-26.json) · [Evaluation pipeline](../docs/evaluation-pipeline.md#retrieval-regressions) · [Previous study](asana-exa-rerun-2026-12-26.md)

**Passage retention fell from 25/90 (27.8%) to 23/90 (25.6%).** The briefing covered one additional field, rising from 18/20 to 19/20. The shortlist and ranking stayed the same. MarketLens ranked monday.com first, Smartsheet second and Wrike third. It found product-level evidence for Gantt charts on all four products. The remaining gap was Smartsheet’s price. The evidence did not establish a comparable ten-seat cost across plans.

## What changed for each worker

Retention counts distinct screened passages that appear in the final source register divided by distinct screened passages returned to each worker. A passage matches by type, URL, title, excerpt and publication date. A repeated URL with different text can supply new evidence. Both runs matched the assigned company in the title or snippet of **90/90** results. Every row with results scored 100% on this mention check. A mention does not establish relevance or answer the question.

| Worker or direct graph search | V1.12.1 retained | V1.13.0 retained | Change in percentage points |
|---|---:|---:|---:|
| Competitor discovery | 4/20 · 20.0% | 4/20 · 20.0% | 0.0 |
| Asana specialist | 7/15 · 46.7% | 6/15 · 40.0% | −6.7 |
| monday.com specialist | 4/15 · 26.7% | 4/15 · 26.7% | 0.0 |
| Smartsheet specialist | 4/15 · 26.7% | 4/15 · 26.7% | 0.0 |
| Wrike specialist | 6/15 · 40.0% | 3/15 · 20.0% | −20.0 |
| monday.com positioning follow-up | 0/5 · 0.0% | — | — |
| Smartsheet pricing follow-up | 0/5 · 0.0% | 0/5 · 0.0% | 0.0 |
| Wrike positioning follow-up | — | 2/5 · 40.0% | — |
| Supervisor | — | — | — |
| Comparative analysis | — | — | — |
| **All retrievals** | **25/90 · 27.8%** | **23/90 · 25.6%** | **−2.2** |

A dash indicates no search. The supervisor delegated work and the comparison specialist used verified references. The manual Deep graph performed two extra searches in its research nodes, before routing. The routing check separately counts Auto investigations, which were zero.

| Source of the change | Before | After |
|---|---:|---:|
| Initial company searches | 21/60 · 35.0% | 17/60 · 28.3% |
| Follow-ups | 0/10 · 0.0% | 2/10 · 20.0% |
| Repeated URLs in the second discovery search | 6/10 | 1/10 |
| Passages retained from the second discovery search | 0/10 | 0/10 |
| Verified pricing / features / positioning / news / Gantt support | 3 / 4 / 3 / 4 / 4 | 3 / 4 / 4 / 4 / 4 |

Asana contributed one fewer news passage. Wrike’s initial feature search fell from 3/5 to 0/5. Its new positioning search recovered two passages, including a [Wrike Team description](https://help.wrike.com/hc/en-us/articles/9957874703767-Team). Across all Wrike searches, the briefing retained five passages including pricing and news, compared with six in the previous run. The initial [monday.com Gantt page](https://monday.com/lp/gantt) supplied a statement about team coordination that met the positioning rule. This is a broad benefit claim. It does not demonstrate a preference among ten-person teams.

Both Smartsheet pricing follow-ups repeated three of five earlier URLs. The new search returned five different passages and the verifier still withheld the price. The saved trace cannot establish which rejected excerpts contained a usable rate. The discovery queries still contained singular and plural variations of the same scope terms. The comparison supplies no estimate of live precision or recall.

## Reproduce the comparison

The baseline is the final completed V1.12.1 run, after the earlier incident repairs. The new measurement is one fresh run on the same day with identical validated request and policy. Both used US small project teams, ten seats, project management software, Gantt charts, a 30-day news window, landscape mode, follow-ups enabled, no cache and a 300-second deadline. Both passed the same trajectory checks. Search results and model decisions can vary across runs. The changes shipped together, so the pair cannot isolate their individual effects.

| Run | Status | Checks | Exa / model / tool calls | Seconds | Reported Exa + model cost |
|---|---|---:|---:|---:|---:|
| `456b31bae83c` · V1.12.1 | Complete | 13/13 | 16 / 17 / 22 | 26.19 | $0.112 + $0.0121388 = $0.1241388 |
| `f8120edbd3e7` · V1.13.0 | Complete | 13/13 | 16 / 17 / 22 | 21.73 | $0.112 + $0.0116888 = $0.1236888 |
| Limits | | | 25 / 36 / 48 | 300 | |

The new run screened 39 eligible product passages and indexed 19 discovery passages. The registry found no exact cross-owner reuse or same-owner duplicates at this stage. The verifier cited 22 passages. The compiler added one Asana identity reference, bringing the register to 23. Deduplication behavior was exercised separately on synthetic examples.

The [JSON comparison](asana-exa-retrieval-2026-12-26.json) includes the run IDs, settings, trajectory checks, worker counts and per-query scores. Within each subject and topic, `url_repeats` counts returned URL identifiers already seen in earlier events. All costs have receipts. The raw traces and briefings remain in the private local archive.

```sh
.venv/bin/python - <<'PYTHON'
import json
from pathlib import Path
study = json.loads(Path("reports/asana-exa-retrieval-2026-12-26.json").read_text())
for stage, run in study.items():
    result = run["retrieval"]
    print(stage, result["used"], result["unique"], result["retention_pct"])
    for row in result["workers"]:
        print(row["actor"], row["subject"], row["used"], row["unique"], row["retention_pct"])
PYTHON
```

The [offline cases](retrieval-1.13.0.json) check eight developer-labeled comparisons in both input orders. They are regression checks. To measure search quality independently, label which retrieved passages answer each specific field, including those rejected before publication, and repeat across several markets.
