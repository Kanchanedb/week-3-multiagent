"""Reproduce the paired experiment without checking out a branch or using any provider."""

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from pathlib import Path

from .review_report import reviewed_report, validate_review
from .summary import summarize
from .view import render

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).with_name("cases.json")
REVISIONS = {
    "baseline": "75ae658cff43d1922d3de9f34bdb069b38952592",
    "improved": "fc66274491ef0d9142c991db9c4bd0fa90dfd6db",
}
MIX = {"happy": 15, "edge": 9, "known_failure": 4, "adversarial": 2}


def dataset(reviewed: bool = False) -> tuple[dict, str]:
    raw = (DATA.with_name("cases-v1.1.0.json") if reviewed else DATA).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    data = json.loads(raw)
    rows = data["cases"]
    if Counter(row["scenario"] for row in rows) != MIX or {row["id"] for row in rows} != {
        f"W4-{i:02}" for i in range(1, 31)
    }:
        raise ValueError("Expected 30 unique IDs and the agreed case mix")
    unique = {
        json.dumps([row[k] for k in ("request", "limit", "provider", "fixtures")], sort_keys=True)
        for row in rows
    }
    if len(unique) != len(rows):
        raise ValueError("Duplicate input, budget and evidence")
    if reviewed:
        validate_review(data, digest, DATA.read_bytes())
    return data, digest


def export(repo: Path, revision: str, target: Path) -> None:
    # Only the pinned source and sample are loaded. Never copy a local .env or someone's runs.
    args = ["git", "-C", str(repo), "archive", revision, "marketlens", "samples/asana.json"]
    bundle = subprocess.run(args, capture_output=True)
    if bundle.returncode:
        raise SystemExit(f"Full project Git history required for {revision}. Use the saved report offline.")
    with tarfile.open(fileobj=io.BytesIO(bundle.stdout)) as archive:
        for entry in archive:
            if entry.isfile() and entry.name.endswith((".py", ".json")):
                archive.extract(entry, target, filter="data")


def run(repo: Path, out: Path, reviewed: bool = False) -> None:
    data, digest = dataset(reviewed)
    previous = out / "results.json"
    if previous.exists() and json.loads(previous.read_bytes()).get("dataset_sha256") != digest:
        raise ValueError("Choose a separate output directory for each dataset version")
    versions = {key: rev[:7] for key, rev in REVISIONS.items()}
    records = []
    for case in data["cases"]:
        records.append(
            {
                "id": case["id"],
                "scenario": case["scenario"],
                "company": case["request"]["company"],
                "question": case["name"],
                "origin": case["origin"],
                "expected": case["review"]["reviewed_reference"] if reviewed else case["expected"]["reason"],
            }
        )

    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        # The child imports the frozen app first, with the identical evaluator for each release.
        for label, rev in REVISIONS.items():
            tree = temp / label
            export(repo, rev, tree)
            command = [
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
                rev,
                "reviewed" if reviewed else "original",
            ]
            env = {
                k: os.environ[k] for k in ("SYSTEMROOT", "PATH", "TMPDIR", "TEMP", "TMP") if k in os.environ
            }
            subprocess.run(command, cwd=tree, env=env, check=True)
            scores = json.loads((temp / f"{label}.json").read_text())
            for row in records:
                row[label] = scores[row["id"]]
            print(f"{label} {rev[:7]}: {sum(r[label]['passed'] for r in records)}/30 passed", flush=True)
        if dataset(reviewed)[1] != digest:
            raise ValueError("Input changed during evaluation")
        result = {
            "dataset_sha256": digest,
            "dataset_version": data["version"],
            "versions": versions,
            "commits": REVISIONS,
            "simulated": True,
            "human_review": data.get("human_review", "pending"),
            "cases": records,
        }
        (out / "traces").mkdir(parents=True, exist_ok=True)
        for path in (temp / "traces").glob("*.json"):
            (out / "traces" / path.name).write_bytes(path.read_bytes())
        (out / "results.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
        )

        if reviewed:
            reviewed_report(data, result, out)
        else:
            (out / "summary.json").write_text(
                json.dumps(summarize(records), indent=2) + "\n", encoding="utf8"
            )
        render(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT, help="Local clone with full Git history")
    parser.add_argument("--reviewed", action="store_true", help="Score the 30 human-reviewed v1.1.0 cases")
    parser.add_argument(
        "--out",
        type=Path,
        help="Output folder. Defaults to dist/week4 or dist/week4-v1.1.0 with --reviewed",
    )
    args = parser.parse_args()
    output = args.out or ROOT / "dist" / ("week4-v1.1.0" if args.reviewed else "week4")
    run(args.repo, output, args.reviewed)


if __name__ == "__main__":
    main()
