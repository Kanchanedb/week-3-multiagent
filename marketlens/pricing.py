"""Conservative checks for primary price evidence. No currency or quantity guesses."""

import re
from decimal import Decimal
from urllib.parse import unquote, urlsplit

from .capabilities import assertions
from .models import Briefing, Candidate, Profile, ResearchRequest, Source, Terms
from .products import attributed


def official(candidate: Candidate, source: Source) -> bool:
    host = (urlsplit(source.url).hostname or "").lower().removeprefix("www.")
    domain = candidate.domain.lower().removeprefix("www.")
    return bool(domain) and (host == domain or host.endswith("." + domain))


def primary_price(candidate: Candidate, source: Source) -> bool:
    if source.kind != "pricing" or not official(candidate, source) or not attributed(candidate, source):
        return False
    parts = urlsplit(source.url)
    host = (parts.hostname or "").lower().removeprefix("www.")
    path = unquote(parts.path).lower().rstrip("/")
    if any(segment in (".", "..") for segment in path.split("/")):
        return False
    if host == "airbnb.com" and path == "/help/article/1857":
        return True
    if host != candidate.domain.lower().removeprefix("www."):
        return False
    if re.search(
        r"/(blogs?|articles?|resources?|reviews?|news|partners?|compare|community|forums?|coupons?)(/|$)",
        path,
    ):
        return False
    return bool(
        re.search(r"/(?:pricing|price|plans|plans-and-pricing|pricing-plans|fees|service-fees)$", path)
    )


MONEY = re.compile(
    r"(?:[$£€₹]\s*\d|\b(?:USD|GBP|EUR|CAD|AUD|INR)\s*\d|\d\s*(?:USD|GBP|EUR|CAD|AUD|INR|%))", re.I
)
PERIOD = re.compile(
    r"\b(?:monthly|annually|yearly|month|year|mo|night|booking|transaction|reservation|subtotal|fee)\b", re.I
)


def fee_matches_buyer(text: str, req: ResearchRequest) -> bool:
    """A host deduction cannot establish a traveler's booking cost or vice versa."""
    if not re.search(r"vacation|rental|lodging|accommodation|travel|hospitality", req.industry, re.I):
        return True
    if re.search(
        r"\b(?:service reservations?|experience reservations?|host services?|for (?:services|experiences))\b",
        text,
        re.I,
    ):
        return False
    host = bool(re.search(r"\b(?:hosts?|property owners?)\b", req.audience, re.I))
    if not host and re.search(
        r"\b(?:single fee|host[- ]only|for (?:home )?hosts?|from (?:the )?payout)\b", text, re.I
    ):
        return False
    other = "guests?" if host else "hosts?"
    return not re.search(
        rf"\b(?:{other} (?:pay|pays|fee|service fee)|charged to (?:the )?{other})\b", text, re.I
    )


def amount_supported(text: str) -> bool:
    """A discount, savings claim or trial is not a standalone plan rate."""
    if not MONEY.search(text) or not PERIOD.search(text):
        return False
    # A feature allowance can supply both a period and a dollar value even
    # when the page contains no subscription rate. An isolated regular price
    # can also omit the promotional rate and tier printed above it.
    if re.search(
        r"^regular price\b|\b(?:worth|valued at|value of)\b|"
        r"(?:\d|USD|CAD|EUR|GBP|AUD|INR)\s*(?:in )?value\b|"
        r"^\d[\d,.]*[kmb]?\s+.*(?:/|\bper )\s*(?:mo|month|year)\s*[$£€₹]",
        text,
        re.I,
    ):
        return False
    if re.search(
        r"^(?:upgrade to |try it |only |(?:(?:US|CA|AU)?[$£€₹]|USD|CAD|EUR|GBP|AUD|INR)\s*\d[\d,.]*\s*(?:per\b|/|[–—-]|(?:seat|member|user)\s*/))|"
        r"\b(?:per extension|per add-on|for most stores\b.*\bscales with)\b",
        text,
        re.I,
    ):
        return False
    # A flattened billing toggle can put two unlabeled alternatives side by side.
    if re.search(r"[$£€₹]\s*[\d,.]+\s*[$£€₹]\s*\d", text):
        return False
    if re.match(r"^(?:from|starting at|as low as)\s+(?:[$£€₹]|USD|CAD|GBP|EUR)", text, re.I):
        return False
    if re.search(
        r"(?:[$£€₹]|USD|CAD|GBP|EUR)\s*[\d,]+(?:\.\d+)?\s*/(?:mo|month|yr|year)\s+(?:from )?"
        r"(?:[$£€₹]|USD|CAD|GBP|EUR)\s*\d+",
        text,
        re.I,
    ):
        return False
    if re.search(r"\b(?:try\s+\d+\s+days?|days? free|free for \d+|first \d+ months? only)\b", text, re.I):
        return False
    if text.casefold().startswith(("per ", "billed ")) or re.search(
        r"\b(?:trial|save|savings|discount|off|cashback|credits?|was|instead of)\b", text, re.I
    ):
        return False
    return "%" not in text or bool(
        re.search(r"\b(?:fees?|commission|charges?|transaction|subtotal)\b", text, re.I)
    )


CURRENCIES = {
    "USD": r"\bus\$|\busd\b|\dUSD\b",
    "GBP": r"£|\bgbp\b",
    "EUR": r"€|\beur\b",
    "CAD": r"\bcad\b|\bca\$",
    "AUD": r"\baud\b|\bau\$",
    "INR": r"₹|\binr\b",
}
ANNUAL = re.compile(r"\b(?:(?:billed|paid|billing)\s+(?:annually|yearly)|annual billing)\b", re.I)


def terms_for(profile: Profile, req: ResearchRequest) -> Terms:
    """Read only the verified price passage. The requested scope is not itself evidence."""
    if not profile.pricing:
        return Terms()
    text = profile.pricing.text
    v = text.casefold()
    t = Terms()
    plan = re.match(
        r"^([a-zA-Z][a-zA-Z0-9 +.-]{0,32}?)\s+(?:(?:costs|shows|lists|starts at)\s+)?"
        r"(?=(?:USD|GBP|EUR|CAD|AUD|INR)\b|(?:CA|AU|US)?[$£€₹])",
        re.sub(r"\s*(?:[:·–]|\s-\s)\s*", " ", text),
        re.I,
    )
    if "\n" in text:
        # Only the original card heading precedes this retained line break.
        t.plan = text.split("\n", 1)[0]
    elif plan:
        t.plan = plan[1].strip()
    elif re.match(r"^([A-Z][a-z]+) For ", text):
        t.plan = text.split()[0]
    currencies = [code for code, pattern in CURRENCIES.items() if re.search(pattern, text, re.I)]
    if len(currencies) == 1:
        t.currency = currencies[0]
    # A currency prefix such as US$ or CA$ does not establish seller geography.
    geography = re.sub(r"\b(?:US|CA|AU)\s*(?=\$)", "", text, flags=re.I)
    if re.search(r"\bunited states\b|\bu\.s\.(?!\w)|\busa\b", v) or re.search(r"\bUS\b", geography):
        t.region = "United States"
    elif req.region and re.search(
        r"\b" + re.escape(req.region) + r"\b", geography, 0 if len(req.region) <= 3 else re.I
    ):
        t.region = req.region
    # Counts of included seats/stores are not evidence of the billing unit.
    if re.search(r"\bper\s+night\b|/\s*night\b", v):
        t.unit = "per night"
    elif re.search(r"(?:\bper\s+|/\s*)(?:store|shop)\b", v):
        t.unit = "per store"
    elif re.search(r"(?:\bper\s+|/\s*)(?:user|seat|member)\b|\b(?:user|seat|member)\s*/", v):
        t.unit = "per seat"
    if "%" in v:
        t.unit = f"{t.unit} + percentage fee" if t.unit else "percentage fee"
    annual = ANNUAL.search(v)
    monthly = re.search(r"\b(?:(?:billed|paid)\s+monthly|monthly billing)\b", v)
    if annual and monthly:
        t.cadence = "annual and monthly options"
    elif annual:
        t.cadence = "annual"
    elif monthly:
        t.cadence = "monthly"
    elif t.unit == "percentage fee":
        t.cadence = "transaction"
    quantity = re.search(
        r"\b(?:minimum |up to |for |minimum of |from )?\d+(?:\s*(?:-|to)\s*\d+)? (?:users|seats|members|stores)\b",
        v,
    )
    if quantity:
        t.quantity = quantity[0]
    if re.search(
        r"\b(?:special|discount|introductory|promotion|limited time|regular price|new purchases|first \d+ months?)\b",
        v,
    ):
        t.promotion = "Offer mentioned. Check renewal."
    if req.capability and req.capability.casefold() in v:
        t.capability = f"{req.capability} mentioned. Confirm inclusion."
    return t


def _seat_conflict(profile: Profile, requested: int) -> str | None:
    """Use explicit limits only. An advertised example quantity is not a cap."""
    quantity = profile.terms.quantity
    if not requested or not re.search(r"\b(?:seats|users|members)\b", quantity):
        return None
    counts = [int(value) for value in re.findall(r"\d+", quantity)]
    if not counts:
        return None
    if (len(counts) == 2 or quantity.startswith(("minimum ", "from "))) and requested < counts[0]:
        return f"{profile.candidate.name} lists a minimum above {requested} seats"
    if (len(counts) == 2 or quantity.startswith("up to ")) and requested > counts[-1]:
        return f"{profile.candidate.name} lists a maximum below {requested} seats"
    return None


def comparison_status(baseline: Profile, rival: Profile, req: ResearchRequest) -> str:
    if not baseline.pricing or not rival.pricing:
        return "Unverified price on one or both sides. No cost comparison."
    a, b = baseline.terms, rival.terms
    if "per night" in (a.unit, b.unit):
        return "Not comparable without the same stay, fee payer, booking terms, taxes and dates."
    if any("percentage fee" in unit for unit in (a.unit, b.unit)):
        return "Confirm the fee payer, transaction amount, taxes and fixed charges before comparing costs."
    fields = ["plan", "currency", "unit", "region", "cadence", "quantity", "promotion", "capability"]
    missing = [f for f in fields if not getattr(a, f) or not getattr(b, f)]
    mismatched = [
        f
        for f in ("currency", "unit", "region", "cadence", "quantity")
        if f not in missing and getattr(a, f) != getattr(b, f)
    ]
    notes = []
    if mismatched:
        notes.append("Different " + ", ".join(mismatched))
    if missing:
        notes.append("Unconfirmed " + ", ".join(missing))
    if req.seats:
        conflicts = [note for p in (baseline, rival) if (note := _seat_conflict(p, req.seats))]
        notes.extend(conflicts or [f"Validate eligibility for {req.seats} seats"])
    if a.promotion or b.promotion:
        notes.append("Recheck offers at renewal")
    notes.append("Confirm plan parity before comparing costs")
    return ". ".join(notes) + "."


def _supports_annual_rate(excerpt: str, plan: str, rate: str) -> bool:
    """The plan, monthly per-person rate and annual terms must appear together."""
    for line in re.split(r"[\n]+|(?<=[.!?])\s+", excerpt):
        if not ANNUAL.search(line) or not re.search(rf"(?<!\w){re.escape(plan)}(?!\w)", line, re.I):
            continue
        unit = r"(?:per (?:user|seat)|each) (?:per|each) month"
        if re.search(rf"\${re.escape(rate)}\s+{unit}\b", line, re.I):
            return True
    return False


def check_annual_costs(brief: Briefing) -> None:
    """Validate curated amounts against a common scope before exposing derived deltas."""
    if not brief.annual_costs:
        return
    if brief.routing and brief.routing.conflict_ids:
        raise ValueError("Resolve conflicting prices before calculating annual totals")
    if not brief.baseline or brief.mode != "sample" or not brief.request.seats:
        raise ValueError("A sourced, scoped baseline is required for annual totals")
    products = {p.candidate.name: p for p in [brief.baseline, *brief.profiles]}
    sources = {s.id: s for s in brief.sources}
    required = brief.request.capability
    eligible = {
        name
        for name, p in products.items()
        if not required or (p.requirement and p.requirement.status == "supported")
    }
    if (
        brief.request.company not in eligible
        or len(brief.annual_costs) != len(eligible)
        or {c.name for c in brief.annual_costs} != eligible
    ):
        raise ValueError("Only products with confirmed eligibility can have comparative totals")
    for amount in brief.annual_costs:
        p, s = products[amount.name], sources.get(amount.source_id)
        if s is None:
            raise ValueError("Missing source for annual price comparison")
        if required:
            proof = p.requirement.evidence if p.requirement else []
            sentences = {line.strip(" .") for line in re.split(r"(?<=[.!?])\s+", s.excerpt)}
            if (
                len(proof) != 1
                or proof[0].source_ids != [s.id]
                or proof[0].text not in sentences
                or {status for line in sentences for status, _ in assertions(line, required)} != {"supported"}
                or not any(status == "supported" for status, _ in assertions(proof[0].text, required))
            ):
                raise ValueError("The quoted plan must explicitly support the requested capability")
        t = p.terms
        rate = re.fullmatch(r"\$(\d+(?:\.\d{1,2})?) per (?:user|seat) per month", t.unit)
        if (
            not p.pricing
            or amount.source_id not in p.pricing.source_ids
            or not primary_price(p.candidate, s)
            or not rate
            or t.currency != "USD"
            or t.region != brief.request.region
            or t.cadence.lower() != "annual"
            or not t.promotion
            or not t.plan
            or t.capability != brief.baseline.terms.capability
            or not t.capability
            or not t.quantity.startswith(f"{brief.request.seats} ")
            or (
                brief.request.capability
                and brief.request.capability.casefold() not in t.capability.casefold()
            )
            or not _supports_annual_rate(s.excerpt, t.plan, rate[1])
            or Decimal(rate[1]) * brief.request.seats * 12 != Decimal(str(amount.usd))
        ):
            raise ValueError("Unsupported annual price comparison")
