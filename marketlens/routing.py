"""Assess verified evidence without a provider call. LangGraph applies the spending limits."""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import NamedTuple
from urllib.parse import urlsplit

from .analysis import normalized, passages, verify
from .comparison import eligible_rival, product_claims
from .models import Candidate, Claim, Depth, Profile, ResearchRequest, Source, SourceKind
from .pricing import primary_price, terms_for
from .products import canonical_product, product_pattern
from .retrieval_plan import Need


@dataclass(frozen=True)
class Assessment:
    score: int
    signals: list[str]
    gaps: list[str]
    suggested: Depth
    preferred: Depth
    reasons: list[str]
    targets: dict[str, SourceKind]
    conflicts: set[str]
    can_interpret: bool
    conflict_ids: dict[str, set[str]] = field(default_factory=dict)
    needs: dict[str, list[Need]] = field(default_factory=dict)


# Compare a single quoted rate, keeping every other number (e.g. seat bands),
# qualifier and locale in the offer identity. Never equate two tiers or use
# currency conversion to infer a conflict.
_CODE = r"(?:USD|GBP|EUR|CAD|AUD|INR)"
_VALUE = r"\d+(?:\.\d+)?"
_RATE = re.compile(
    rf"(?:\b{_CODE}|\b(?:CA|AU|US)\$|[$£€₹])\s*({_VALUE})(?!\d|[.,]\d)"
    rf"|(?<![\d.,])({_VALUE})\s*(?:{_CODE}\b|%)",
    re.I,
)
_SYMBOLS = {"US$": "USD", "CA$": "CAD", "AU$": "AUD", "£": "GBP", "€": "EUR", "₹": "INR"}
_REGIONS = {
    "united states": "us",
    "united states of america": "us",
    "usa": "us",
    "us": "us",
    "united kingdom": "uk",
    "uk": "uk",
    "canada": "ca",
    "australia": "au",
    "india": "in",
    "european union": "eu",
    "eu": "eu",
}
_REGION = re.compile(r"\b(?:in|for) (?:the )?(" + "|".join(sorted(_REGIONS, key=len, reverse=True)) + r")\b")
_EFFECTIVE = re.compile(
    r"\b(?:effective(?: from)?|as of|starting|from) "
    r"(\d{4}-\d\d-\d\d|[a-z]+ \d{1,2},? \d{4}|\d{1,2} [a-z]+ \d{4})\b"
)


class _OfferKey(NamedTuple):
    product: str
    tier: str
    currency: str
    region: str
    unit: str
    quantity: str
    period: str
    commitment: str
    promotion: str
    effective_date: str
    qualifiers: str


def _effective_date(text: str) -> str:
    if text:
        for fmt in ("%Y-%m-%d", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y"):
            try:
                return datetime.strptime(text.replace(",", ""), fmt).date().isoformat()
            except ValueError:
                continue
    return text


def _offer_key(candidate: Candidate, line: str, rate: re.Match[str]) -> _OfferKey:
    """Normalize explicit terms in either order. Keep unknown restrictions verbatim."""
    # The marker separates the plan from free text after the single quoted rate.
    terms = normalized(line[: rate.start()] + " @ " + line[rate.end() :])

    def take(pattern: str | re.Pattern[str]) -> str:
        nonlocal terms
        match = re.search(pattern, terms)
        if not match:
            return ""
        terms = terms[: match.start()] + " " + terms[match.end() :]
        return match[1]

    currency = re.sub(r"[\d.\s]", "", rate[0]).upper()
    effective = _effective_date(take(_EFFECTIVE))
    region = take(_REGION)
    unit = take(r"(?:\bper\s+|/\s*)(user|seat|member|store|shop|person)\b")
    period = take(r"(?:\b(?:per|each)\s+|/\s*)(month|year|night|mo|yr)\b")
    commitment = take(r"\b(?:with )?(?:billed|paid|billing) (annually|yearly|monthly)\b") or take(
        r"\b(?:(?:with|on) )?(annual|yearly|monthly) billing\b"
    )
    quantity = take(
        r"\b(?:for )?((?:(?:up to|minimum of|at least|over) )?\d+(?:[-–]\d+|\+)? "
        r"(?:seats?|users?|members?|stores?|shops?|people))\b"
    )
    quantity = re.sub(r" (?:users?|members?|seats?)$", " seats", quantity)
    promotion = take(
        r"\b(?:for )?((?:new|existing) customers?(?: only)?|(?:the )?first \d+ (?:months?|years?)|"
        r"introductory|promotional)\b"
    )
    prefix, _, remaining = terms.partition("@")
    if product := product_pattern(candidate.name).match(prefix):
        prefix = prefix[product.end() :]
    plan = normalized(prefix).strip(" ,:–-")
    plan = re.sub(r"\s+(?:costs?|lists?|shows?|is priced at|is|priced at)$", "", plan)
    plan = re.sub(r"\s+plan$", "", plan)
    return _OfferKey(
        canonical_product(candidate.name).casefold(),
        plan,
        _SYMBOLS.get(currency, currency),
        _REGIONS.get(region, region),
        {"user": "seat", "member": "seat", "shop": "store"}.get(unit, unit),
        quantity,
        {"mo": "month", "yr": "year"}.get(period, period),
        "annual" if commitment in ("annually", "yearly") else commitment,
        promotion,
        effective,
        normalized(re.sub(r"\(\s*\)|,(?=\s|$)", " ", remaining)),
    )


def price_conflict_ids(
    candidate: Candidate, sources: list[Source], req: ResearchRequest, today: date
) -> set[str]:
    """Return only official source IDs with differing verified rates for the same offer."""
    pages = [s for s in sources if primary_price(candidate, s)]
    if len({page.id for page in pages}) < 2:
        return set()
    offers: dict[tuple[str, ...], list[tuple[Decimal, Source, str]]] = defaultdict(list)
    for page in pages:
        url = urlsplit(page.url)
        for line in passages(page):
            matches = list(_RATE.finditer(line))
            if len(matches) != 1:
                continue
            match = matches[0]
            # A bare rate without a named offer or fee could belong to any tier.
            offer = _offer_key(candidate, line, match)
            if not re.search(r"[a-z]{2}", offer.tier, re.I) and "%" not in line:
                continue
            start, end = match.span(1 if match[1] else 2)
            key = (url.path.rstrip("/").rpartition("/")[0], url.query, *offer)
            offers[key].append((Decimal(line[start:end]), page, line))

    # The verifier reads the original page. Only repeat that work for possible
    # conflicts, which keeps the normal scan linear in the number of passages.
    disputed: set[str] = set()
    for quotes in offers.values():
        if len({amount for amount, _, _ in quotes}) < 2 or len({page.id for _, page, _ in quotes}) < 2:
            continue
        values: set[Decimal] = set()
        refs: set[str] = set()
        for amount, page, line in quotes:
            claim = Claim(text=line, source_ids=[page.id])
            checked, _ = verify(Profile(candidate=candidate, pricing=claim), [page], req, today)
            if checked.pricing:
                values.add(amount)
                refs.add(page.id)
        if len(refs) >= 2 and len(values) >= 2:
            disputed.update(refs)
    return disputed


def price_conflict(candidate: Candidate, sources: list[Source], req: ResearchRequest, today: date) -> bool:
    return bool(price_conflict_ids(candidate, sources, req, today))


class _SubjectAssessment(NamedTuple):
    conflict_ids: set[str]
    gaps: list[str]
    need: Need | None
    needs: list[Need]


def _assess_subject(
    req: ResearchRequest, profile: Profile, sources: list[Source], today: date
) -> _SubjectAssessment:
    """Prioritize material omissions for both automatic and manual runs."""
    candidate = profile.candidate
    disputed = price_conflict_ids(candidate, sources, req, today)
    gaps: list[Need] = []
    monitoring = req.objective == "monitoring"
    if monitoring and not profile.news:
        window = "day" if req.news_days == 1 else f"{req.news_days} days"
        gaps.append(Need("news", "news", f"no verified update in the last {window}"))
    if disputed:
        gaps.append(
            Need("pricing", "conflict", "conflicting official rates for the same offer. Price withheld")
        )
    elif not monitoring or req.complex_pricing:
        if not profile.pricing:
            gaps.append(Need("pricing", "price", "no verified official price or fee"))
        elif req.objective in ("comparison", "market_entry") or req.complex_pricing:
            terms = terms_for(profile, req)
            required = ["unit"]
            if "percentage fee" not in terms.unit:
                required.append("currency")
                if terms.unit != "per night":
                    required.extend(("plan", "cadence"))
            if req.seats and terms.unit == "per seat":
                required.append("quantity")
            missing = [name for name in required if not getattr(terms, name)]
            if req.objective == "market_entry" and req.region:
                # The terms parser expands explicit US abbreviations. A US offer
                # still leaves local eligibility unanswered in another market.
                expected = normalized(req.region)
                if expected.replace(".", "") in {"us", "usa", "united states of america"}:
                    expected = "united states"
                if normalized(terms.region) != expected:
                    missing.append(f"eligibility in {req.region}")
            if missing:
                gaps.append(
                    Need(
                        "pricing", "terms", f"unconfirmed offer terms ({', '.join(missing)})", tuple(missing)
                    )
                )

    if not monitoring or req.capability or req.detailed_recommendations:
        if req.capability and (not profile.requirement or profile.requirement.status != "supported"):
            status = profile.requirement.status if profile.requirement else "unverified"
            need = Need("features", "capability", f"{req.capability} {status}")
            if status == "conflicting":
                gaps.insert(0, need)
            else:
                gaps.append(need)
        if not product_claims(profile):
            gaps.append(Need("features", "features", "no verified affirmative product feature"))
        if not profile.positioning and req.objective in ("landscape", "market_entry", "strategy"):
            gaps.append(Need("features", "positioning", "buyer positioning unverified"))
    # Keep the reason for the selected task first. A company search cannot
    # repair a weak ranking or establish an approved vendor domain.
    if not candidate.domain:
        gaps.sort(key=lambda item: item.kind == "pricing")
    issues = [f"{candidate.name} — {gap.reason}." for gap in gaps]
    target: Need | None = None
    if candidate.confidence == "weak":
        issues.append(f"{candidate.name} — direct competition is weakly supported.")
    elif gaps and (gaps[0].kind != "pricing" or candidate.domain):
        target = gaps[0]
    return _SubjectAssessment(disputed, issues, target, gaps)


def follow_up_need(req: ResearchRequest, profile: Profile, sources: list[Source], today: date) -> Need | None:
    return _assess_subject(req, profile, sources, today).need


def follow_up_target(
    req: ResearchRequest, profile: Profile, sources: list[Source], today: date
) -> SourceKind | None:
    """Choose at most one useful search, subject to the caller's opt-in and remaining budget."""
    need = follow_up_need(req, profile, sources, today)
    return need.kind if need else None


def _mixed_offers(req: ResearchRequest, profiles: list[Profile]) -> bool:
    """Check for payment terms that complicate interpretation across vendors."""
    terms = [terms_for(p, req) for p in profiles if p.pricing]
    if any("+" in t.unit or t.cadence == "annual and monthly options" for t in terms):
        return True
    return any(
        len({value for t in terms if (value := getattr(t, field))}) > 1
        for field in ("unit", "currency", "cadence")
    )


def assess(
    req: ResearchRequest,
    baseline: Profile,
    profiles: list[Profile],
    evidence: dict[str, list[Source]],
    today: date,
) -> Assessment:
    """Score once per supported signal. A high score alone never justifies model use."""
    subjects = [baseline, *profiles]
    gaps: list[str] = []
    targets: dict[str, SourceKind] = {}
    needs: dict[str, list[Need]] = {}
    conflict_ids: dict[str, set[str]] = {}
    if len(profiles) < 3:
        gaps.append(f"Discovery supported {len(profiles)} of three requested competitors.")
    for profile in subjects:
        name = profile.candidate.name
        subject = _assess_subject(req, profile, evidence.get(name, []), today)
        gaps.extend(subject.gaps)
        if subject.conflict_ids:
            conflict_ids[name] = subject.conflict_ids
        needs[name] = subject.needs
        if subject.need:
            targets[name] = subject.need.kind

    # Resolve explicit contradictions before ordinary omissions when only one lookup remains.
    disputed = {p.candidate.name for p in subjects if p.requirement and p.requirement.status == "conflicting"}
    if disputed:
        targets = dict(sorted(targets.items(), key=lambda pair: pair[0] not in disputed))
    rivals = [p for p in profiles if eligible_rival(p)]
    pair = bool(product_claims(baseline) and rivals)
    offers = [p for p in [baseline, *rivals] if p.pricing and p.candidate.name not in conflict_ids]
    priced_pair = pair and baseline in offers and len(offers) >= 2
    mixed = req.objective in ("comparison", "strategy", "market_entry") and _mixed_offers(req, offers)
    strategic = req.objective in ("market_entry", "strategy")
    signals: list[str] = []
    score = 0
    for present, points, description in (
        (req.emerging_market, 2, "Unfamiliar or emerging market"),
        (req.complex_pricing or mixed, 2, "Complex pricing or mixed offer terms"),
        (req.multiple_markets, 2, "Multiple markets or buyer segments"),
        (bool(gaps), 3, "Conflicting or insufficient evidence"),
        (strategic, 3, "Market entry or strategic decision"),
        (req.detailed_recommendations, 2, "Detailed recommendations requested"),
    ):
        if present:
            signals.append(f"{description} (+{points})")
            score += points
    suggested: Depth = "deepagents" if score >= 8 else "openai" if score >= 4 else "tavily"
    can_interpret = (
        score >= 4
        and pair
        and (strategic or req.detailed_recommendations or (priced_pair and (req.complex_pricing or mixed)))
    )
    preferred: Depth = "tavily"
    if suggested == "deepagents" and targets and rivals:
        preferred = "deepagents"
        reasons = [
            "A scoped investigation could address the named evidence gaps using the existing shortlist."
        ]
    elif can_interpret:
        preferred = "openai"
        reasons = [
            "Verified product evidence on both sides supports interpreting the buyer’s trade-offs."
            if strategic or req.detailed_recommendations
            else "Verified offers and product evidence can inform which rival to prioritize."
        ]
    elif gaps:
        reasons = ["A model cannot supply missing source evidence. Preserve the verified findings and gaps."]
    else:
        reasons = ["The verified evidence supports this objective without further analysis."]
    if not pair:
        reasons.append(
            "A supported product comparison needs target features and a credible rival’s features."
        )
    return Assessment(
        score=score,
        signals=signals,
        gaps=gaps,
        suggested=suggested,
        preferred=preferred,
        reasons=reasons,
        targets=targets,
        conflicts=set(conflict_ids),
        can_interpret=can_interpret,
        conflict_ids=conflict_ids,
        needs=needs,
    )
