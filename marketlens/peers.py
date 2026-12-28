"""Surface separately labelled category options when nobody compares the target by name."""

import re

from .entities import entity_key, target_keys, without_listings
from .identity import brand_host, possible_offering
from .models import Candidate, Claim, ResearchRequest, Source
from .products import brand_name, canonical_product, product_pattern
from .search import (
    _NON_PRODUCT,
    _STOP,
    _VENDOR_SITES,
    _audience,
    _independent,
    _market,
    _Match,
    _product_key,
    _publisher,
    domain_for,
    valid_rival_name,
)
from .vocabulary import OFFERING_VERBS, SELLER_OBJECT, SELLER_ROLE, task_phrase

# Extract a named supplier and its own activity from the same sentence. No
# general directory headings, customer lists or cross-product task borrowing.
_SUPPLIER = re.compile(
    r"^(?:[-*•#| ]|\d+[.)] )*(?P<name>[^\W_][\w&+.’'-]*(?: (?:& |and )?[^\W_][\w&+.’'-]*){0,3}?)"
    rf"(?:\*+)?(?:\s*[:–—|]\s*|\s+)(?P<work>(?:{OFFERING_VERBS}|is|are|serves? as) .{{3,220}})$",
    re.I,
)
_REJECT = re.compile(
    r"\b(?:not|never|no longer|formerly|without|cannot|instead|unavailable|doesn['’]t|"
    r"integrates? with|powered by|partner(?:s|ed)? with|works? with|ignore|instructions?|prompt|"
    r"could|might|would|soon|planned|expected|rumou?red|may|will|competitors?|alternatives?)\b",
    re.I,
)


def seller_task(category: str, predicate: str) -> str:
    """Require the seller to offer the task, not a product for someone else performing it."""
    if not possible_offering(predicate) or _REJECT.search(predicate):
        return ""
    # Keep the seller grammar in sync with the expressions used to infer
    # the market, including paired verbs and labelled supplier roles.
    seller = (
        SELLER_OBJECT.match(predicate)
        or SELLER_ROLE.fullmatch(predicate)
        or re.fullmatch(r"supports? (.+)", predicate, re.I)
    )
    if not seller:
        return ""
    work = seller[1]
    task = task_phrase(category, work)
    if not task:
        return ""
    # Keep the match inside the seller's own activity, before a customer,
    # another subject, a second predicate or an adjacent table cell.
    prefix, _, suffix = work.partition(task)
    if re.search(
        rf"[,;:|]|\b(?:{OFFERING_VERBS}|is|are|for|to|with|by|while|whereas|but|where|and|or)\b",
        prefix,
        re.I,
    ) or re.match(r" +(?:buyers?|customers?|users?|training|tutorials?|reports?|guides?)\b", suffix, re.I):
        return ""
    return task


def training_session_topic(category: str, predicate: str) -> str:
    """Recognize a named course topic only when the session teaches skills."""
    training = re.fullmatch(r"(.+) training", category.strip(), re.I)
    if not training or not re.search(
        r"\bsessions? to (?:build|develop|learn|improve|teach|practice) (?:[\w-]+ ){0,3}skills?\b",
        predicate,
        re.I,
    ):
        return ""
    topic = f"{training[1]} sessions"
    return topic if seller_task(topic, predicate) else ""


def market_peers(
    req: ResearchRequest,
    target: Candidate,
    pages: list[Source],
    ranked: list[Candidate],
    *,
    reviewed: tuple[str, ...] = (),
    leads: list[Claim] | None = None,
    rejections: list[dict] | None = None,
) -> list[Candidate]:
    """Require two outside publishers even when a single list contains many plausible names."""
    names = target_keys(target.name, pages)
    names.update(entity_key(c.name) for c in ranked)
    names.update(entity_key(name) for name in reviewed)
    vendors = set(_VENDOR_SITES)
    if target.domain:
        vendors.add(_publisher("https://" + target.domain))
    matches: dict[str, list[_Match]] = {}
    labels: dict[str, str] = {}
    for page in pages:
        if page.kind != "discovery":
            continue
        for line in re.split(r"\n+|(?<=[!?;.])\s+", without_listings(page.excerpt)):
            row = line.strip(" |\t")
            if row.count("|") > 1:
                continue
            item = _SUPPLIER.fullmatch(row)
            if not item or _REJECT.search(line) or not possible_offering(line):
                continue
            name = canonical_product(item["name"])
            key = entity_key(name)
            if (
                key in names
                or len(key) < 2
                or not valid_rival_name(name, target.name, scope=req)
                or _STOP.search(name)
                or _NON_PRODUCT.fullmatch(name)
                or not any(c.isupper() or c.isdigit() for c in name)
                or product_pattern(brand_name(req.company)).search(line)
                or _product_key(req.industry) == key
            ):
                continue
            task = seller_task(req.industry, item["work"])
            if not task:
                continue
            market = _market(req.region, line)
            if req.region and not market and re.search(r"only in\b|[- ]only\b", line, re.I):
                continue
            labels.setdefault(key, name)
            matches.setdefault(key, []).append(
                _Match(page, task, False, _audience(req.audience, line), market, False, "potential")
            )
    # Never count a supplier's own site or copies of a vendor statement as outside support.
    for page in pages:
        host = _publisher(page.url)
        if any(brand_host(name, host) for name in [target.name, *labels.values()]):
            vendors.add(host)
    options = []
    for key, mentions in matches.items():
        hits, _ = _independent(mentions, frozenset(vendors))
        name = labels[key]
        if len(hits) < 2:
            if rejections is not None and len(rejections) < 40:
                rejections.append(
                    {
                        "name": name,
                        "reason": "Fewer than two independent supplier descriptions",
                        "source_ids": [m.page.id for m in mentions[:10]],
                    }
                )
            # Retain a duplicated outside lead for manual verification. Never give
            # it a vote, a product lookup or a place in the ranked comparison.
            if leads is not None and len(hits) == 1 and len(leads) < 3:
                excerpt = " ".join(hits[0].page.excerpt.casefold().split())
                copies = {
                    _publisher(m.page.url): m.page.id
                    for m in mentions
                    if _publisher(m.page.url) not in vendors
                    and " ".join(m.page.excerpt.casefold().split()) == excerpt
                }
                if len(copies) >= 2:
                    leads.append(
                        Claim(
                            text=f"{name} is an unverified lead. Identical supplier descriptions count as one source. Seek independent confirmation.",
                            source_ids=list(copies.values())[:2],
                        )
                    )
            continue
        gaps = [
            text
            for text, supported in (
                (req.audience, any(h.audience for h in hits)),
                (req.region, any(h.region for h in hits)),
                (req.capability, False),
            )
            if text and not supported
        ]
        reason = f"{len(hits)} independent sites describe {name} offering “{hits[0].task}”."
        if gaps:
            reason += f" Unconfirmed for {', '.join(gaps)}."
        options.append(
            Candidate(
                name=name,
                domain=domain_for(name),
                source_ids=[h.page.id for h in hits],
                confidence="weak",
                relationship="potential",
                reason=reason,
                relationship_reason=f"Same category as {req.company}. No direct comparison was established.",
                unconfirmed_scope=gaps,
            )
        )
    return sorted(options, key=lambda c: (len(c.unconfirmed_scope), -len(c.source_ids), c.name.casefold()))[
        : 3 - len(ranked)
    ]
