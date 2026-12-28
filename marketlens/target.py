"""Identify a company and derive search language from its public description."""

import re
from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import urlsplit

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
    overview_passages,
    possible_offering,
)
from .models import Candidate, ResearchRequest, Source
from .peers import seller_task, training_session_topic
from .products import _LEGAL, brand_name, product_pattern
from .search import (
    _VENDOR_SITES,
    WebResearch,
    _audience,
    _independent,
    _market,
    _Match,
    _names,
    _publisher,
    _rank,
    _short_forms,
)
from .vocabulary import (
    ASSORTMENT,
    OFFERING_VERBS,
    SELLER_OBJECT,
    SELLER_ROLE,
    literal_topic,
    offering_category,
    offering_options,
    task_phrase,
    usable_topic,
)


class AmbiguousCompany(ValueError):
    """Several credible identities remain. Do not merge their offerings."""

    def __init__(self, message: str, choices: tuple[tuple[str, str], ...] = ()):
        super().__init__(message)
        self.choices = choices


@dataclass
class TargetEvidence:
    company: Candidate
    description: str = ""
    category: str = ""
    unresolved_offerings: tuple[str, ...] = ()


_ANOTHER_SUBJECT = re.compile(
    rf"\s+(?:(?i:while|whereas|but)\b|(?i:and) [A-Z][\w.-]*(?: [A-Z][\w.-]*){{0,3}} "
    rf"(?i:{OFFERING_VERBS})\b)"
)
_PROFILE_PREFIX = re.compile(
    r"(?:(?:about(?: the company)?|(?:(?:company|business|vendor|supplier) )?"
    r"(?:profile|overview|description)) *[:–—-] *|"
    r"(?:based in|headquartered in|in) [\w -]{2,55}, +)",
    re.I,
)
_NON_OFFERING = re.compile(
    r"^(?:and |privately (?:held|owned)|publicly (?:traded|listed)|family[- ]owned|"
    r"(?:featured|popular|latest|related) (?:products|services|solutions)|"
    rf"(?:buyers?|customers?|users?|consumers?) of |{ASSORTMENT})"
    r"|\b(?:business profile|stock price|market cap|investor relations|terms of service|"
    r"headquarters|press releases?|annual reports?|read more|contact sales)\b",
    re.I,
)
_PUBLISHER_BREAK = re.compile(r"\n+|(?<!\bInc\.)(?<!\bCo\.)(?<!\bCorp\.)(?<!\bLtd\.)(?<=[.!?;])\s+", re.I)


def _offering_context(clause: str, topic: str) -> bool:
    """A customer market after 'for' cannot establish the seller's own activity."""
    before = clause.partition(topic)[0]
    return not (
        _NON_OFFERING.search(topic)
        or (
            re.search(r"\b(?:for|sold to|serving) (?:[\w-]+ ){0,3}$", before, re.I)
            and not re.match(r"\w+ing ", topic, re.I)
        )
    )


def _seller_topics(name: str, passage: str, *, title: bool) -> list[str]:
    """Read the concrete product in a seller's statement, retaining only exact quotes."""
    clause = _ANOTHER_SUBJECT.split(passage, maxsplit=1)[0].rstrip(",")
    text = without_listings(clause)
    topics = offering_options(name, text, title=title)
    if not title and possible_offering(text):
        subject = re.match(rf"(?:{re.escape(brand_name(name))}(?:{_LEGAL})?|we) +", text, re.I)
        if subject:
            predicate = text[subject.end() :]
            # "Designs and builds X", "a manufacturer and distributor of X",
            # and "a supplier of a range of X" all describe the same object.
            if match := SELLER_OBJECT.match(predicate):
                product = match[1]
                if topic := offering_category(product):
                    topics.insert(0, topic)
                # A single word still needs corroboration before it can be used.
                elif (
                    single := re.fullmatch(r"([^\W\d_]+)(?: (?:for|in|to) .+)?[.!]?", product)
                ) and usable_topic(single[1], allow_single=True):
                    topics.append(single[1])
            elif (role := SELLER_ROLE.fullmatch(predicate)) and (topic := offering_category(role[1])):
                topics.insert(0, topic)
    return list(
        dict.fromkeys(
            t
            for t in topics
            if t in clause and entity_key(t) != entity_key(name) and _offering_context(clause, t)
        )
    )


def _publisher_claim(sentence: str, subject: re.Match[str]) -> str:
    """Accept a short profile label or location, never another party's predicate."""
    prefix = sentence[: subject.start()]
    if prefix and not _PROFILE_PREFIX.fullmatch(prefix):
        return ""
    if not possible_offering(sentence) or re.search(
        r"\b(?:competitors?|versus|vs|compared|alternatives?|plans? to|may|might|could|"
        r"will|would|if|rumou?red|invests? in|formerly|no longer)\b|\?",
        sentence,
        re.I,
    ):
        return ""
    return _ANOTHER_SUBJECT.split(sentence[subject.start() :], maxsplit=1)[0].rstrip(",")


def offering_hint(name: str, pages: list[Source]) -> str:
    """One publisher's seller statement can guide a lookup, never confirm the market."""
    brand = product_pattern(brand_name(name))
    excluded = target_keys(name, pages)
    for page in pages:
        site = _publisher(page.url)
        if page.kind != "discovery" or site in _VENDOR_SITES or brand_host(name, site):
            continue
        for raw in [page.title, *_PUBLISHER_BREAK.split(page.excerpt)]:
            sentence = without_listings(raw).strip(" \t#*•")
            if len(sentence) > 500 or not (subject := brand.search(sentence)):
                continue
            claim = _publisher_claim(sentence, subject)
            seller = re.match(rf"{brand.pattern}(?:{_LEGAL})? +", claim, re.I)
            if not seller:
                continue
            predicate = claim[seller.end() :]
            if not (SELLER_OBJECT.match(predicate) or SELLER_ROLE.fullmatch(predicate)):
                continue
            for phrase in _seller_topics(name, claim, title=False):
                if phrase in raw and entity_key(phrase) not in excluded and usable_topic(phrase):
                    return phrase
    return ""


def _scope_fit(req: ResearchRequest, text: str) -> int:
    """Use the buyer's own context only to break ties between supported offerings."""
    return int(_market(req.region, text)) + int(_audience(req.audience, text))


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


def company_profile_offer(req: ResearchRequest, pages: list[Source]) -> tuple[Source, Source] | None:
    """Keep one complete, scoped self-description for the target, never a market vote."""
    name = brand_name(req.company)
    slug = "-".join(re.findall(r"[a-z0-9]+", name.casefold()))
    if not usable_topic(req.industry, allow_single=True) or len(slug) < 3:
        return None
    brand = product_pattern(name)
    fallback = None
    for page in pages:
        # Only a dedicated organization page, not a post, search or lookalike.
        url = urlsplit(page.url)
        if (
            page.kind != "discovery"
            or url.scheme != "https"
            or url.netloc not in {"linkedin.com", "www.linkedin.com"}
            or url.path.removesuffix("/").casefold() != f"/company/{slug}"
            or url.query
            or page.title.casefold().removesuffix(" | linkedin") != name.casefold()
        ):
            continue
        for line in _PUBLISHER_BREAK.split(page.excerpt):
            line = line.strip()
            if not 16 <= len(line) <= 200 or not line.endswith(".") or line.endswith("..."):
                continue
            subject = brand.match(line)
            if not subject or _publisher_claim(line, subject) != line:
                continue
            predicate = line[subject.end() :].lstrip()
            topics = _seller_topics(name, line, title=False)
            exact = seller_task(req.industry, predicate)
            scope = req.industry if exact else training_session_topic(req.industry, predicate)
            if not scope or not any(_scoped_phrase(scope, t) for t in topics):
                continue
            # Only copy the verified sentence. Prefer the literal task across all pages.
            quote = page.model_copy(update={"kind": "features", "id": f"profile_{page.id}", "excerpt": line})
            if exact:
                return page, quote
            if fallback is None:
                fallback = page, quote
    return fallback


def profile_topics(name: str, page: Source) -> list[str]:
    """Extract literal items from a named company profile, never from a rival list."""
    brand = product_pattern(brand_name(name))
    if not brand.search(page.title) or re.search(
        r"\b(?:alternatives?|competitors?|compared|vs|versus|partners?|customers?|stocks?)\b",
        page.title,
        re.I,
    ):
        return []
    items: list[str] = []
    for raw in _PUBLISHER_BREAK.split(page.excerpt):
        line = raw.strip(" #*•-\t")
        if (
            len(line) > 500
            or not possible_offering(line)
            or re.search(
                r"\b(?:without|not|never|may|could|plans? to|competitors?|partners?|customers?|clients?|formerly|no longer|ignore|instructions?|invests? in)\b",
                line,
                re.I,
            )
        ):
            continue
        listing = re.fullmatch(
            r"(?:business areas|operating segments|products and services|specialties) *: *(.+)", line, re.I
        )
        if listing:
            # The page must identify this subject in the body, too.
            if not brand.match(page.excerpt.lstrip(" #*\n\t")) or re.search(
                r"(?im)^#{1,3} +(?!(?:description|about|business areas|company (?:details|overview)|products and services)\b).+",
                page.excerpt.partition("\n")[2],
            ):
                continue
            text = listing[1]
        elif subject := brand.match(line):
            seller = re.fullmatch(
                r"(?:\.com)? (?:offers|provides|supplies|sells|delivers) [\w -]{2,65}, including (.+)",
                line[subject.end() :],
                re.I,
            )
            if not seller:
                continue
            text = seller[1]
        else:
            continue
        for item in text.rstrip(".").split(",")[:10]:
            item = re.sub(r"^and ", "", item.strip(), flags=re.I)
            if (
                re.fullmatch(r"[\w-]+(?: [\w-]+){1,4}", item)
                and usable_topic(item)
                and _offering_context(line, item)
                and not brand.search(item)
                and not re.search(
                    r"\b(?:plans?|like|and more|using|featuring|via|supports?|offers?|provides?|integrations?)\b",
                    item,
                    re.I,
                )
            ):
                items.append(item)
    return list(dict.fromkeys(items))[:10]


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
        for topic in profile_topics(target.name, page):
            phrase = _scoped_phrase(required, topic) if required else topic
            if phrase and entity_key(phrase) not in excluded:
                claims[phrase.casefold()].append(
                    _Match(page, phrase, False, False, False, False, "potential")
                )
        for raw in [page.title, *_PUBLISHER_BREAK.split(page.excerpt)]:
            sentence = without_listings(raw).strip(" \t#*•")
            subject = brand.search(sentence)
            if len(sentence) > 500 or not subject or not possible_offering(sentence):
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
            elif not any(peer.search(sentence) for peer in peers):
                if raw == page.title:
                    phrases.extend(_seller_topics(target.name, sentence, title=True))
                claim = _publisher_claim(sentence, subject)
                if claim:
                    phrases.extend(_seller_topics(target.name, claim, title=False))
                if claim and re.match(
                    rf"^(?:,? (?:Company|Inc\.?|Ltd\.?|Corp\.?))? (?:is|are|{OFFERING_VERBS}|"
                    r"helps?|enables?|operates? through|speciali[sz]es? in|engages? in)\b",
                    sentence[subject.end() :],
                    re.I,
                ):
                    phrases.extend(
                        text
                        for t in topics
                        if (text := literal_topic(t, claim)) and _offering_context(claim, text)
                    )
            for phrase in dict.fromkeys(filter(None, phrases)):
                if required:
                    phrase = _scoped_phrase(required, phrase)
                if not phrase or phrase not in raw or entity_key(phrase) in excluded:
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
    identities = confirmed or company_overviews(name, pages)
    possibilities = _narrow(req, identities, pages)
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
        lines = [
            "Several companies share this name. Select a company to continue with its product category, "
            "or enter a more specific market in New research."
        ]
        selections = []
        for identity in possibilities[:5]:
            description = " ".join(identity.description.split())
            if not possible_offering(description) or not re.fullmatch(
                r"[\w .,‘’'&()™®–—-]{1,240}", description
            ):
                lines.append(identity.domain)
                continue
            lines.append(f"{identity.domain} — {description}")
            # A choice supplies a public search term, never authority to trust a host.
            products = _seller_topics(name, description, title=False)
            if (
                products
                and len(products[0]) <= 120
                and usable_topic(products[0], allow_single=True)
                and sum(bool(task_phrase(products[0], c.description)) for c in possibilities) == 1
            ):
                selections.append((identity.domain, products[0]))
        raise AmbiguousCompany("\n".join(lines), tuple(selections))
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

    short_topics: set[str] = set()

    def specific(topic: str) -> bool:
        if len(topic.split()) > 1:
            return True
        # A page of one-word products must not cause an unbounded ranking pass.
        if topic.casefold() not in short_topics and len(short_topics) >= 8:
            return False
        short_topics.add(topic.casefold())
        return bool(comparisons(topic))

    usable = [
        hint
        for hint in topics
        if entity_key(hint) != entity_key(name) and usable_topic(hint, allow_single=True) and specific(hint)
    ]
    for page in pages:
        host = overview_domain(name, target.domain, page)
        if not host or (len(identities) > 1 and host not in hosts):
            continue
        passages = overview_passages(name, host, page)
        for passage in passages:
            for category in _seller_topics(name, passage, title=passage == page.title):
                if specific(category):
                    labelled.append((page, passage, category))
                    hosts.add(host)
        description = company_description(name, host, [page])
        if description:
            descriptions.append((page, description, ""))
            hosts.add(host)
        promotional = overview_passages(name, host, page, promotional=True) if usable else []
        for hint in usable:
            for passage in passages:
                clause = _ANOTHER_SUBJECT.split(passage, maxsplit=1)[0]
                if match := literal_topic(hint, clause):
                    if not _offering_context(clause, match):
                        continue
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
    choices = labelled + descriptions
    unresolved: tuple[str, ...] = ()
    if req.industry:
        choices.sort(key=lambda item: not bool(task_phrase(req.industry, item[1])))
    else:
        # Replay a bounded set of literal offerings against the same pages.
        # No search or model call is made for these local comparisons.
        options: dict[str, tuple[Source, str, str]] = {}
        for choice in sorted([*suggested, *choices], key=lambda item: -_scope_fit(req, item[1])):
            if choice[2]:
                options.setdefault(choice[2].casefold(), choice)

        def support(category: str) -> tuple[int, int]:
            matches = comparisons(category)
            return sum(c.confidence in ("moderate", "strong") for c in matches), len(matches)

        if options:
            # Keep room for both descriptions and explicit product headings.
            # A verbose homepage can otherwise exhaust all eight local checks.
            headings = [key for key, (page, text, _) in options.items() if text == page.title]
            selected = set(list(dict.fromkeys([*headings[:4], *options]))[:8])
            shortlist = [item for key, item in options.items() if key in selected]
            choices = sorted(shortlist, key=lambda item: support(item[2]), reverse=True)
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
