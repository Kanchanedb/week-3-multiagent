"""Summarize saved MarketLens evaluations locally without printing comments or model explanations."""

import argparse
import json
from collections import Counter, defaultdict
from statistics import fmean
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from marketlens.eval_store import EvalStore, Feedback, StoreError
from marketlens.judge import JudgeResult
from marketlens.providers import SearchProvider


class _Record(BaseModel):
    model_config = ConfigDict(strict=True)
    briefing_id: str
    kind: Literal["feedback", "judge"]
    origin: Literal["sample", "archive", "replay", "live"]
    search_provider: SearchProvider | None
    partial: bool
    payload: dict


def _ratings(items: list[Feedback]) -> dict:
    decisions: Counter[str] = Counter(item.decision for item in items)
    issues = Counter(issue for item in items for issue in item.issues)
    scores = [item.usefulness for item in items if item.usefulness is not None]
    return {
        "responses": len(items),
        "usefulness_count": len(scores),
        "mean_usefulness": round(fmean(scores), 2) if scores else None,
        "decision_counts": {label: decisions[label] for label in ("Yes", "Partly", "No")},
        "issue_counts": dict(issues.most_common()),
    }


def _scores(items: list[JudgeResult]) -> dict:
    first = items[0]
    return {
        "provider": first.route.provider,
        "model": first.route.model,
        "rubric_version": first.rubric_version,
        "evaluations": len(items),
        "mean_weighted_pct": round(fmean(item.overall_pct for item in items), 2),
        "mean_scores": {
            key: round(fmean(item.scores[key].score for item in items), 2) for key in first.scores
        },
        "flagged_briefings": sum(bool(item.critical_issues) for item in items),
        "critical_issues": sum(len(item.critical_issues) for item in items),
    }


def summarize(records: list[dict], briefing: str | None = None) -> list[dict]:
    """Group by research origin, search provider and completion before computing any means."""
    entries = [_Record.model_validate(record) for record in records]
    if briefing is not None:
        prefix = briefing.strip().lower()
        entries = [entry for entry in entries if prefix and entry.briefing_id.startswith(prefix)]
        if not entries:
            raise StoreError("No evaluations match that briefing ID.")
        if len({entry.briefing_id for entry in entries}) > 1:
            raise StoreError("More than one briefing matches. Use a longer ID.")
    groups: dict[tuple[str, str, bool], list[_Record]] = defaultdict(list)
    for row in entries:
        groups[row.origin, row.search_provider or "", row.partial].append(row)
    results = []
    for (origin, provider, partial), rows in sorted(groups.items()):
        ratings = []
        judges: dict[tuple[str, str, str], list[JudgeResult]] = defaultdict(list)
        for row in rows:
            if row.kind == "feedback":
                ratings.append(Feedback.model_validate(row.payload))
            else:
                review = JudgeResult.model_validate(row.payload)
                judges[review.route.provider, review.route.model, review.rubric_version].append(review)
        results.append(
            {
                "origin": origin,
                "search_provider": provider or None,
                "partial": partial,
                "briefings": len({row.briefing_id for row in rows}),
                "feedback": _ratings(ratings),
                "judges": [_scores(items) for _, items in sorted(judges.items())],
            }
        )
    return results


def display(groups: list[dict]) -> None:
    if not groups:
        print("No evaluations saved yet.")
    for group in groups:
        status = "partial" if group["partial"] else "complete"
        search = group["search_provider"]
        label = group["origin"] + (f" · {search}" if search else "")
        print(f"{label} · {status} · briefings {group['briefings']}")
        ratings = group["feedback"]
        if ratings["responses"]:
            summary = f"  User feedback · responses {ratings['responses']}"
            if count := ratings["usefulness_count"]:
                unit = "rating" if count == 1 else "ratings"
                summary += f" · usefulness {ratings['mean_usefulness']}/5 ({count} {unit})"
            print(summary)
            counts = ratings["decision_counts"]
            print("    Decision support ·", " · ".join(f"{label} {count}" for label, count in counts.items()))
            for issue, count in ratings["issue_counts"].items():
                print(f"    {count} × {issue}")
        for judge in group["judges"]:
            print(
                f"  {judge['provider']} · {judge['model']} · rubric {judge['rubric_version']} · "
                f"evaluations {judge['evaluations']} · mean {judge['mean_weighted_pct']}%"
            )
            print(
                f"    Critical issues {judge['critical_issues']} · flagged briefings {judge['flagged_briefings']}"
            )
            for name, score in judge["mean_scores"].items():
                print(f"    {score:.2f}/5  {name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print aggregate JSON")
    parser.add_argument("--briefing", help="Filter by briefing ID or unique prefix")
    args = parser.parse_args()
    try:
        groups = summarize(EvalStore().records(), args.briefing)
    except StoreError as exc:
        parser.error(str(exc))
    except ValidationError:
        parser.error("Could not read saved evaluations. Check the database and evaluation format.")
    if args.json:
        print(json.dumps(groups, indent=2))
    else:
        display(groups)


if __name__ == "__main__":
    main()
