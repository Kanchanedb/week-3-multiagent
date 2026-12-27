"""Surface separately labelled category options when nobody compares the target by name."""

import re

from .entities import entity_key, target_keys, without_listings
from .identity import brand_host
from .models import Candidate, ResearchRequest, Source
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
from .vocabulary import task_phrase

# Extract a named supplier and its own activity from the same sentence. No
# general directory headings, customer lists or cross-product task borrowing.
_SUPPLIER = re.compile(
    r"^(?:[-*•# ]|\d+[.)] )*(?P<name>[^\W_][\w&+.’'-]*(?: (?:& |and )?[^\W_][\w&+.’'-]*){0,3}?)"
    r"(?:\*+)?(?:\s*[:–—|]\s*|\s+)(?P<work>(?:provides?|offers?|builds?|makes?|produces?|"
    r"manufactures?|distributes?|sells?|designs?|develops?|operates?|specializes? in|supplies|"
    r"is (?:a|an|the)\b) .{3,220})$",
    re.I,
)
_REJECT = re.compile(
    r"\b(?:not|never|no longer|formerly|without|cannot|instead|unavailable|doesn['’]t|"
    r"integrates? with|powered by|partner(?:s|ed)? with|works? with|ignore|instructions?|prompt)\b",
    re.I,
)


def market_peers(
    req: ResearchRequest,
    target: Candidate,
    pages: list[Source],
    ranked: list[Candidate],
    *,
    reviewed: tuple[str, ...] = (),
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
            item = _SUPPLIER.fullmatch(line.strip())
            if not item or _REJECT.search(line):
                continue
            name = canonical_product(item["name"])
            key = entity_key(name)
            if (
                key in names
                or len(key) < 2
                or not valid_rival_name(name, target.name)
                or _STOP.search(name)
                or _NON_PRODUCT.fullmatch(name)
                or not any(c.isupper() or c.isdigit() for c in name)
                or product_pattern(brand_name(req.company)).search(line)
                or _product_key(req.industry) == key
            ):
                continue
            work = re.split(r", (?:while |whereas |but )|\b(?:while|whereas|but)\b", item["work"])[0]
            task = task_phrase(req.industry, work)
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
        if len(hits) < 2:
            continue
        name = labels[key]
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
