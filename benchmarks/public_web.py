"""Run one public, keyless Quick Scan. Never read an account key or initialize a model."""

import argparse
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from marketlens.models import Briefing, ResearchRequest, RunPolicy
from marketlens.report import render_markdown
from marketlens.runtime import RunControl
from marketlens.search import TavilyResearch
from marketlens.workflow import ResearchError, run_research

SCOPES = {
    "asana": ResearchRequest(
        max_depth="tavily",
        audience="small project teams",
        seats=10,
        capability="Gantt charts",
        objective="strategy",
        detailed_recommendations=True,
    ),
    "shopify": ResearchRequest(
        company="Shopify",
        industry="ecommerce platforms",
        audience="small merchants",
        region="Canada",
        capability="inventory tracking",
        max_depth="tavily",
        objective="comparison",
    ),
    "airbnb": ResearchRequest(
        company="Airbnb",
        industry="vacation rental marketplace",
        audience="families",
        region="United Kingdom",
        capability="cancellation filters",
        max_depth="tavily",
        objective="comparison",
    ),
}


def public_scan(scope: ResearchRequest) -> Briefing:
    if scope.follow_up or scope.max_depth != "tavily":
        raise ValueError("Public validation allows one search pass without model access.")
    provider = TavilyResearch("", keyless=True)
    control = RunControl(RunPolicy(limit_usd=Decimal("0")))
    try:
        report = run_research(scope, mode="tavily", research=provider, control=control)
    except ResearchError as exc:
        raise ResearchError(f"{exc} {provider.attempts} public search attempts. No account calls.") from None
    finally:
        provider.close()
    usage = report.usage
    if (
        not usage
        or not usage.metrics
        or usage.model_calls
        or usage.metrics.keyless_searches != usage.searches
    ):
        raise RuntimeError("Missing or inconsistent public usage records.")
    report.methodology = (
        "Live public Tavily search without account access. No model used. "
        "Results are automated and require review. " + report.methodology
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("company", choices=SCOPES)
    parser.add_argument(
        "--out", type=Path, required=True, help="Use a new local folder for the draft and source excerpts."
    )
    args = parser.parse_args()
    args.out.mkdir(exist_ok=False, parents=True)
    started = perf_counter()
    try:
        report = public_scan(SCOPES[args.company])
    except ResearchError as exc:
        parser.exit(1, f"Public research stopped after {perf_counter() - started:.2f}s. {exc}\n")
    (args.out / "draft.json").write_text(report.model_dump_json(indent=2) + "\n", encoding="utf8")
    (args.out / "draft.md").write_text(render_markdown(report), encoding="utf8")
    print(report.usage)
    print(report.warnings)
    print("Shortlist", [p.candidate.name for p in report.profiles])


if __name__ == "__main__":
    main()
