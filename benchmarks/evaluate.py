"""Run the real graph over frozen inputs and score fixed development labels."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from marketlens.models import Briefing, Claim, Source
from marketlens.replay import ArchivedSearch, ScriptedModel
from marketlens.workflow import run_research

from .cases import Case, cases
from .scorecard import documents

MODES = ("auto", "deepagents")
DEFAULT_DIR = Path(__file__).resolve().parents[1] / "reports"


def replay(case: Case, mode: str, *, search_limit: int = 14) -> Briefing:
    if mode not in MODES:
        raise ValueError("Only closed offline routes are supported")
    archive = ArchivedSearch(case)
    archive.limit = search_limit
    brief = run_research(
        case.request,
        mode=mode,
        as_of=case.as_of,
        research=archive,
        deep_model=ScriptedModel() if mode == "deepagents" else None,
    )
    if not brief.usage:
        raise RuntimeError("Activity missing")
    brief.usage.simulated = True
    return brief


def sentence(source: Source, index: int) -> str:
    """Use fixed statement positions in the annotated corpus, independent of the extractor."""
    return re.split(r"(?<=[.!?])\s+", source.excerpt)[index].rstrip(".")


def score(case: Case, mode: str, brief: Briefing, *, search_limit: int = 14) -> dict:
    inputs = {s.id: s for s in case.sources}

    # Graphs re-key source IDs. Require identity of the complete cited page, including date.
    def identity(page: Source) -> tuple:
        return (page.kind, page.title, page.url, page.excerpt, page.published)

    by_page = {identity(s): s.id for s in case.sources}
    cited = {s.id: by_page.get(identity(s), "") for s in brief.sources}

    def matches(claim: Claim, source_id: str, text: str) -> bool:
        return (
            claim.text == text and len(claim.source_ids) == 1 and cited.get(claim.source_ids[0]) == source_id
        )

    target = case.request.company
    rivals = [p.candidate.name for p in brief.profiles]
    profiles = {p.candidate.name: p for p in brief.profiles}
    issues: list[str] = []
    if (
        brief.baseline
        and brief.baseline.candidate.name == target
        and brief.baseline.candidate.confidence == "unrated"
    ):
        profiles[target] = brief.baseline
    else:
        issues.append("Incorrect or missing unranked baseline")
    expected = set(case.labels) - {target}
    if set(rivals) != expected or len(rivals) != len(expected):
        issues.append("Incorrect shortlist")
    ordered = list(case.ordered_rivals)
    if ordered and rivals != ordered:
        issues.append("Incorrect rank order")
    if brief.request != case.request or brief.as_of != case.as_of:
        issues.append("Scope changed")
    if len(cited) != len(brief.sources) or not all(cited.values()):
        issues.append("Unknown, modified or duplicate citation ID")
    if brief.annual_costs:
        issues.append("Unjustified cost calculation")
    supported = {name for name in expected if case.labels[name].status == "supported"}
    for field in ("summary", "action"):
        lead_refs = {cited.get(i) for i in getattr(brief, field + "_ids")}
        text = getattr(brief, field)
        if (
            not {case.labels[name].feature for name in supported | {target}} <= lead_refs
            or {name for name in expected if name in text} != supported
        ):
            issues.append(f"{field} lead or product citations incorrect")
    usage = brief.usage
    if not usage or not usage.simulated:
        raise ValueError("Missing simulated activity")
    if (
        brief.mode != ("tavily" if mode == "auto" else "deepagents")
        or usage.partial
        or usage.searches > search_limit
        or usage.model_calls > usage.model_limit
        or (mode == "auto" and usage.model_calls)
        or (mode == "deepagents" and usage.delegations.get("company-research") != 4)
    ):
        issues.append("Unexpected route, incomplete work or exceeded budget")
    counts = Counter(
        ranks_correct=sum(actual == wanted for actual, wanted in zip(rivals, ordered, strict=False)),
        ranks_scored=len(ordered),
        events_found=0,
        events_expected=0,
        rivals_found=len(set(rivals) & expected),
        rivals_expected=len(expected),
        products=len(case.labels),
        returned=0,
        correct=0,
        available=0,
        recovered=0,
        withheld=0,
        absent=0,
        capability=0,
    )
    rows = []
    for name, label in case.labels.items():
        p = profiles.get(name)
        if not p:
            issues.append(f"{name} missing")
        if p and name != target:
            refs = [cited.get(i, "") for i in p.candidate.source_ids]
            if not refs or not all(
                ref
                and inputs[ref].kind == "discovery"
                and name in inputs[ref].title + " " + inputs[ref].excerpt
                for ref in refs
            ):
                issues.append(f"{name} discovery citation missing or incorrect")
        if label.caution == "conflict":
            ids = brief.routing.conflict_ids.get(name, []) if brief.routing else []
            if {cited.get(i) for i in ids} != {"p2", "conflict"}:
                issues.append(f"{name} conflicting offers lost")
        elif label.caution and (not p or label.caution not in p.comparability.lower()):
            issues.append(f"{name} comparison warning missing")
        requirement = p.requirement if p else None
        proof = []
        for key in label.proof:
            ref, number = key.split(":")
            proof.append((ref, sentence(inputs[ref], int(number))))
        if (
            requirement
            and requirement.status == label.status
            and len(requirement.evidence) == len(proof)
            and all(any(matches(c, ref, quote) for c in requirement.evidence) for ref, quote in proof)
        ):
            counts["capability"] += 1
        else:
            issues.append(f"{name} capability verdict or proof incorrect")

        row: dict = {
            "company": name,
            "status": requirement.status if requirement else "missing",
            "expected_status": label.status,
            "fields": {},
            "evidence": [
                {"text": cl.text, "sources": [cited.get(i) for i in cl.source_ids]}
                for cl in requirement.evidence
            ]
            if requirement
            else [],
            "comparison": p.comparability if p else "",
        }
        for field, ref, index in (
            ("pricing", label.price, 0),
            ("features", label.feature, 0),
            ("positioning", label.audience, 1),
            ("news", label.event, 0),
        ):
            value = getattr(p, field) if p else None
            claims = value if isinstance(value, list) else [value] if value else []
            allowed: set[str] = set()
            if ref:
                counts["available"] += 1
                page = inputs[ref]
                if field == "news":
                    if (
                        not page.published
                        or not 0 <= (case.as_of - page.published).days < case.request.news_days
                    ):
                        raise ValueError("Invalid news label")
                    counts["events_expected"] += 1
                    allowed = {sentence(page, 0)}
                else:
                    allowed = {sentence(page, index)}
            else:
                counts["absent"] += 1
            counts["returned"] += len(claims)
            hit = bool(ref and any(matches(c, ref, t) for c in claims for t in allowed))
            if field == "news" and hit:
                counts["events_found"] += 1
            counts["correct"] += int(hit)
            counts["recovered"] += int(hit)
            if not ref and p and not claims:
                counts["withheld"] += 1
            if len(claims) != int(bool(ref)) or (ref and not hit):
                issues.append(f"{name} {field} incorrect, extra or missing")
            row["fields"][field] = {
                "expected_source": ref or None,
                "returned": [
                    {"text": c.text, "sources": [cited.get(i) for i in c.source_ids]} for c in claims
                ],
            }
        rows.append(row)
    return {
        "company": target,
        "provenance": case.provenance,
        "as_of": str(case.as_of),
        "requested": mode,
        "executed": brief.mode,
        "searches": usage.searches,
        "model_calls": usage.model_calls,
        "rivals": rivals,
        "ordered_rivals": ordered or None,
        "capability": case.request.capability,
        "decision": {
            k: {"text": getattr(brief, k), "sources": [cited.get(i) for i in getattr(brief, refs)]}
            for k, refs in (
                ("summary", "summary_ids"),
                ("counterpoint", "counterpoint_ids"),
                ("action", "action_ids"),
                ("change_trigger", "change_ids"),
            )
        },
        "counts": dict(counts),
        "issues": issues,
        "products": rows,
    }


def evaluate() -> dict:
    inputs = cases()
    runs = [score(c, mode, replay(c, mode)) for mode in MODES for c in inputs]
    totals = {}
    for mode in MODES:
        total: Counter[str] = Counter()
        for run in runs:
            if run["requested"] == mode:
                total.update(run["counts"])
                total.update(
                    searches=run["searches"], model_calls=run["model_calls"], errors=len(run["issues"])
                )
        totals[mode] = dict(total)
    return {
        "scope": "Offline regression only. All activity simulated. No live accuracy or spending measured.",
        "inputs": {
            case.request.company: {
                page.id: {
                    "review_id": f"E{i:02d}",
                    "title": page.title,
                    "excerpt": page.excerpt,
                    "published": str(page.published) if page.published else None,
                    "kind": page.kind,
                }
                for i, page in enumerate(sorted(case.sources, key=lambda page: page.url), 1)
            }
            for case in inputs
        },
        "totals": totals,
        "runs": runs,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_DIR)
    parser.add_argument(
        "--check", action="store_true", help="Compare existing outputs without changing files"
    )
    args = parser.parse_args()
    result = evaluate()
    print(json.dumps(result["totals"], indent=2))
    for run in result["runs"]:
        for issue in run["issues"]:
            print(run["requested"], run["company"], issue)
    for name, content in documents(result).items():
        path = args.out / name
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf8") != content:
                raise SystemExit(f"Missing or stale report: {path}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf8")
    if any(run["issues"] for run in result["runs"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
