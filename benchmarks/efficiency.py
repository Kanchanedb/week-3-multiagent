"""Exercise the delegated graph with a fixed shortlist and a simulated Exa transport."""

import json
from datetime import date
from unittest.mock import patch

import httpx

from benchmarks.retrieval import SCOPE
from marketlens.replay import ScriptedModel
from marketlens.search import ExaResearch
from marketlens.trajectory import Trajectory
from marketlens.workflow import run_research

RIVALS = ("Wrike", "Trello", "Smartsheet")


def comparisons(second="review.test", copied=False):
    rows = []
    for name in RIVALS:
        for index, host in enumerate(("guide.test", second)):
            text = (
                f"{name} supports project tracking and scheduling for teams in the US."
                if index and not copied
                else f"{name} offers project management for small teams in the United States."
            )
            rows.append(
                {"url": f"https://{host}/{name}/{index}", "title": f"Asana vs {name}", "highlights": [text]}
            )
    return rows


def _reply(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    if body["numResults"] == 10:
        return httpx.Response(200, json={"results": comparisons()})
    name = body["query"].split('"')[1]
    root = f"https://{name.lower()}.com/"
    row: dict = {"url": root + "features", "title": f"{name} product"}
    if "startPublishedDate" in body:
        row.update(
            url=root + "news",
            title=f"{name} launches planning boards",
            publishedDate=date.today().isoformat(),
            highlights=[f"{name} updates project management."],
        )
    elif "maxAgeHours" in body["contents"]:
        row.update(url=root + "pricing", title=f"{name} pricing")
        rate = "Core USD 12 per user per month billed annually."
        if name == "Wrike":
            rate = "### Core\nUSD 12\nper member per month billed annually\n1-10 Members"
        if name == "Smartsheet" and "text" not in body["contents"]:
            rate = "Billed yearly 1-10 Members, unlimited Contributors."
        if "text" in body["contents"]:
            row.update(text=rate)
        else:
            row.update(highlights=[rate])
    else:
        buyer = {
            "Trello": "Scheduling software designed specifically for small business owners.",
            "Asana": "Interactive Gantt charts for your team's projects.",
        }.get(name, f"{name} is built for small project teams.")
        row.update(highlights=[f"{name} supports Gantt charts for project tracking.", buyer])
    return httpx.Response(200, json={"results": [row]})


def evaluate() -> dict:
    """Require enough evidence for each field and a bounded number of actual HTTP attempts."""
    web = ExaResearch("synthetic-credential", follow_up=True)
    try:
        with (
            patch.object(httpx.HTTPTransport, "handle_request", side_effect=_reply) as transport,
            patch("marketlens.workflow.dotenv_values", return_value={}),
            Trajectory() as trace,
        ):
            brief = run_research(SCOPE, "deepagents", research=web, deep_model=ScriptedModel())
    finally:
        web.close()
    snapshot = trace.snapshot()
    metrics = snapshot["retrieval"]
    actors = metrics["by_agent"]
    counts = {
        name: actors.get(name, {}).get("attempted", 0)
        for name in ("competitor-discovery", "company-research", "research")
    }
    fields = {}
    for p in [brief.baseline, *brief.profiles]:
        if p is None:
            continue
        fields[p.candidate.name] = sum(
            (
                bool(p.pricing),
                bool(p.features),
                bool(p.positioning),
                bool(p.news),
                bool(p.requirement and p.requirement.status == "supported"),
            )
        )
    outcomes = next(e["details"].get("followups", {}) for e in snapshot["events"] if e["name"] == "verify")
    checks = snapshot["checks"]
    passed = (
        snapshot["status"] == "complete"
        and fields == dict.fromkeys(("Asana", *RIVALS), 5)
        and transport.call_count == metrics["attempted"] == 14
        and counts == {"competitor-discovery": 1, "company-research": 12, "research": 1}
        and outcomes == {"Smartsheet": {"field": "price", "resolved": True}}
        and bool(checks)
        and all(c["status"] == "pass" for c in checks)
    )
    return {
        "scope": "Synthetic comparison publishers, official pages and scripted model. No live calls.",
        "verified_fields": fields,
        "attempts": transport.call_count,
        "by_actor": counts,
        "followups": outcomes,
        "checks_passed": sum(c["status"] == "pass" for c in checks),
        "checks": len(checks),
        "passed": passed,
    }


if __name__ == "__main__":
    result = evaluate()
    print(json.dumps(result, indent=2, sort_keys=True))
    if not result["passed"]:
        raise SystemExit(1)
