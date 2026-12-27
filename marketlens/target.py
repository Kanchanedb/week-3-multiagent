"""Identify a company and derive search language from its public description."""

import re
from collections import defaultdict
from dataclasses import dataclass

from .discovery import DiscoveryPlan
from .entities import entity_key, target_keys, without_listings
from .identity import (
    Identity,
    brand_host,
    company_description,
    company_identities,
    company_overviews,
    compatible_domains,
    overview_domain,
    overview_offerings,
    overview_passages,
    possible_offering,
)
from .models import Candidate, ResearchRequest, Source
from .products import brand_name, product_pattern
from .search import (
    _VENDOR_SITES,
    WebResearch,
    _independent,
    _market,
    _Match,
    _names,
    _publisher,
    _rank,
    _short_forms,
)
from .vocabulary import (
    OFFERING_VERBS,
    literal_topic,
    offering_category,
    offering_options,
    task_phrase,
    usable_topic,
)


class AmbiguousCompany(ValueError):
    """Several credible identities remain. Do not merge their offerings."""


@dataclass
class TargetEvidence:
    company: Candidate
    description: str = ""
    category: str = ""
    unresolved_offerings: tuple[str, ...] = ()


def _narrow(req: ResearchRequest, choices: list[Identity], pages: list[Source]) -> list[Identity]:
    if len(choices) > 1 and req.industry:
        matched = [c for c in choices if task_phrase(req.industry, c.description)]
        if matched:
            choices = matched
    if len(choices) > 1 and req.region:
        local = [
            c for c in choices if any(_market(req.region, p.excerpt) for p in pages if p.id in c.source_ids)
        ]
        if local:
            choices = local
    return choices


def _shared_offering(text: str, brand: re.Pattern[str], peers: list[re.Pattern[str]]) -> str:
    """Return only the common predicate or label of a named pair."""
    subject = brand.search(text)
    if not subject or re.search(
        r"\b(?:not|never|without|unlike|except|only|instead|while|whereas|but|integrates?|investors?|stock)\b",
        text,
        re.I,
    ):
        return ""
    for peer in peers:
        rival = peer.search(text)
        if not rival:
            continue
        first, second = sorted([subject, rival], key=lambda m: m.start())
        before = text[: first.start()].strip()
        if before and before.casefold() != "both":
            continue
        join = text[first.end() : second.start()]
        tail = text[second.end() :]
        if re.fullmatch(r" competes? (?:with|against) ", join, re.I) and (
            market := re.match(r" in (?:the )?(.+)", tail, re.I)
        ):
            return market[1].partition(",")[0]
        if re.fullmatch(r"(?: [\w-]+){0,2} and ", join, re.I):
            predicate = re.match(
                rf"(?: [\w-]+){{0,2}}? (?:both )?(?:are|compete in|{OFFERING_VERBS}) +", tail, re.I
            )
            if predicate:
                return tail[predicate.end() :].partition(",")[0]
        if re.fullmatch(r"(?: [\w-]+){0,2} (?:vs\.?|versus) ", join, re.I):
            label = re.match(r"(?: [\w-]+){0,2}\s*[:|–—-]\s*", tail)
            if label:
                return tail[label.end() :].partition(",")[0]
    return ""


def _comparison_label(text: str, brand: re.Pattern[str]) -> str:
    """Read a market explicitly labelling a target's alternatives list."""
    name = brand.search(text)
    if not name or re.search(
        r"\b(?:not|without|except|unlike|versus|vs|instead|only|ignore|site|filetype)\b", text, re.I
    ):
        return ""
    before = text[: name.start()].lstrip("# ").strip()
    after = text[name.end() :].strip()
    # A comparison can label the task after the target or before a
    # directory heading. Do not take the description of a listed rival.
    alternatives = r"(?:alternatives|competitors|substitutes)"
    heading = re.match(rf"(?:[\w-]+ ){{0,2}}?{alternatives}\b", after, re.I)
    if heading:
        market = re.fullmatch(r"(.{3,72}?)\s+[–—|-](?:\s+[\w-]+){0,3}", before, re.I)
        if market:
            return market[1].strip()
        after = after[heading.end() :].strip()
    elif not re.fullmatch(rf"(?:(?:the|\d+|top|best) )*{alternatives} (?:to|of|for)", before, re.I):
        return ""
    task = re.match(r"(?:for|in) +([^:|–—,;.!?()\n]+)", after, re.I)
    return task[1].strip() if task else ""


def _scoped_phrase(required: str, offering: str) -> str:
    """Keep the exact typed task inside a more specific seller's offering."""
    quoted = literal_topic(required, offering)
    if not quoted:
        return ""
    before, _, after = offering.partition(quoted)
    # Allow short modifiers such as "cloud" or "zero trust", not a
    # second seller's predicate or the purpose of a different product.
    if not re.fullmatch(r"(?:[\w-]+ ){0,3}", before) or re.search(
        rf"\b(?:{OFFERING_VERBS}|is|are|and|or|using|via|from|for|to|of|with|on|by)\b", before, re.I
    ):
        return ""
    if after and not re.fullmatch(
        r" (?:services?|solutions?|software|platforms?|systems?|tools?)", after, re.I
    ):
        return ""
    return quoted


def _outside_descriptions(
    target: Candidate,
    pages: list[Source],
    topics: tuple[str, ...],
    plan: DiscoveryPlan | None,
    *,
    required: str = "",
) -> list[TargetEvidence]:
    """Two distinct publisher descriptions can supply a topic, never a website."""
    claims: dict[str, list[_Match]] = defaultdict(list)
    brand = product_pattern(brand_name(target.name))
    excluded = target_keys(target.name, pages)
    names = [p.name for p in plan.proposals] if plan else []
    peers = [product_pattern(name) for name in names]
    # A comparison heading may itself be parsed as a row label. Use
    # unconfirmed names only when the text explicitly links the pair.
    pair_names = names + [
        name
        for name in _names(brand_name(target.name), pages)
        if entity_key(name) not in excluded and name not in names
    ]
    pairs = [product_pattern(name) for name in pair_names]
    vendors = set(_VENDOR_SITES)
    if target.domain:
        vendors.add(_publisher("https://" + target.domain))
    for page in pages:
        if page.kind != "discovery":
            continue
        site = _publisher(page.url)
        if brand_host(target.name, site) or any(brand_host(name, site) for name in pair_names):
            # Keep the mention in the deduplicator so a syndicated copy of
            # the same statement cannot count as independent evidence.
            vendors.add(site)
        for raw in [page.title, *re.split(r"\n+|(?<=[.!?;])\s+", page.excerpt)]:
            sentence = without_listings(raw).strip(" \t#*•")
            subject = brand.search(sentence)
            if len(sentence) > 500 or not subject or (required and not possible_offering(sentence)):
                continue
            shared = _shared_offering(sentence, brand, pairs)
            phrases: list[str] = []
            label = _comparison_label(sentence, brand)
            if label and usable_topic(label) and not any(peer.search(label) for peer in [brand, *peers]):
                phrases.append(label)
            elif shared:
                # The object of a joint claim is already attributed to
                # both subjects. Extract its literal offering in Quick Scan too.
                phrases.append(offering_category(shared))
                phrases.extend(literal_topic(t, shared) for t in topics)
            elif not re.search(
                r"\b(?:vs|versus|compared|alternatives?|competitors?|integrates?|customers? of|"
                r"uses?|adopts?|buys?|purchases?|instead|unlike|while|whereas|but|"
                r"not|never|formerly|without|partners? with|invests? in|relies on)\b",
                sentence,
                re.I,
            ) and not any(peer.search(sentence) for peer in peers):
                # Keep only the company's own predicate, even when the
                # publisher leads with a location or a profile label.
                claim = sentence if raw == page.title else sentence[subject.start() :]
                phrases.extend(offering_options(target.name, claim, title=raw == page.title))
                if re.match(
                    rf"^(?:,? (?:Company|Inc\.?|Ltd\.?|Corp\.?))? (?:is|are|{OFFERING_VERBS}|"
                    r"helps?|enables?|operates? through|speciali[sz]es? in|engages? in)\b",
                    sentence[subject.end() :],
                    re.I,
                ):
                    phrases.extend(literal_topic(t, claim) for t in topics)
            for phrase in dict.fromkeys(filter(None, phrases)):
                if required:
                    phrase = _scoped_phrase(required, phrase)
                if not phrase or phrase not in raw:
                    continue
                claims[phrase.casefold()].append(
                    _Match(page, phrase, False, False, False, False, "potential")
                )
    backed = []
    for mentions in claims.values():
        hits, _ = _independent(mentions, frozenset(vendors))
        if len(hits) >= 2:
            backed.append(hits)
    offerings = []
    for hits in backed:
        company = target.model_copy(update={"source_ids": [h.page.id for h in hits[:2]]})
        offerings.append(TargetEvidence(company, category=hits[0].task))
    return offerings


def resolve_target(
    provider: WebResearch,
    req: ResearchRequest,
    original: Candidate,
    pages: list[Source],
    topics: tuple[str, ...] = (),
    plan: DiscoveryPlan | None = None,
) -> TargetEvidence:
    """Start fresh each time. Later results can contradict a provisional match."""
    name = original.name
    confirmed = company_identities(name, pages)
    possibilities = _narrow(req, confirmed or company_overviews(name, pages), pages)
    # A directory entry and a separately confirmed namesake are distinct
    # businesses. A market or a model hint alone cannot choose between them.
    conflict = original.domain and any(not compatible_domains(original.domain, c.domain) for c in confirmed)
    if conflict and (
        len(possibilities) != 1
        or not req.industry
        or not task_phrase(req.industry, possibilities[0].description)
    ):
        raise AmbiguousCompany(
            "Several companies share this name. Add a product category that identifies the intended business."
        )
    if len(possibilities) > 1 and not req.industry:
        raise AmbiguousCompany(
            "Several companies share this name. Add a product category or a more specific market "
            "in New research to distinguish them."
        )
    # The adapter still has to verify the selected evidence. A model cannot
    # provide a domain or promote a single-page overview to an official site.
    proof = pages
    if len(confirmed) > 1 and len(possibilities) == 1:
        proof = [p for p in pages if p.id in possibilities[0].source_ids]
    target = provider.confirm_company(original, proof)
    if len(possibilities) > 1:
        return TargetEvidence(target)
    # Consider both the title and the company's description. Keep the
    # original source beside every potential category, including model hints.
    descriptions: list[tuple[Source, str, str]] = []
    labelled: list[tuple[Source, str, str]] = []
    hosts = {p.domain for p in possibilities}
    suggested: list[tuple[Source, str, str]] = []
    domains = (target.domain,) if target.domain else ()
    ranked: dict[str, list[Candidate]] = {}

    def comparisons(topic: str) -> list[Candidate]:
        if topic.casefold() not in ranked:
            ranked[topic.casefold()] = _rank(req.model_copy(update={"industry": topic}), pages, plan, domains)
        return ranked[topic.casefold()]

    usable = [
        hint
        for hint in topics
        if usable_topic(hint, allow_single=True) and (len(hint.split()) > 1 or comparisons(hint))
    ]
    for page in pages:
        host = overview_domain(name, target.domain, page)
        if not host:
            continue
        for passage, category in overview_offerings(name, host, page):
            labelled.append((page, passage, category))
            hosts.add(host)
        description = company_description(name, host, [page])
        if description:
            descriptions.append((page, description, ""))
            hosts.add(host)
        passages = overview_passages(name, host, page) if usable else []
        promotional = overview_passages(name, host, page, promotional=True) if usable else []
        for hint in usable:
            for passage in passages:
                if match := literal_topic(hint, passage):
                    suggested.append((page, passage, match))
                    hosts.add(host)
                    break
            else:
                for passage in promotional:
                    match = literal_topic(hint, passage)
                    if (
                        match
                        and comparisons(hint)
                        and not any(product_pattern(c.name).search(passage) for c in comparisons(hint))
                    ):
                        suggested.append((page, passage, match))
                        hosts.add(host)
                        break
    if not target.domain and len(hosts) > 1:
        raise AmbiguousCompany("Several companies share this name. Add a product category or market.")
    choices = [*labelled, *descriptions]
    unresolved: tuple[str, ...] = ()
    if req.industry:
        choices.sort(key=lambda item: not bool(task_phrase(req.industry, item[1])))
    else:
        # Replay a bounded set of literal offerings against the same pages.
        # No search or model call is made for these local comparisons.
        options: dict[str, tuple[Source, str, str]] = {}
        for choice in [*suggested, *choices]:
            if choice[2]:
                options.setdefault(choice[2].casefold(), choice)

        def support(category: str) -> tuple[int, int]:
            matches = comparisons(category)
            return sum(c.confidence in ("moderate", "strong") for c in matches), len(matches)

        if options:
            choices = sorted(list(options.values())[:8], key=lambda item: support(item[2]), reverse=True)
        if not options or not comparisons(choices[0][2]):
            # Independent sources can agree on several lines of business.
            # Resolve these by the actual comparison evidence, retaining the
            # two citations for the winning category. Unrelated ties abstain.
            outside = _outside_descriptions(target, pages, tuple(usable), plan)[:8]
            if outside:
                best = max(support(item.category) for item in outside)
                tied = [item for item in outside if support(item.category) == best]
                winner = max(tied, key=lambda item: len(item.category))
                if (not options or best[1]) and all(
                    literal_topic(item.category, winner.category) for item in tied
                ):
                    return winner
                if not options:
                    unresolved = tuple(item.category for item in tied)
    for page, description, topic in choices:
        if not target.domain and req.industry and not task_phrase(req.industry, description):
            continue
        field = "domain_source_ids" if target.domain else "source_ids"
        refs = list(dict.fromkeys([*getattr(target, field), page.id]))
        return TargetEvidence(target.model_copy(update={field: refs}), description, topic, unresolved)
    if not target.domain and usable_topic(req.industry, allow_single=True):
        forms = _short_forms(req, pages, target_keys(name, pages))
        if len(forms) == 1:
            topic, ref = next(iter(forms.values()))
            heading = next(page.title for page in pages if page.id == ref)
            return TargetEvidence(target.model_copy(update={"source_ids": [ref]}), heading, topic)
        # Corroborate the buyer's own wording without inferring a different
        # category or granting authority to research an unconfirmed website.
        outside = _outside_descriptions(target, pages, (), plan, required=req.industry)
        if outside:
            return outside[0]
    return TargetEvidence(target, unresolved_offerings=unresolved)
