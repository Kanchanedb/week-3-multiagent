"""Compare the pinned v1.16.0 release and local product code with the unchanged reviewed scorer."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .__main__ import REVISIONS, ROOT, dataset, export
from .review_report import scorecard

BEFORE = REVISIONS["improved"]
LABELS = ("baseline", "improved")


def snapshot(tree: Path) -> str:
    """Copy only local product modules and the archived sample. Exclude credentials and run logs."""
    digest = hashlib.sha256()
    for path in [*sorted((ROOT / "marketlens").rglob("*.py")), ROOT / "app.py", ROOT / "samples/asana.json"]:
        name = path.relative_to(ROOT)
        content = path.read_bytes()
        digest.update(name.as_posix().encode() + b"\0" + hashlib.sha256(content).digest())
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_bytes(content)
    return digest.hexdigest()


def study(tree: Path, temp: Path, label: str, digest: str, revision: str) -> dict:
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "PATH", "TMPDIR", "TEMP", "TMP") if k in os.environ}
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            "import sys; sys.path[:0] = sys.argv[1:3]; "
            "from benchmarks.week4.worker import evaluate; evaluate(*sys.argv[3:])",
            str(tree),
            str(ROOT),
            label,
            str(temp),
            digest,
            revision,
            "reviewed",
        ],
        cwd=tree,
        env=env,
        check=True,
    )
    return json.loads((temp / f"{label}.json").read_bytes())


def markdown(result: dict, summary: dict, data: dict) -> str:
    a, b = (summary[k] for k in LABELS)
    rows = result["cases"]

    def metric(stats, field):
        item = stats["metrics"][field]
        if item["value"] is None:
            return "Unmeasured"
        return f"{item['numerator']}/{item['denominator']} ({item['value']:.1%})"

    lines = [
        "# MarketLens Week 4 · Product changes",
        "",
        f"**{b['passed']}/30 passed** after the changes, up from **{a['passed']}/30**. "
        f"{len(summary['wins'])} cases improved and {len(summary['regressions'])} regressed.",
        "",
        "Both builds ran offline against the same 30 reviewed requests, saved or synthetic evidence, "
        "and original limits. The worker blocked network connections. Counts include simulated calls.",
        "",
        "| Measure | Target | v1.16.0 | Local build | Result |",
        "|---|---:|---:|---:|---|",
    ]
    for m in data["evaluation"]["metrics"]:
        key = m["id"]
        target = m["threshold"]
        unit = (
            f"{target:.0%}"
            if m["operator"] != "<="
            else f"{target} s"
            if "latency" in key
            else f"${target:.2f}"
        )
        op = {">=": "≥", "==": "=", "<=": "≤"}[m["operator"]]
        lines.append(
            f"| {key.replace('_', ' ').capitalize()} | {op} {unit} | {metric(a, key)} | {metric(b, key)} | {b['metrics'][key]['status'].title()} |"
        )
    lines.extend(
        [
            "",
            f"Required Deep Research retries succeeded in {a['retry_correct']}/{a['retry_required']} cases before "
            f"and {b['retry_correct']}/{b['retry_required']} after. Simulated searches went from {a['searches']} to {b['searches']} "
            f"and model calls from {a['model_calls']} to {b['model_calls']}.",
            "",
            "Citation accuracy uses the frozen evaluator’s claim and source pairs. It does not independently "
            "grade the new comparison commentary. Its source links are validated when each briefing is built. "
            "Replay timings do not measure live P95 latency. Live research costs remain unmeasured.",
            "",
            "## Remaining failures",
            "",
        ]
    )
    for row in rows:
        run = row["improved"]
        if run["passed"]:
            continue
        lines.append(
            f"- **[{row['id']} · {row['company']}]({run['trace']})** — {' · '.join(run['errors'])}. "
            f"Used {run['searches']}/{row['limit']} searches. Product follow-ups were {'enabled' if row['follow_up'] else 'disabled'}."
        )
        if row["id"] == "W4-03" and not row["follow_up"] and run["failure"] == "Verification":
            lines.append(
                "  The archived request disables additional product searches. Booking.com has conflicting "
                "cancellation-filter claims, Agoda is unverified and only Vrbo qualifies. The unused search "
                "does not authorize a retry. The separate permission test exercises the enabled path outside this score."
            )
    if not b["failed_cases"]:
        lines.append("All reviewed cases passed.")
    lines.extend(["", "## Scenario breakdown", "", "| Scenario | Before | After |", "|---|---:|---:|"])
    for key, count in data["scenario_counts"].items():
        lines.append(
            f"| {key.replace('_', ' ').title()} | {a['scenarios'][key]}/{count} | {b['scenarios'][key]}/{count} |"
        )
    lines.extend(
        [
            "",
            "## All 30 cases",
            "",
            "Select a verdict to inspect its trace, findings and scoring checks.",
            "",
            "| Case | Company | Before | After | Original failure or remaining issue |",
            "|---|---|---|---|---|",
        ]
    )
    for row in rows:
        cells = [row["id"], row["company"]]
        for label in LABELS:
            run = row[label]
            cells.append(f"[{'Pass' if run['passed'] else 'Fail'}]({run['trace']})")
        issues = row["improved"]["errors"] or row["baseline"]["errors"]
        cells.append(" · ".join(issues) or "—")
        lines.append("| " + " | ".join(s.replace("|", r"\|") for s in cells) + " |")
    lines.extend(
        [
            "",
            "## Reproduction",
            "",
            "Run `python -m benchmarks.week4.working_tree` from the project root with the project dependencies and full Git history. "
            "The output goes to dist/week4-working-tree. The two workers load separate product snapshots and the same evaluator.",
            "",
            f"- The baseline commit is {BEFORE}.",
            f"- The working snapshot SHA-256 is {result['working_tree_sha256']}.",
            f"- The reviewed v{data['version']} dataset SHA-256 is {result['dataset_sha256']}.",
            "- [Paired outcomes](results.json) and [summary](summary.json) include machine-readable results.",
            "",
        ]
    )
    return "\n".join(lines)


def run(repo: Path, out: Path) -> None:
    data, digest = dataset(True)
    if out.exists() and any(out.iterdir()) and not (out / "results.json").is_file():
        raise ValueError("Use a separate folder for this comparison")
    if (out / "results.json").exists() and json.loads((out / "results.json").read_bytes()).get(
        "baseline_commit"
    ) != BEFORE:
        raise ValueError("Refusing to overwrite a different experiment")
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        export(repo, BEFORE, temp / "before")
        source = snapshot(temp / "after")
        before = study(temp / "before", temp, "baseline", digest, BEFORE)
        after = study(temp / "after", temp, "improved", digest, source)
        if dataset(True)[1] != digest or source != snapshot(temp / "confirm"):
            raise ValueError("Inputs changed during the experiment")
        rows = [
            {
                "id": r["id"],
                "scenario": r["scenario"],
                "company": r["request"]["company"],
                "expected": r["review"]["reviewed_reference"],
                "limit": r["limit"],
                "follow_up": r["request"].get("follow_up", False),
                "baseline": before[r["id"]],
                "improved": after[r["id"]],
            }
            for r in data["cases"]
        ]
        result = {
            "dataset_version": data["version"],
            "dataset_sha256": digest,
            "baseline_commit": BEFORE,
            "working_tree_sha256": source,
            "simulated": True,
            "cases": rows,
        }
        summary = scorecard(data, rows)
        report = markdown(result, summary, data)
        shutil.copytree(temp / "traces", out / "traces", dirs_exist_ok=True)
        for name, obj in (("summary", summary), ("results", result)):
            (out / f"{name}.json").write_text(
                json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
            )
        (out / "README.md").write_text(report, encoding="utf8")
        print(report.splitlines()[2])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT, help="Local clone with full Git history")
    parser.add_argument("--out", type=Path, default=ROOT / "dist/week4-working-tree")
    args = parser.parse_args()
    run(args.repo, args.out)
