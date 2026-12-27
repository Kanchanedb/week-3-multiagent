"""Evaluate the observed path independently of the prose in the briefing."""

import re
from collections import Counter

from .comparison import Decision, all_claims, validate_decision
from .models import DEPTHS, Briefing, ResearchRequest

_TOPICS = {
    "discovery": "alternative alternatives compare comparison competitors vs rival rivals substitute substitutes workflow",
    "features": "feature features product workflow functionality support supports integration integrations capability capabilities limits",
    "pricing": "pricing price prices cost costs subscription plans plan fees renewal rate rates billing discount",
    "news": "release releases news launch update updates announces announced changelog recently",
}


def evaluate(
    events: list[dict], req: ResearchRequest, mode: str, brief: Briefing | None, *, truncated: bool = False
) -> list[dict[str, str]]:
    checks = []

    def check(name: str, status: str, detail: str):
        checks.append({"name": name, "status": status, "detail": detail})

    def group(kind: str, name: str = "") -> list[dict]:
        return [e for e in events if e["kind"] == kind and (not name or e["name"] == name)]

    inputs = group("input")
    nodes = group("node")
    tools = group("tool")
    lookups = group("retrieval")
    if truncated:
        check("Trace completeness", "warn", "Event limit reached. Later steps are missing.")
    if inputs and inputs[0]["status"] == "ok":
        preserved = not brief or brief.request == req
        check(
            "Input scope",
            "pass" if preserved else "fail",
            "Scope accepted."
            if not brief
            else "Submitted scope preserved."
            if preserved
            else "The briefing scope changed.",
        )
    elif inputs and inputs[0]["status"] == "rejected":
        check(
            "Input scope",
            "fail" if tools or nodes or lookups or group("model") else "warn",
            "Input rejected before research." if not nodes else "Rejected input reached research.",
        )
    else:
        check("Input scope", "skip", "No validated provider scope recorded.")

    allowed = Counter(
        (e["parent"], e["subject"], e["name"], e["details"].get("turn"), tool)
        for e in group("model")
        for tool in e["details"].get("authorized", [])
    )
    dispatched = Counter(
        (e["parent"], e["subject"], e["details"]["actor"], e["details"]["turn"], e["name"]) for e in tools
    )
    blocked = len(group("guard")) + sum(e["status"] == "rejected" for e in tools)
    invalid = sum((dispatched - allowed).values())
    skipped = sum((allowed - dispatched).values())
    if allowed or tools or blocked:
        check(
            "Tool permissions",
            "fail" if invalid else "warn" if skipped or blocked else "pass",
            f"{len(tools)} dispatches · {invalid} unmatched · {skipped} unexecuted · {blocked} blocked actions or batches.",
        )
    else:
        check("Tool permissions", "skip", "No agent tools requested.")

    assignments = group("assignment")
    if assignments:
        parents = {e["id"]: e for e in assignments + tools}
        misplaced = 0
        for tool in tools:
            actor = tool["details"]["actor"]
            parent = parents.get(tool["parent"], {})
            if parent.get("subject") != tool["subject"]:
                misplaced += 1
            elif actor == "supervisor":
                target = tool["details"].get("args", {}).get("subagent_type")
                if parent["kind"] != "assignment" or (tool["name"] == "task" and target != parent["name"]):
                    misplaced += 1
            elif parent["name"] != "task" or parent["details"].get("args", {}).get("subagent_type") != actor:
                misplaced += 1
        check(
            "Assignment boundaries",
            "fail" if misplaced else "pass",
            f"{len(assignments)} specialist assignments · {misplaced} calls outside their assigned role or company.",
        )

    # A review flag, never a semantic relevance judgment. The graph adds company and market terms.
    terms = set(re.findall(r"\w{3,}", f"{req.industry} {req.capability} {req.company}".lower()))
    scoped = [
        e for e in tools if e["name"].startswith("search_") and e["details"].get("args", {}).get("query")
    ]
    weak = []
    for e in scoped:
        words = set(re.findall(r"\w+", e["details"]["args"]["query"].lower()))
        topic = e["name"].removeprefix("search_")
        if not words.intersection(terms | set(_TOPICS.get(topic, "").split())):
            weak.append(str(e["id"]))
    if scoped:
        check(
            "Search topic overlap",
            "warn" if weak else "pass",
            "Review tool events " + ", ".join(weak) + ". No recognized topic or scope terms."
            if weak
            else f"{len(scoped)} agent queries share terms with their topic or scope.",
        )

    failed = [e for e in events if e["status"] in {"failed", "unfinished", "blocked"}]
    if failed:
        check("Interrupted steps", "warn", "Review events " + ", ".join(str(e["id"]) for e in failed) + ".")
    if not brief:
        check("Completion", "fail", "Run ended without a briefing.")
        return checks
    check(
        "Completion",
        "warn" if brief.usage and brief.usage.partial else "pass",
        "Partial briefing." if brief.usage and brief.usage.partial else "Briefing produced.",
    )
    stages = ["discover", "research", "screen", "analysis", "verify", "route"]
    route = group("node", "route")
    targets = route[0]["details"].get("targets", {}) if route else {}
    if targets:
        stages += ["investigate", "reconcile"]
    stages += ["compile"]
    positions = [stages.index(e["name"]) if e["name"] in stages else -1 for e in nodes]
    actual_targets = {e["subject"]: e["details"].get("topic") for e in group("node", "investigate")}
    correct = (
        positions == sorted(positions)
        and set(positions) == set(range(len(stages)))
        and targets == actual_targets
    )
    check(
        "Graph order",
        "pass" if correct else "fail",
        " → ".join(stages) if correct else "A stage or follow-up differs from the routing plan.",
    )
    ceiling = req.max_depth if mode == "auto" else mode
    depths: dict[str, str] = dict(DEPTHS.items())
    pinned = mode == "auto" or mode == brief.mode
    within = (
        pinned
        and brief.mode in depths
        and ceiling in depths
        and list(depths).index(brief.mode) <= list(depths).index(ceiling)
        and (not targets or req.follow_up)
    )
    check(
        "Routing",
        "pass" if within else "fail",
        f"{depths.get(brief.mode, brief.mode)} · {len(targets)} planned follow-ups · {depths.get(ceiling, ceiling)} ceiling.",
    )

    discovered = group("node", "discover")
    scheduled = [req.company, *discovered[0]["details"]["rivals"]] if discovered else []
    workers = [e["subject"] for e in group("node", "research")]
    check(
        "Worker coverage",
        "pass" if sorted(workers) == sorted(scheduled) and scheduled else "fail",
        f"{len(workers)} workers for {len(scheduled)} expected subjects.",
    )
    screen = group("node", "screen")
    kept = screen[0]["details"].get("kept", {}) if screen else {}
    analyses = group("node", "analysis")
    assigned = [e["subject"] for e in analyses]
    isolated = sorted(assigned) == sorted(kept) and all(
        e["details"].get("profile") == e["subject"] and e["details"].get("inputs") == kept[e["subject"]]
        for e in analyses
    )
    check(
        "Evidence handoffs",
        "pass" if isolated else "fail",
        f"{len(analyses)} analysis packets match screened inputs."
        if isolated
        else "Missing, duplicated or mixed analysis packets.",
    )
    # Coverage counts scheduled nodes. An intact handoff can still be empty.
    # A discovery hit for the target cannot stand in for product research.
    missing_packets = sorted(name for name, ids in kept.items() if not ids)
    if kept:
        check(
            "Screened evidence",
            "warn" if missing_packets else "pass",
            f"{len(kept) - len(missing_packets)}/{len(kept)} initial analysis packets contain evidence."
            + (" Empty for " + ", ".join(missing_packets) + "." if missing_packets else ""),
        )
    if group("assignment", "comparative-analysis"):
        accepted = [e for e in group("tool", "submit_comparison") if e["status"] == "ok"]
        valid = False
        if len(accepted) == 1 and brief.baseline:
            try:
                choice = Decision.model_validate(accepted[0]["details"].get("args"))
                validate_decision(choice, brief.baseline, brief.profiles)
                valid = True
            except ValueError:
                pass
        check(
            "Comparison evidence",
            "pass" if valid else "fail" if accepted else "warn",
            "One supported comparison submitted."
            if valid
            else "Inspect duplicate or unsupported accepted comparisons."
            if accepted
            else "Comparison delegated without an accepted submission.",
        )
    approved = {s: set(ids) for s, ids in kept.items()}
    for e in group("node", "investigate"):
        approved.setdefault(e["subject"], set()).update(e["details"].get("source_ids", []))
    wrong = sum(
        not set(claim.source_ids) <= approved.get(profile.candidate.name, set())
        for profile in [brief.baseline, *brief.profiles]
        if profile
        for claim in all_claims(profile)
    )
    cited = set(brief.summary_ids + brief.action_ids + brief.counterpoint_ids + brief.change_ids)
    missing = len(cited - {s.id for s in brief.sources})
    check(
        "Citation ownership",
        "fail" if wrong or missing else "pass",
        f"{wrong} product claims outside assigned evidence · {missing} unresolved decision references.",
    )
    rejected = sum(e["details"].get("rejected", 0) for e in group("verification"))
    if rejected:
        check("Claim verification", "warn", f"{rejected} unsupported selections removed.")
    if usage := brief.usage:
        exceeded = (
            usage.tool_calls > usage.tool_limit
            or usage.searches > usage.search_limit
            or usage.model_calls > usage.model_limit
        )
        check(
            "Request limits",
            "fail" if exceeded else "pass",
            f"{usage.searches}/{usage.search_limit} search requests · {usage.model_calls}/{usage.model_limit} model calls · {usage.tool_calls}/{usage.tool_limit} tools.",
        )
        observed = sum(
            bool(e["details"].get("attempted") or e["details"].get("provider") == "archive") for e in lookups
        )
        turns = len(group("model"))
        if observed != usage.searches or len(tools) != usage.tool_calls or turns != usage.model_calls:
            check(
                "Activity accounting",
                "warn",
                f"{observed} observed searches, {turns} model steps and {len(tools)} tools. Compare with the request ledger.",
            )
    return checks
