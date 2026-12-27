"""Prioritize already eligible evidence without weakening any claim or conflict checks."""

from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
from urllib.parse import parse_qsl, urlencode, urlsplit

from .analysis import _has_feature, _positioning, _supported_lines, eligible
from .capabilities import assertions
from .models import Candidate, ResearchRequest, Source
from .pricing import official
from .products import product_pattern
from .retrieval_plan import concepts


def identity(page: Source) -> tuple[str, bytes, date | None]:
    """Retain meaningful query parameters, amounts, negations, dates and line structure."""
    url = urlsplit(page.url)
    params = [
        (k, v)
        for k, v in parse_qsl(url.query, keep_blank_values=True)
        if not k.lower().startswith(("utm_", "gclid", "fbclid"))
    ]
    canonical = url._replace(netloc=url.netloc.lower(), query=urlencode(params), fragment="").geturl()
    text = "\n".join(" ".join(line.split()) for line in page.excerpt.strip().splitlines())
    return canonical, sha256(text.encode()).digest(), page.published


def score(
    page: Source, candidate: Candidate, req: ResearchRequest, today: date, *, novel: bool, focus: str = ""
) -> int:
    """Score a screened passage on a 100-point scale. Evidence can support either polarity."""
    text = page.title + " " + page.excerpt
    tokens = concepts(text)
    lines = list(_supported_lines(page, candidate, req))
    if page.kind == "features":
        capability = any(any(assertions(line, req.capability, product=candidate.name)) for line in lines)
        buyer = any(_positioning(line, req) for line in lines)
        feature = any(_has_feature(line, req, candidate, page) for line in lines)
        direct = {"positioning": buyer, "capability": capability, "features": feature}.get(
            focus, capability if req.capability else feature or buyer
        )
        topical = capability or feature or buyer
    else:
        direct = any(lines)
        topical = direct or bool(
            tokens & concepts("price plans billing" if page.kind == "pricing" else "launch update release")
        )
    named = bool(product_pattern(candidate.name).search(text))
    scope = [concepts(s) for s in (req.audience, req.region) if concepts(s)]
    fit = sum(len(part & tokens) / len(part) for part in scope) / len(scope) if scope else 0
    age = (today - page.published).days if page.published else None
    window = req.news_days if page.kind == "news" else 365
    freshness = 1 - age / window if age is not None and 0 <= age < window else 0
    return round(
        15 * named
        + 15 * topical
        + 25 * direct
        + 20 * official(candidate, page)
        + 10 * fit
        + 10 * freshness
        + 5 * novel
    )


@dataclass
class Entry:
    excerpt: str
    # Each worker keeps its own citation and topic. A shared URL grants no new authority.
    owners: dict[tuple[str, str], tuple[str, int]] = field(default_factory=dict)
    cited_by: set[str] = field(default_factory=set)


class EvidenceIndex:
    """One graph, written at joins in subject order so worker completion order cannot change scores."""

    def __init__(self) -> None:
        self.entries: dict[tuple[str, bytes, date | None], Entry] = {}
        self.scores: dict[str, int] = {}
        self.duplicates = 0
        self.shared = 0

    def seed(self, subject: str, pages: list[Source]) -> None:
        for p in pages:
            record = self.entries.setdefault(identity(p), Entry(p.excerpt))
            record.owners[(subject, p.kind)] = (p.id, 0)

    def rank(
        self, candidate: Candidate, pages: list[Source], req: ResearchRequest, today: date, focus: str = ""
    ) -> list[Source]:
        kept = []
        for p in pages:
            if not eligible(p.kind, p, candidate, req, today):
                continue
            key = identity(p)
            owner = (candidate.name, p.kind)
            record = self.entries.setdefault(key, Entry(p.excerpt))
            if owner in record.owners:
                self.duplicates += 1
                continue
            points = score(p, candidate, req, today, novel=not record.owners, focus=focus)
            if record.owners:
                self.shared += 1
                if p.excerpt == record.excerpt:
                    p = p.model_copy(update={"excerpt": record.excerpt})
            record.owners[owner] = (p.id, points)
            self.scores[p.id] = points
            kept.append(p)
        # No top-k truncation. The verifier must still see conflicting and negative passages.
        return sorted(kept, key=lambda p: -self.scores[p.id])

    def mark_cited(self, pages: list[Source]) -> None:
        for page in pages:
            entry = self.entries.get(identity(page))
            if entry:
                entry.cited_by.add(page.id)

    def summary(self) -> dict[str, int]:
        return {
            "passages": len(self.entries),
            "duplicates": self.duplicates,
            "shared": self.shared,
            "cited": sum(bool(e.cited_by) for e in self.entries.values()),
        }
