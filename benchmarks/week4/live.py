"""Opt-in live evaluations using the reviewed inputs. May incur provider charges."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter_ns
from uuid import uuid4

from marketlens.models import ResearchRequest, RunPolicy
from marketlens.providers import DEFAULT_ROUTER, ModelRoute
from marketlens.runtime import RunControl
from marketlens.trajectory import Trajectory
from marketlens.workflow import ResearchError, run_research

from .__main__ import ROOT, dataset


def _save(folder: Path, name: str, data: dict) -> None:
    # Create private files even with the default shell umask. Never overwrite a prior run.
    with (folder / name).open("x", encoding="utf-8") as stream:
        (folder / name).chmod(0o600)
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def measure(row: dict, digest: str, folder: Path) -> dict:
    """Run one cold request. The measured interval excludes writing the diagnostic files."""
    req = ResearchRequest.model_validate(row["request"])
    policy = RunPolicy(
        search_provider=row["provider"], search_limit=row["limit"], deadline_seconds=120
    ).for_model(ModelRoute(provider="openrouter", model=DEFAULT_ROUTER))
    folder.mkdir(mode=0o700)
    started = datetime.now(UTC).isoformat()
    start = perf_counter_ns()
    control = RunControl(policy, cache=None)
    control.trajectory = Trajectory(retain_evidence=True)
    brief = None
    error = ""
    try:
        brief = run_research(req, mode="auto", control=control)
    except ResearchError as exc:
        error = "stopped"
        if str(exc).startswith(("No usable evidence", "Deep Agents found no usable")):
            error = "no_evidence"
        elif str(exc).startswith("Several companies share"):
            error = "ambiguous_company"
    except Exception as exc:
        error = "exception_" + type(exc).__name__
    elapsed = perf_counter_ns() - start
    progress = control.progress()
    metrics = control.metrics(set(), progress.searches, progress.model_calls)
    trace = control.trajectory.snapshot()
    evidence = control.trajectory.evidence_snapshot()
    _save(folder, "trace.json", trace)
    _save(folder, "evidence.json", evidence)
    if brief:
        _save(folder, "briefing.json", brief.model_dump(mode="json"))
    partial = brief and (not brief.profiles or (brief.usage and brief.usage.partial))
    summary = {
        "id": row["id"],
        "dataset_sha256": digest,
        "run_id": trace["run_id"],
        "accepted_utc": started,
        "elapsed_ns": elapsed,
        "request": req.model_dump(mode="json"),
        "requested": "auto",
        "provider": row["provider"],
        "limit": row["limit"],
        "deadline_seconds": policy.deadline_seconds,
        "executed": brief.mode if brief else None,
        "outcome": error or ("partial" if partial else "briefing"),
        "category": brief.inferred_category if brief else None,
        "rivals": len(brief.profiles) if brief else None,
        "candidates": [p.candidate.name for p in brief.profiles] if brief else [],
        "searches": progress.searches,
        "search_receipts": metrics.search_receipts,
        "tavily_credits": metrics.search_credits,
        "model_calls": progress.model_calls,
        "cache_hits": metrics.cache_hits,
        "retrieval_errors": sum(e["kind"] == "retrieval" and e["status"] == "error" for e in trace["events"]),
        "passages": len(evidence),
    }
    _save(folder, "summary.json", summary)
    if trace.get("simulated") or progress.searches > row["limit"] or metrics.cache_hits:
        raise RuntimeError("Invalid live measurement. Check the saved trace.")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True, help="Allow paid provider calls")
    parser.add_argument("cases", nargs="+", help="Explicit reviewed case IDs, each at most once")
    args = parser.parse_args()
    data, digest = dataset(reviewed=True)
    cases = {row["id"]: row for row in data["cases"]}
    if len(set(args.cases)) != len(args.cases) or not set(args.cases) <= cases.keys():
        parser.error("Specify distinct, valid Week 4 case IDs.")
    name = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    folder = ROOT / ".marketlens" / "evaluations" / name
    folder.mkdir(mode=0o700, parents=True)
    print(folder, flush=True)
    for case_id in args.cases:
        result = measure(cases[case_id], digest, folder / case_id)
        print(json.dumps(result), flush=True)
        if result["outcome"].startswith("exception_"):
            raise SystemExit("Unexpected error. Inspect the local trace.")


if __name__ == "__main__":
    main()
