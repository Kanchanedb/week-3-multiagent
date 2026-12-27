# Evaluate a completed MarketLens briefing

See the [evaluation pipeline](evaluation-pipeline.md) for where these optional reviews fit and how to trace a disputed finding back to a tool and its evidence.

Readers can leave feedback after the supporting evidence. Developers can request a separate model assessment in the [developer workspace](../README.md#developer-workspace). Both cover the full original briefing, including every rival. Changing the display filters or pricing scenario leaves the evaluation target unchanged. Both reviews are optional. Research, examples and exports continue to work without either review.

## Collect a user rating

1. Find **Did this help you decide what to do next?** below **Supporting evidence**.
2. Choose **Yes**, **Partly** or **No**. Only **Save feedback** writes a response.
3. Open **What was missing?** or **Add details** to optionally rate usefulness from 1 to 5 and flag problems with competitors, prices, features, positioning, news, citations or next steps. Use the comment for a specific correction or improvement. For example, “Show the renewal price next to the introductory offer.”
4. Select **Save feedback**. You can edit and save again in the same Streamlit session. Only the latest response for that briefing and session counts. A new tab or reload can start a new session, so response counts cannot establish how many distinct people took part.

Feedback requires no provider calls. The local comment limit is 1,000 characters. Keep personal details, credentials and confidential material out of comments. Screening catches some email and credential patterns and cannot detect all sensitive information.

## Run an LLM judge

Open **Developer workspace → Evaluations → LLM as judge** and check the displayed account and model. The default follows `LLM_PROVIDER` and the model settings in [setup](setup.md). You can select a different supported model from the one used for research. Using the same model can reproduce its original blind spots.

**Run LLM judge** can incur one model charge outside the research budget, even for a free example or Quick Scan. The selected provider receives the buyer scope, report findings, assumptions, limitations, citations and saved source excerpts. OpenRouter also forwards the request to its upstream provider. Use public inputs. The request excludes user feedback, run metrics and provider credentials from the model prompt. No agent runs a new search.

The judge has a 128,000-byte limit on the briefing JSON and a 2,400-token output limit. A briefing with no saved excerpts, including the older Tavily snapshot, remains available for user feedback only. Oversized inputs are declined in full. Failed requests may still cost credits. The app never retries a failed inference automatically.

The judge uses the [seven human review criteria](../reports/human-evaluation.md#scoring-guide). Ratings range from 1 for incorrect to 5 for fully supported. The judge should recognize justified withholding when the evidence is weak.

| Criterion | Weight | What to check |
|---|---:|---|
| Competitor relevance | 20% | Do these alternatives serve the buyer's need in the right market? |
| Price accuracy | 20% | Do currency, unit, billing period, renewal and totals match the offer? |
| Feature accuracy | 15% | Does the plan cover the requirement and disclose conflicting evidence? |
| Positioning | 10% | Can the reader distinguish audience claims from analyst interpretation? |
| Recent developments | 10% | Did a concrete change occur in the requested period? |
| Citation reliability | 15% | Does the cited passage support this exact product and claim? |
| Actionability | 10% | Could a buyer run the proposed test and interpret the outcome? |

MarketLens calculates the weighted percentage by summing each rating times its weight and dividing by five. Seven ratings of 4 give 80%. A model score measures the judge's assessment of this evidence. It cannot establish factual accuracy, freshness, buyer satisfaction or independent human approval.

Review critical issues even when the score is high. Each rating has a reason. References use the original source register numbering. The app requires at least one citation overall and checks every returned ID against a saved excerpt. A missing-evidence finding can have no citation. Read the passages to verify the reasoning yourself.

Reopening the same briefing, provider, model and rubric reuses the saved judgment. Changing the model offers a separate paid review. **Download judgment** exports the scorecard and full briefing ID as JSON. The original Markdown and JSON exports stay unchanged. If local saving fails after the call, download the judgment or retry saving before closing the session.

## Review results locally

Run these commands from the project folder. Substitute the 12-character briefing ID shown inside **LLM as judge** for `BRIEFING_ID`.

```sh
.venv/bin/python -m benchmarks.feedback
.venv/bin/python -m benchmarks.feedback --briefing BRIEFING_ID
.venv/bin/python -m benchmarks.feedback --json
```

The summary separates live reports, archives, samples and replays, then groups by search provider and completion status. It reports the number of responses, decision counts and issue counts. The usefulness average includes only responses with a score and shows how many scores were submitted. Each response may flag several issues. Judge results show per-criterion averages, weighted scores and critical findings by provider, model and rubric. Comments, company names and reviewer identifiers stay out of the summary.

Look for disagreement. For example, if a highly rated report still receives “No” on decision support, check whether its proposed action fits the buyer's constraints. Treat a pattern as a reason to investigate. Compare a correction on the [fixed regression cases](evaluation.md) and seek [independent review](../reports/human-evaluation.md) before changing quality thresholds.

## Local records and verification

The application stores evaluations in `.marketlens/evaluations.sqlite3` on the machine running Streamlit. Git ignores this directory. Keep it out of shared archives. The database stores company and research metadata, a fingerprint of the original briefing, UTC timestamps and review content. It keeps a per-briefing digest of the random review session ID. Reasons and comments can quote source material. The database is unencrypted and persists until removed by the local owner.

The [judge tests](../tests/test_judge.py) use simulated responses through both supported provider adapters. The [workspace checks](../tests/test_eval_panel.py), [storage checks](../tests/test_eval_store.py) and [summary checks](../tests/test_feedback_summary.py) use temporary records. These tests supply no real user ratings or live judge scores.
