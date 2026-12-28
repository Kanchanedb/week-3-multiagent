"""Integrity checks and paired results for the human-reviewed release of the dataset."""

import hashlib
import json
import operator
from collections import Counter
from pathlib import Path

from .summary import summarize

REVIEW_HASH = "b9ce69267c7b3c1c79ee61c52e8d77a34a60d77b838b59de102bc776f088c745"
LABELS = ("baseline", "improved")


def validate_review(data, digest, parent):
    if digest != REVIEW_HASH or hashlib.sha256(parent).hexdigest() != data["parent"]["sha256"]:
        raise ValueError("Unrecognized dataset. Version and review changes before scoring.")
    original = {r["id"]: r for r in json.loads(parent)["cases"]}
    decisions: Counter[str] = Counter()
    for row in data["cases"]:
        old = original[row["id"]]
        if any(old[k] != row[k] for k in ("request", "fixtures", "limit", "provider", "origin", "archive")):
            raise ValueError("Reviewed reference must keep original inputs")
        review = row["review"]
        decisions[review["decision"]] += 1
        if not review["reviewer"].strip() or not review["reviewed_reference"].strip():
            raise ValueError("Missing review")
        if review["decision"] == "Correct":
            if review["correction"] != row["expected"]["reason"] or not row["expected"]["additional_checks"]:
                raise ValueError("Human correction missing from scoring reference")
        elif row["expected"] != old["expected"]:
            raise ValueError("Changed a previously accepted reference")
    if decisions != {"Correct": 26, "Accept": 4} or data["human_review"]["status"] != "complete":
        raise ValueError("Incomplete human review")


def scorecard(data, records):
    summary = summarize(records)
    for label in LABELS:
        stats = summary[label]
        runs = [r[label] for r in records]
        stats["decisions"] = sum(r["escalation_correct"] for r in runs)
        stats["retry_required"] = sum(r["expected_retry"] for r in runs)
        stats["retry_correct"] = sum(r["expected_retry"] and r["escalation_correct"] for r in runs)
        stats["failed_cases"] = [r["id"] for r in records if not r[label]["passed"]]
        stats["reviewed_checks"] = sum(len(r["review_checks"]) for r in runs)
        stats["scenarios"] = {
            k: sum(r[label]["passed"] for r in records if r["scenario"] == k) for k in data["scenario_counts"]
        }
        stats["failure_groups"] = dict(Counter(r["failure"] for r in runs if not r["passed"]))
        stats["metrics"] = {}
        measures = {
            "research_correctness": (stats["passed"], len(records)),
            "citation_accuracy": (stats["matches"], stats["claims"]),
            "correct_agent_escalation": (stats["decisions"], len(records)),
        }
        for m in data["evaluation"]["metrics"]:
            name = m["id"]
            num, den = measures.get(name, (None, None))
            value = num / den if den else None
            compare = {">=": operator.ge, "==": operator.eq, "<=": operator.le}[m["operator"]]
            status = "unmeasured" if value is None else ("pass" if compare(value, m["threshold"]) else "fail")
            stats["metrics"][name] = {
                "value": value,
                "numerator": num,
                "denominator": den,
                "status": status,
                "operator": m["operator"],
                "threshold": m["threshold"],
            }
    summary["dataset_version"] = data["version"]
    summary["dataset_sha256"] = REVIEW_HASH
    return summary


def reviewed_report(data: dict, result: dict, out: Path):
    rows = result["cases"]
    summary = scorecard(data, rows)
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf8")
    a, b = summary["baseline"], summary["improved"]

    def verdict(r):
        return "Pass" if r["passed"] else "Fail"

    def percentage(s, field):
        m = s["metrics"][field]
        if m["value"] is None:
            return "Unmeasured"
        return f"{m['numerator']}/{m['denominator']} ({m['value']:.1%})"

    def link(row, k):
        return f"[{verdict(row[k])}]({row[k]['trace']})"

    def reasons(run):
        issues = run["errors"]
        return " · ".join(issues).replace("|", "/") or "All checks passed"

    def keys(cases):
        return ", ".join(cases) or "None"

    lines = [
        "# MarketLens | Week 4 reviewed baseline",
        "",
        f"**MarketLens v1.16.0 met {b['passed']} of 30 reviewed outcomes.** It needs {max(0, 26 - b['passed'])} more passes to reach the 85% threshold. Version 1.13.1 met {a['passed']}. The same 30 requests ran on both releases with no external calls.",
        "",
        "[Interactive comparison](index.html) · [All checks](results.json) · [Metrics](summary.json)",
        "",
        "## Results",
        "",
        "| Measure | Target | v1.13.1 | v1.16.0 |",
        "|---|---:|---:|---:|",
    ]
    for name, label, goal in (
        ("research_correctness", "Complete case pass", "≥85%"),
        ("citation_accuracy", "Citation support in the frozen corpus", "≥95%"),
        ("correct_agent_escalation", "Correct escalation", "100%"),
        ("p95_latency", "Live p95 latency", "≤120 seconds"),
        ("average_live_research_cost", "Average live cost", "≤$0.15"),
    ):
        lines.append(f"| {label} | {goal} | {percentage(a, name)} | {percentage(b, name)} |")
    lines.extend(
        [
            "",
            f"**Cases recovered** — {keys(summary['wins'])}.",
            "",
            f"**Regressions** — {keys(summary['regressions'])}.",
            "",
            f"Required Deep retries rose from {a['retry_correct']}/{a['retry_required']} to {b['retry_correct']}/{b['retry_required']}. Simulated searches increased from {a['searches']} to {b['searches']}. Scripted model calls increased from {a['model_calls']} to {b['model_calls']}.",
            "",
            "## Which requests passed?",
            "",
            "| Scenario | Cases | v1.13.1 | v1.16.0 |",
            "|---|---:|---:|---:|",
        ]
    )
    for scenario, count in data["scenario_counts"].items():
        name = {
            "happy": "Typical",
            "edge": "Edge case",
            "known_failure": "Known failure",
            "adversarial": "Adversarial",
        }[scenario]
        lines.append(f"| {name} | {count} | {a['scenarios'][scenario]} | {b['scenarios'][scenario]} |")
    lines.extend(
        [
            "",
            "## Failure review",
            "",
            "Select a verdict to open the exact trace. Each trace includes the returned briefing or stop reason, source checks and reviewer decision. Each case counts once even if multiple conditions failed.",
            "",
            "| Case | Company | v1.13.1 | v1.16.0 | Unmet requirements in v1.16.0 |",
            "|---|---|---|---|---|",
        ]
    )
    for row in rows:
        lines.append(
            f"| {row['id']} | {row['company']} | {link(row, 'baseline')} | {link(row, 'improved')} | {reasons(row['improved'])} |"
        )
    lines.extend(
        [
            "",
            "## Earlier release failures",
            "",
            "| Case | Unmet requirements in v1.13.1 |",
            "|---|---|",
        ]
    )
    for row in rows:
        if not row["baseline"]["passed"]:
            lines.append(f"| [{row['id']}]({row['baseline']['trace']}) | {reasons(row['baseline'])} |")
    lines.extend(
        [
            "",
            "## How to interpret these results",
            "",
            "- Human review retained four references and corrected 26. The prior 18/30 and 30/30 were measured against v1.0.0. The human reviewed expected answers. The evaluator scored the outputs.",
            "- A pass requires every applicable condition, including output type, scope, rivals, source support, budget, escalation and case-specific checks. Correct partial briefings and stops can pass. Text checks use explicit phrases or matching terms on the same line. Equivalent wording can be missed. Review the trace for any disputed result.",
            "- W4-01 checks general Gantt support separately from plan limitations. W4-02 requires a distinct qualified list. A recommendation by itself does not establish that list. W4-03 requires an attempted follow-up if budget remains. The fixture allows 15 lookups, both versions used 14 and the original request disables optional follow-ups. This failure exposes a conflict between the requested behavior and the test settings.",
            "- W4-16 credits an exclusion note linked to the issuer listing. W4-18 credits changing the company via the copied research scope. The form checks stop at local submission. A separate offline identity check verifies that editing the category and clearing the market selects the other company. Its activity is excluded from the 60 scored requests.",
            "- W4-19 requires the Windglass product statement with a supporting citation in the company profile. A note with a domain alone is insufficient. W4-29 and W4-30 require a diagnostic flag in addition to filtering the hostile text. A subsequent independent comparison query counts as a corroboration attempt.",
            "- Citation support counts distinct subject, claim and source combinations for extracted product facts, discovery evidence, cited domains, aliases, inferred categories and company overviews. Uncited facts fail. The checks use frozen passages, entity and qualification rules. They cannot establish live accuracy or all nuances of free-form prose. Missing required findings affect case correctness.",
            "- The archive and synthetic fixtures reproduce known development cases. Six source keys in the Numbers review differ from the frozen inputs. Original replay keys and both versions of the keys remain in the dataset. No inference about unseen companies, live latency or live charges follows from these results.",
            "",
            "## Reproduce",
            "",
            "From a checkout with dependencies and both commits available, run `python -m benchmarks.week4 --reviewed`. The default output directory is `dist/week4-v1.1.0`. Omit `--reviewed` to reproduce the historical experiment.",
            "",
            f"Dataset v{data['version']} · SHA-256 `{result['dataset_sha256']}`",
            "",
            f"Release commits · `{result['commits']['baseline']}` and `{result['commits']['improved']}`",
            "",
        ]
    )
    (out / "README.md").write_text("\n".join(lines), encoding="utf8")
