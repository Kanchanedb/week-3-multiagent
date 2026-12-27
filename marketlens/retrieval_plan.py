"""Host-owned search intents. Only validated scope and topic words reach these helpers."""

import re
from dataclasses import dataclass
from typing import Literal

from .models import Candidate, ResearchRequest, Source, SourceKind
from .pricing import primary_price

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


def discovery_topic(phrase: str, scope: str, earlier: tuple[str, ...]) -> str:
    """Retain new buying criteria even when a model repeats part of a prior search."""
    covered = concepts(" ".join((scope, *earlier, "best direct alternatives comparisons")))

    # Match simple plurals in the topic only. Never stem the validated buyer or product name.
    def known(word: str) -> bool:
        return (
            word in covered
            or word + "s" in covered
            or (len(word) > 3 and word.endswith("s") and word[:-1] in covered)
        )

    out: list[str] = []
    for word in phrase.split():
        terms = concepts(word)
        # Keep qualifiers inside a new buying criterion ("cost of ownership", "workflow comparison").
        if (out and (not terms or terms == {"compare"})) or any(not known(t) for t in terms):
            out.append(word)
            covered.update(terms)
    while out and out[-1].casefold() in _LINKS:
        out.pop()
    return " ".join(out)


def gap_scope(req: ResearchRequest, candidate: Candidate, need: Need, prior: list[Source], base: str) -> str:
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
        # A blog post ending in /pricing cannot establish a plan rate.
        # Search for the amount on an eligible plan page, even if its URL was seen.
        plans = [p for p in prior if primary_price(candidate, p)]
        member = any(re.search(r"(?:\bper\s+|/\s*|\b\d+\s+)members?\b", p.excerpt, re.I) for p in plans)
        unit = "per member" if member else "per user"
        if need.field == "conflict":
            angle = f"list price standard rates effective date annual renewal {unit}"
        elif need.field == "terms":
            labels = {
                "unit": "billing unit",
                "currency": "currency",
                "plan": "plan tiers",
                "cadence": "billing cycle",
                "quantity": "minimum seats",
            }
            gaps = " ".join(labels.get(k, "market eligibility") for k in need.missing) or "plan terms"
            angle = f"pricing plans {gaps} {unit}"
        elif plans:
            # Currency and unit are search hints only. Verification still requires source evidence.
            currency = "USD" if req.region.casefold() in {"united states", "us", "usa"} else ""
            angle = f"pricing plans subscription cost {currency} {unit} per month billed yearly"
        else:
            angle = f"billing FAQ pricing plan comparison annual rates {unit}"
        quantity = f"{req.seats} seats" if req.seats else ""
        terms = f"official {angle} {quantity}"
    else:
        return base
    return f'"{candidate.name}" {terms} {req.region}'
