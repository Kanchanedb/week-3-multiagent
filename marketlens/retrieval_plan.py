"""Host-owned search intents. Only validated scope and topic words reach these helpers."""

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from .models import ResearchRequest, Source, SourceKind

Field = Literal["price", "conflict", "terms", "capability", "features", "positioning", "news"]


@dataclass(frozen=True)
class Need:
    kind: SourceKind
    field: Field
    reason: str
    missing: tuple[str, ...] = ()


# Small, inspectable vocabulary for comparing intents, never a rewrite of a company name.
_CONCEPTS = {
    "alternatives": "substitute",
    "alternative": "substitute",
    "rivals": "substitute",
    "competitors": "substitute",
    "substitutes": "substitute",
    "competitor": "substitute",
    "comparison": "compare",
    "comparisons": "compare",
    "versus": "compare",
    "vs": "compare",
    "fees": "price",
    "pricing": "price",
    "prices": "price",
    "rates": "price",
    "annually": "annual",
    "yearly": "annual",
    "billed": "billing",
    "teams": "team",
    "seats": "user",
    "users": "user",
    "seat": "user",
    "features": "feature",
}
_LINKS = {"a", "and", "for", "in", "of", "on", "the", "to", "with"}


def concepts(text: str) -> set[str]:
    words = re.findall(r"\w+", text.casefold().replace("united states", "us"))
    return {_CONCEPTS.get(w, w) for w in words if w not in _LINKS}


def redundant(query: str, previous: list[str]) -> bool:
    """Skip subsets and close paraphrases, including reordered billing terms."""
    proposed = concepts(query)
    if not proposed:
        return True
    for prior in previous:
        seen = concepts(prior)
        if proposed <= seen or len(proposed & seen) / len(proposed | seen) >= 0.8:
            return True
    return False


def topic_words(req: ResearchRequest, subject: str, phrase: str, *, news: bool = False) -> str:
    """Do not append copies of the graph's assignment to a provider query."""
    terms = [subject, req.industry, req.capability, req.audience, req.region]
    if req.region.casefold() in {"united states", "us", "usa"}:
        terms.extend(["United States", "US", "USA"])
    audience = req.audience.split()
    if len(audience) > 2:
        terms.append(f"{audience[0]} {audience[-1]}")
    if req.seats:
        terms.extend([f"{req.seats} seats", f"{req.seats} users"])
    if news:
        terms.extend([f"{req.news_days} days", "news"])
    for term in sorted(filter(None, terms), key=len, reverse=True):
        phrase = re.sub(rf"(?<!\w){re.escape(term)}(?!\w)", " ", phrase, flags=re.I)
    # A model may shorten the audience, e.g. 'small project teams' to 'small teams'.
    covered = concepts(req.audience)
    words = phrase.split()
    if concepts(phrase) <= covered:
        return ""
    out: list[str] = []
    for word in words:
        if word.casefold() in _LINKS and not out:
            continue
        if not out or word.casefold() != out[-1].casefold():
            out.append(word)
    while out and out[-1].casefold() in _LINKS:
        out.pop()
    return " ".join(out)


def gap_scope(req: ResearchRequest, subject: str, need: Need, prior: list[Source], base: str) -> str:
    """Use fixed vocabulary for gaps. Never copy retrieved text or URLs into the next query."""
    buyer = f"for {req.audience}" if req.audience else ""
    if need.field == "positioning":
        terms = f"{req.industry} built {buyer} solutions customer use cases"
    elif need.field == "capability":
        terms = f"{req.capability} help documentation supported plans availability limits {buyer}"
    elif need.field == "features":
        terms = f"{req.industry} product documentation workflows examples {buyer}"
    elif need.field in ("price", "conflict", "terms"):
        # Retain the sector-specific retry for fees, consumption and non-seat offers.
        if "per user" not in base:
            return base
        visited = any(
            urlsplit(p.url).path.rstrip("/").endswith(("/pricing", "/plans", "/price"))
            for p in prior
            if p.kind == "pricing"
        )
        angle = "subscription cost monthly rates" if visited else "pricing plan comparison annual rates"
        if need.field == "conflict":
            angle = "list price standard rates effective date annual renewal"
        if need.field == "terms":
            labels = {
                "unit": "billing unit",
                "currency": "currency",
                "plan": "plan tiers",
                "cadence": "billing cycle",
                "quantity": "minimum seats",
            }
            angle = " ".join(labels.get(k, "market eligibility") for k in need.missing) or "plan terms"
        quantity = f"{req.seats} seats" if req.seats else ""
        terms = f"official billing FAQ {angle} per user {quantity}"
    else:
        return base
    return f'"{subject}" {terms} {req.region}'
