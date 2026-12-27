"""Check MarketLens trajectories on fixed offline evidence and a deliberately wrong tool query."""

import argparse
import json
from collections import Counter, defaultdict
from unittest.mock import patch

from marketlens.autonomous import COMPARE, DISCOVER, RESEARCH
from marketlens.replay import ScriptedModel
from marketlens.trajectory import Trajectory

from .cases import Case, cases
from .evaluate import MODES, replay, score

# Both discovery excerpts are required to reproduce the ranking for each fixed case.
_DISCOVERY = {
    "Asana": {"alternatives", "gantt"},
    "Shopify": {"alternatives", "comparison"},
    "Airbnb": {"alternatives", "comparison"},
}
# These results are deliberately returned. Exclude them from the final claims.
_NEGATIVES = {
    "Asana": {},
    "Shopify": {
        ("BigCommerce", "news"): "n2",  # Stale
        ("WooCommerce", "pricing"): "p3",  # Promotional blog
        ("WooCommerce", "news"): "n3",  # Future
    },
    "Airbnb": {("Agoda", "news"): "n3"},  # Undated
}
_TOPICS = {"pricing": "annual billing", "features": "workflow dependencies", "news": "product releases"}


def _metrics(hits: int, judged: int, relevant: int, unjudged: int) -> dict:
    return {
        "hits": hits,
        "judged": judged,
        "relevant": relevant,
        "unjudged": unjudged,
        "precision_pct": round(100 * hits / judged, 2) if judged else None,
        "recall_pct": round(100 * hits / relevant, 2) if relevant else None,
    }


def _totals(rows: list[dict]) -> dict:
    counts = {k: sum(row[k] for row in rows) for k in ("hits", "judged", "relevant", "unjudged")}
    return _metrics(**counts)


def labeled_retrieval(case: Case, lookups: list[dict]) -> dict:
    """Count unique (subject, topic, source ID) matches. Unknown IDs fail the fixture separately."""
    target = case.request.company
    gold = {(target, "discovery"): _DISCOVERY[target]}
    for name, label in case.labels.items():
        gold[name, "features"] = {v for v in (label.feature, label.audience) if v}
        gold[name, "news"] = {label.event} if label.event else set()
        # Both offers are needed to identify the conflict, even though the price must be withheld.
        gold[name, "pricing"] = (
            {"p2", "conflict"} if label.caution == "conflict" else ({label.price} if label.price else set())
        )

    negatives = _NEGATIVES[target]
    known = set.union(*gold.values(), set(negatives.values()))
    found: dict[tuple[str, str], list[str]] = defaultdict(list)
    for event in lookups:
        found[event["subject"], event["name"]].extend(event["details"].get("source_ids", []))

    rows = []
    for subject, topic in sorted(gold.keys() | found.keys()):
        key = subject, topic
        needed = gold.get(key, set())
        ids = found[key]
        unique = set(ids)
        expected = needed | ({negatives[key]} if key in negatives else set())
        rows.append(
            {
                "subject": subject,
                "topic": topic,
                **_metrics(len(needed & unique), len(known & unique), len(needed), len(unique - known)),
                "missing": sorted(needed - unique),
                "irrelevant": sorted((unique & known) - needed),
                "unknown": sorted(unique - known),
                "fixture_matches": Counter(ids) == Counter(expected),
            }
        )
    return {**_totals(rows), "by_subject_topic": rows}


def assess(case: Case, mode: str) -> dict:
    """Compare unordered parallel calls to independent expectations for the scripted routes."""
    with Trajectory() as trace:
        brief = replay(case, mode)
    snapshot = trace.snapshot()
    final = score(case, mode, brief)
    events = snapshot["events"]
    target = case.request.company
    deep = mode == "deepagents"
    lookups = [e for e in events if e["kind"] == "retrieval"]
    tools = [(e["subject"], e["name"], e["details"].get("args", {})) for e in events if e["kind"] == "tool"]
    retrieval = labeled_retrieval(case, lookups)
    tasks = Counter([(DISCOVER, target), (COMPARE, target), *((RESEARCH, name) for name in case.labels)])
    phrases = ("direct alternatives", "workflow comparison") if deep else ("alternatives", "comparisons")
    expected = Counter((target, "discovery", q) for q in phrases)
    expected.update((name, kind, q if deep else "") for name in case.labels for kind, q in _TOPICS.items())
    queries = Counter((e["subject"], e["name"], e["details"].get("query")) for e in lookups)
    calls = Counter((s, t[7:], args.get("query")) for s, t, args in tools if t.startswith("search_"))
    expected_tools = Counter("search_" + kind for _, kind, _ in expected.elements())
    expected_tools.update(write_todos=1, task=6, read_source=4, save_note=4, submit_comparison=1)
    reads = Counter(
        (s, t, args.get("source_id")) for s, t, args in tools if t in ("read_source", "save_note")
    )
    wanted_reads = Counter(
        (s, t, label.feature) for s, label in case.labels.items() for t in ("read_source", "save_note")
    )
    proposals = [args for _, t, args in tools if t == "submit_comparison"]
    lead = next(name for name, label in case.labels.items() if name != target and label.status == "supported")
    # The graph prefixes local IDs per subject. Resolve them against the original pages.
    originals = {
        s.id: p.id for s in brief.sources for p in case.sources if s.model_copy(update={"id": p.id}) == p
    }
    runtime = snapshot["checks"]
    inputs = [e["details"] for e in events if e["kind"] == "input"]
    subjects = Counter(case.labels.keys())
    checks = {
        "input": len(inputs) == 1
        and inputs[0].get("request") == case.request.model_dump(mode="json")
        and inputs[0].get("mode") == mode,
        "trace": snapshot["status"] == "complete"
        and snapshot["simulated"]
        and not snapshot["truncated"]
        and snapshot["retrieval"].get("queries") == len(lookups)
        and all(e["status"] == "ok" for e in events)
        and sum(e["kind"] == "model" for e in events) == final["model_calls"] == (17 if deep else 0),
        "workers": all(
            Counter(e["subject"] for e in events if e["kind"] == kind and e["name"] == name) == subjects
            for kind, name in (("node", "research"), ("node", "analysis"), ("verification", "claims"))
        ),
        "runtime": any(c["status"] == "pass" for c in runtime)
        and not any(c["status"] == "fail" for c in runtime),
        "queries": queries == expected and calls == (expected if deep else Counter()),
        "retrieval": all(row["fixture_matches"] for row in retrieval["by_subject_topic"]),
        "assignments": Counter((e["name"], e["subject"]) for e in events if e["kind"] == "assignment")
        == (tasks if deep else Counter()),
        "delegation": Counter((args.get("subagent_type"), s) for s, t, args in tools if t == "task")
        == (tasks if deep else Counter()),
        "tools": Counter(t for _, t, _ in tools) == (expected_tools if deep else Counter()),
        "references": reads == (wanted_reads if deep else Counter())
        and "Check the buyer workflow." not in brief.model_dump_json(),
        "comparison": len(proposals) == int(deep)
        and all(
            p.get("lead") == lead
            and originals.get(p.get("rival_feature_id")) == case.labels[lead].feature
            and originals.get(p.get("baseline_feature_id")) == case.labels[target].feature
            and originals.get(p.get("news_id")) == case.labels[lead].event
            for p in proposals
        ),
        "briefing": not final["issues"],
    }
    return {
        "company": target,
        "provenance": case.provenance,
        "mode": mode,
        "checks": checks,
        "failed": [name for name, ok in checks.items() if not ok],
        "runtime_checks": runtime,
        "unexpected_queries": list((queries - expected).elements()),
        "briefing_issues": final["issues"],
        "labeled_retrieval": retrieval,
    }


class _WrongQuery(ScriptedModel):
    """The archive selects by company and topic, so even an unrelated phrase returns the same page."""

    def next_calls(self, messages, names):
        calls = super().next_calls(messages, names)
        if any('"subject": "ClickUp"' in m.text for m in messages if m.text.startswith("Assignment data")):
            return [
                (tool, {"query": "office furniture"} if tool == "search_features" else args)
                for tool, args in calls
            ]
        return calls


def evaluate() -> dict:
    fixtures = cases()
    runs = [assess(case, mode) for case in fixtures for mode in MODES]
    with patch("benchmarks.evaluate.ScriptedModel", _WrongQuery):
        control = assess(next(c for c in fixtures if c.request.company == "Asana"), "deepagents")
    warned = any(
        c["name"] == "Search topic overlap" and c["status"] == "warn" for c in control["runtime_checks"]
    )
    caught = (
        warned
        and control["failed"] == ["queries"]
        and control["unexpected_queries"] == [("ClickUp", "features", "office furniture")]
    )
    return {
        "scope": "Offline only. Fixed excerpts and scripted model responses. The two routes share inputs.",
        "runs": runs,
        "by_mode": {
            mode: _totals([run["labeled_retrieval"] for run in runs if run["mode"] == mode]) for mode in MODES
        },
        "negative_control": {"detected": caught, "runtime_warning": warned, **control},
        "passed": caught and not any(run["failed"] for run in runs),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Include checks and per-subject retrieval scores")
    args = parser.parse_args()
    result = evaluate()
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(result["scope"])
        for run in result["runs"]:
            metrics = run["labeled_retrieval"]
            status = "FAIL " + ", ".join(run["failed"]) if run["failed"] else "PASS"
            print(
                f"{run['company']} · {run['mode']} · {status} · "
                f"precision {metrics['hits']}/{metrics['judged']} · recall {metrics['hits']}/{metrics['relevant']}"
            )
        for mode, total in result["by_mode"].items():
            print(f"{mode} · labeled precision {total['precision_pct']}% · recall {total['recall_pct']}%")
        print("Off-topic search control ·", "PASS" if result["negative_control"]["detected"] else "FAIL")
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
