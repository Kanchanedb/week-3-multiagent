"""Small synthetic relevance checks. Run offline with python -m benchmarks.retrieval."""

import json
from datetime import date, timedelta

from marketlens.evidence import EvidenceIndex
from marketlens.models import Candidate, ResearchRequest, Source, SourceKind

DAY = date(2026, 12, 26)
SUBJECT = Candidate(name="Asana", domain="asana.com", reason="Synthetic test", confidence="strong")
SCOPE = ResearchRequest(capability="Gantt charts", audience="small project teams", seats=10, follow_up=True)


def page(
    sid: str,
    text: str,
    kind: SourceKind = "features",
    *,
    age: int | None = None,
    path: str = "",
    host: str = "asana.com",
) -> Source:
    return Source(
        id=sid,
        title="Asana product" if kind != "news" else text,
        kind=kind,
        url=f"https://{host}/{path or sid}",
        excerpt=text,
        published=DAY - timedelta(days=age) if age is not None else None,
    )


def evaluate() -> dict:
    """Label a preferred passage per buyer need, then test both provider orderings."""
    offer = "Asana Core USD 12 per user per month billed annually in the United States."
    chart = "Asana supports Gantt charts for small project teams in the United States."
    cases = [
        ("capability", page("chart", chart), page("mention", "Asana Gantt charts coming soon.")),
        (
            "capability",
            page("denial", "Asana does not support Gantt charts."),
            page("mention", "Asana Gantt charts?"),
        ),
        (
            "positioning",
            page("buyer", "Asana is built for small project teams."),
            page("tasks", "Asana automates task workflows."),
        ),
        (
            "features",
            page("action", "Asana automates task workflows."),
            page("signup", "Asana sign up page."),
        ),
        (
            "price",
            page("rate", offer, "pricing", path="pricing"),
            page("contact", "Asana pricing plans contact sales.", "pricing", path="plans"),
        ),
        (
            "price",
            page("official", offer, "pricing", path="pricing"),
            page("thirdparty", offer, "pricing", path="pricing", host="market.example"),
        ),
        (
            "news",
            page("fresh", "Asana launches new timeline planning tools", "news", age=1),
            page("old", "Asana launches new reporting tools", "news", age=25),
        ),
        (
            "news",
            page("today", "Asana launches new timeline planning tools", "news", age=0),
            page("future", "Asana launches new reporting tools", "news", age=-1),
        ),
    ]
    rows = []
    for field, expected, other in cases:
        for pages in ([other, expected], [expected, other]):
            index = EvidenceIndex()
            ranked = index.rank(SUBJECT, pages, SCOPE, DAY, field)
            rows.append(
                {
                    "field": field,
                    "input": [p.id for p in pages],
                    "expected": expected.id,
                    "ranked": [p.id for p in ranked],
                    "scores": index.scores,
                    "pass": bool(ranked and ranked[0].id == expected.id),
                }
            )
    hits = sum(bool(row["pass"]) for row in rows)
    return {
        "scope": "Synthetic developer labels, both input orders. No provider calls.",
        "cases": len(cases),
        "orders": len(rows),
        "hits": hits,
        "precision_at_1": hits / len(rows),
        "passed": hits == len(rows),
        "results": rows,
    }


if __name__ == "__main__":
    report = evaluate()
    print(json.dumps(report, indent=2))
    if not report["passed"]:
        raise SystemExit(1)
