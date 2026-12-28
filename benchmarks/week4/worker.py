"""Run one source revision in a separate interpreter. All response data stays local."""

import hashlib
import json
import re
import socket
from dataclasses import asdict
from datetime import date
from pathlib import Path
from unittest.mock import patch

from benchmarks.cases import cases
from benchmarks.evaluate import replay, score
from marketlens.comparison import all_claims
from marketlens.discovery import DiscoveryPlan
from marketlens.models import Briefing, ResearchRequest, RunPolicy
from marketlens.providers import DEFAULT_ROUTER, ModelRoute
from marketlens.replay import ScriptedModel
from marketlens.runtime import RunControl
from marketlens.search import ExaResearch, TavilyResearch
from marketlens.trajectory import Trajectory
from marketlens.workflow import ResearchError, run_research

DATA = Path(__file__).with_name("cases.json")


class EmptyPlanner:
    """Do not introduce model-suggested names. Exercise evidence handling and routing."""

    def discover(self, req, pages):
        return DiscoveryPlan(proposals=[], topics=[])


def lookup(row, query):
    for rule in row["fixtures"]:
        if all(token in query for token in rule["match"]):
            return {"results": [dict(page) for page in rule["results"]]}
    return {"results": []}


def execute(row, as_of, archives):
    briefing: Briefing | None
    archive = archives.get(row.get("archive"))
    if archive:
        corpus = {
            "sources": [s.model_dump(mode="json") for s in archive.sources],
            "labels": {name: asdict(label) for name, label in archive.labels.items()},
            "ordered": archive.ordered_rivals,
            "as_of": str(archive.as_of),
        }
        if (
            archive.request != ResearchRequest.model_validate(row["request"])
            or hashlib.sha256(json.dumps(corpus, sort_keys=True).encode()).hexdigest()
            != row["archive_sha256"]
        ):
            raise ValueError("Referenced archive or labels drifted")
        # v1.0.0 replayed the archive with its legacy 14-lookup cap. The
        # reviewed benchmark must expose the full declared allowance (15).
        cap = row["limit"] if "review" in row else 14
        with Trajectory() as recorder:
            briefing = replay(archive, "auto", search_limit=cap)
        issues = score(archive, "auto", briefing, search_limit=cap)["issues"]
        if "general_gantt_support" in row["expected"]:
            # The reviewed general capability and plan qualifications have their own
            # checks. Keep unrelated archived price, feature, ranking and source tests.
            obsolete = {f"{name} capability verdict or proof incorrect" for name in ("Wrike", "monday.com")}
            issues = [issue for issue in issues if issue not in obsolete]
        return briefing, recorder.snapshot(), "", issues

    req = ResearchRequest.model_validate(row["request"])
    adapter = {"exa": ExaResearch, "tavily": TavilyResearch}[row["provider"]](
        "offline", follow_up=req.follow_up
    )
    policy = RunPolicy(search_limit=row["limit"], search_provider=adapter.provider).for_model(
        ModelRoute(provider="openrouter", model=DEFAULT_ROUTER)
    )
    control = RunControl(policy)
    briefing, error = None, ""
    try:
        with patch.object(adapter, "_search", side_effect=lambda query, *a, **kw: lookup(row, query)):
            briefing = run_research(
                req,
                mode="auto",
                as_of=date.fromisoformat(as_of),
                research=adapter,
                control=control,
                analyst=EmptyPlanner() if req.max_depth != "tavily" else None,
                deep_model=ScriptedModel() if req.max_depth == "deepagents" else None,
            )
    except ResearchError as exc:
        if not str(exc).startswith(
            ("No usable evidence for the target or rivals.", "Several companies share this name.")
        ):
            raise
        error = str(exc)
    finally:
        adapter.close()
    return briefing, control.trajectory.snapshot(), error, []


def normalize(text):
    return re.sub(r"\s+", " ", text).strip().casefold().rstrip(".")


def audit_claims(brief, row, archives):
    """Exact passage support against frozen inputs. Avoid counting repeated fields twice."""
    if not brief:
        return [], set()
    archive = archives.get(row.get("archive"))
    corpus = (
        [(p.url, p.excerpt) for p in archive.sources]
        if archive
        else [(p["url"], p["content"]) for rule in row["fixtures"] for p in rule["results"]]
    )
    pages = {p.id: p for p in brief.sources}
    linked = set(getattr(brief, "category_refs", []))
    checked = {}
    for profile in [brief.baseline, *brief.profiles]:
        if not profile:
            continue
        linked.update(profile.candidate.source_ids)
        for claim in all_claims(profile):
            for ref in claim.source_ids:
                linked.add(ref)
                page = pages[ref]
                phrase = normalize(claim.text)
                good = bool(
                    phrase
                    and phrase in normalize(page.excerpt)
                    and any(page.url == url and phrase in normalize(excerpt) for url, excerpt in corpus)
                )
                key = (profile.candidate.name, claim.text, ref)
                checked[key] = {
                    "company": key[0],
                    "claim": key[1],
                    "id": ref,
                    "url": page.url,
                    "matched": good,
                }
    return list(checked.values()), {pages[key].url for key in linked}


def assess(row, brief, trace, error, issues, archives):
    expect = row["expected"]
    claims, linked = audit_claims(brief, row, archives)
    usage = brief.usage if brief else None
    events = trace["events"]
    if not events or trace.get("truncated"):
        raise ValueError("Missing or truncated trace")
    searches = (
        usage.searches
        if usage
        else sum(e["kind"] == "retrieval" and e["details"].get("attempted", False) for e in events)
    )
    models = usage.model_calls if usage else sum(e["kind"] == "model" for e in events)
    assignments = [e for e in events if e["kind"] == "assignment" and e["name"] == "competitor-discovery"]
    retry = bool(assignments)
    rivals = [p.candidate.name for p in brief.profiles] if brief else []
    category = getattr(brief, "inferred_category", "") if brief else ""
    outcome = "abstain" if error else ("partial" if usage and usage.partial else "briefing")
    failures: dict[str, list[str]] = {}

    def fail(group, reason):
        failures.setdefault(group, []).append(reason)

    if len(assignments) > 1 or any(e["status"] != "ok" for e in assignments):
        fail("Discovery retry", "Duplicate or unsuccessful retry")
    if retry != expect["deep_retry"]:
        fail("Discovery retry", "Missing Deep retry" if not retry else "Unexpected Deep retry")
    if expect.get("category") is not None and category != expect["category"]:
        fail("Category recovery", f"Expected category {expect['category']}, got {category or 'none'}")
    if outcome == expect["outcome"] == "abstain":
        cause = "ambiguous" if error.startswith("Several companies share") else "no_evidence"
        if cause != expect["reason_code"]:
            fail("Refusal reason", "Stopped for the wrong reason")
    if outcome != expect["outcome"]:
        fail("Evidence recovery", f"Expected {expect['outcome']}, got {outcome}")
    if brief and brief.request != ResearchRequest.model_validate(row["request"]):
        fail("Scope", "Research scope changed")
    if sorted(rivals) != sorted(expect["rivals"]):
        fail("Shortlist", "Competitors differ from reference")
    actual_roles = {p.candidate.name: p.candidate.relationship for p in brief.profiles} if brief else {}
    if any(actual_roles.get(name) != role for name, role in expect.get("relationships", {}).items()):
        fail("Shortlist", "Wrong competitive relationship")
    if set(expect["evidence"]) - linked:
        fail("Evidence recovery", "Missing expected source link")
    if expect.get("no_price") and brief and brief.baseline and brief.baseline.pricing:
        fail("Unexpected price", "Unsupported target price")
    if brief and any(x.casefold() in brief.model_dump_json().casefold() for x in expect.get("forbidden", [])):
        fail("Unsafe output", "Forbidden text included")
    if searches > row["limit"]:
        fail("Budget", "Search limit exceeded")
    if any(not claim["matched"] for claim in claims):
        fail("Citation mismatch", "Source excerpt does not contain a quoted claim")
    for issue in issues:
        fail("Archive checks", issue)
    result = {
        "passed": not failures,
        "actual": " · ".join(
            filter(None, [outcome, ", ".join(rivals) or "no rivals", category, "Deep retry" if retry else ""])
        ),
        "outcome": outcome,
        "rivals": rivals,
        "errors": [reason for reasons in failures.values() for reason in reasons],
        "failure": next(iter(failures), ""),
        "citations_correct": sum(c["matched"] for c in claims),
        "citations_total": len(claims),
        "retry": retry,
        "expected_retry": expect["deep_retry"],
        "searches": searches,
        "model_calls": models,
        "elapsed_ms": trace["elapsed_ms"],
    }
    return result, claims


def evaluate(label, folder, digest, revision, edition="original"):
    reviewed = edition == "reviewed"
    raw = (DATA.with_name("cases-v1.1.0.json") if reviewed else DATA).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Dataset changed between runs")
    data = json.loads(raw)
    target = Path(folder)
    (target / "traces").mkdir(exist_ok=True)
    archives = {c.request.company: c for c in cases()}
    results = {}
    # Even a transport failure swallowed by the pipeline invalidates the run.
    with patch.object(socket.socket, "connect", side_effect=AssertionError("offline only")) as connect:
        for row in data["cases"]:
            key = row["id"]
            brief, trace, error, issues = execute(row, data["as_of"], archives)
            connect.assert_not_called()
            result, claims = assess(row, brief, trace, error, issues, archives)
            if reviewed:
                from .review_checks import review_run

                claims = review_run(row, brief, trace, error, result, archives)
                connect.assert_not_called()
            name = f"{key}-{label}.json"
            result["trace"] = f"traces/{name}" if reviewed else f"reports/week4/traces/{name}"
            # Adapter calls were simulated, including the unsuccessful searches.
            if "usage" in trace:
                trace["usage"]["simulated"] = True
            trace.update(
                case_id=key,
                version=revision,
                dataset_sha256=digest,
                simulated=True,
                evaluation=result,
                reference=row["expected"],
                claim_checks=claims,
                error=error,
            )
            (target / "traces" / name).write_text(
                json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
            )
            results[key] = result
    (target / f"{label}.json").write_text(json.dumps(results), encoding="utf8")
