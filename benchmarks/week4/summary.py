"""Compute from the paired observations, keeping paid measurements separate."""

from collections import Counter
from statistics import mean, quantiles


def summarize(rows: list[dict]) -> dict:
    summary: dict = {}
    for stage in ("baseline", "improved"):
        runs = [row[stage] for row in rows]
        summary[stage] = {
            "passed": sum(r["passed"] for r in runs),
            "matches": sum(r["citations_correct"] for r in runs),
            "claims": sum(r["citations_total"] for r in runs),
            "decisions": sum(r["retry"] == r["expected_retry"] for r in runs),
            "searches": sum(r["searches"] for r in runs),
            "mean_searches": round(mean(r["searches"] for r in runs), 2),
            "model_calls": sum(r["model_calls"] for r in runs),
            "p95_ms": round(quantiles([r["elapsed_ms"] for r in runs], n=20, method="inclusive")[-1], 2),
            "outcomes": dict(Counter(r["outcome"] for r in runs)),
        }
    summary["wins"] = [r["id"] for r in rows if r["improved"]["passed"] and not r["baseline"]["passed"]]
    summary["regressions"] = [
        r["id"] for r in rows if r["baseline"]["passed"] and not r["improved"]["passed"]
    ]
    groups = Counter(r["baseline"]["failure"] for r in rows if r["baseline"]["failure"])
    summary["failures"] = {}
    for name, count in groups.most_common():
        members = [r for r in rows if r["baseline"]["failure"] == name]
        summary["failures"][name] = {
            "count": count,
            "cases": [r["id"] for r in members],
            "searches": [sum(r[k]["searches"] for r in members) for k in ("baseline", "improved")],
            "models": [sum(r[k]["model_calls"] for r in members) for k in ("baseline", "improved")],
        }
    return summary
