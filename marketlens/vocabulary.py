"""Extract short market phrases from an identified vendor and local buyer evidence."""

import re

from .discovery import _safe
from .entities import without_listings
from .products import _LEGAL, brand_name

_WORD = re.compile(r"[^\W_]+")
_GENERIC = re.compile(
    r"a|an|the|and|of|for|to|your|our|their|with|ai|powered|business|enterprise|customer|team|company|user|"
    r"software|platform|system|solution|service|product|tool|suite|app|application|technology|cloud|digital|"
    r"online|provider|vendor|market|organization|people|everyone|work|world|future|industry|success|"
    r"small|medium|large|best|great|useful|better|more|easy|simple|effective|innovative|modern"
)
# Apply the same offering predicates when screening a company page and
# extracting its category. A supplier need not sell a software product.
OFFERING_VERBS = (
    r"builds?|offers?|provides?|delivers?|makes?|develops?|creates?|manufactures?|designs?|sells?|"
    r"automates?|powers?|speciali[sz]es? in|focus(?:es)? on|designed for|operates?|suppl(?:y|ies)|"
    r"produces?|distributes?|ships?|transports?|imports?|exports?|retails?|installs?|repairs?|"
    r"grows?|crafts?|brews?|roasts?|bakes?|markets?"
)
_SELLER = (
    r"(?:manufacturer|maker|producer|designer|developer|distributor|supplier|provider|operator|retailer)"
)
SELLER_ROLE = re.compile(rf"(?:is|are) (?:an? |the )?(.+?) {_SELLER}(?: (?:for|in|to) .+)?[.!]?", re.I)
ASSORTMENT = r"(?:a |our )?(?:(?:wide|broad|full) )?(?:range|portfolio|line|selection|mix|variety) of "
SELLER_OBJECT = re.compile(
    rf"^(?:(?:is|are|serves? as) (?:an? |the )?(?:(?:global|leading|independent) )*"
    rf"{_SELLER}(?: and {_SELLER})? of |"
    rf"(?:{OFFERING_VERBS})(?: and (?:{OFFERING_VERBS}))? )"
    rf"(?:{ASSORTMENT})?(.+)",
    re.I,
)
_CLAIM = re.compile(
    rf"^(?:is|are|{OFFERING_VERBS}|"
    r"(?:a|an|the|leading|global|innovative|advanced|modern|powerful|cloud-based|ai-powered|best-in-class|"
    r"all-in-one|award-winning|next-generation|world-class)|"
    r"(?:provider|manufacturer|maker|developer|producer|supplier|distributor|operator) of|"
    r"leader in|(?:[\w-]+ ){0,4}(?:company|firm|business|leader) that(?= (?:provides|offers|makes|builds|supplies|develops|produces)\b)|"
    r"(?:software|platform|tools?|solutions?|systems?|services?|suite|app) (?:for|that|to)|"
    r"(?:software|platform|tool|solution|system|service|suite|app)(?= (?:helps?|enables?|automates?|lets?) )|"
    r"(?:helps?|enables?|lets?) (?:[a-z-]+ ){0,2}(?:teams|customers|users|businesses|companies|"
    r"organizations|enterprises|professionals|creators|developers|people)(?: to)?) +",
    re.I,
)
_NEGATIVE = re.compile(r"\b(?:not|never|no|without|unlike|formerly|isn['’]t|doesn['’]t|can['’]t)\b", re.I)


def _singular(word: str) -> str:
    word = word.casefold()
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("ches", "shes", "sses", "xes", "zes")):
        return word[:-2]
    if len(word) > 3 and not word.endswith(("ss", "us", "is")):
        return word.removesuffix("s")
    return word


def _anchors(topic: str) -> list[str]:
    return [term for word in _WORD.findall(topic) if not _GENERIC.fullmatch(term := _singular(word))]


def _plain(topic: str) -> str:
    """Allow an ampersand between words in cited descriptions only."""
    return re.sub(r"(?<=\w) *& *(?=\w)", " and ", topic)


def _affirmative(text: str, start: int, end: int) -> bool:
    before = re.split(r"[.!?;\n]", text[max(0, start - 64) : start])[-1]
    return not _NEGATIVE.search(before) and not re.match(
        r" +(?:is |are )?(?:not|unsupported|unavailable)\b", text[end:], re.I
    )


def literal_topic(topic: str, text: str) -> str:
    """Keep the source's spelling when the hint uses 'and' for an ampersand."""
    if not _safe(_plain(topic)):
        return ""
    parts = re.split(r" +and +| *& *", topic, flags=re.I)
    pattern = r"(?: +and +| *& *)".join(map(re.escape, parts))
    for match in re.finditer(rf"(?<![\w@./-]){pattern}(?![\w@/-]|\.\w)", text, re.I):
        if _safe(_plain(match[0])) and _affirmative(text, *match.span()):
            return match[0]
    return ""


def _offering(topic: str) -> str:
    if len(topic.split()) >= 3:
        topic = re.sub(r" +(?:company|firm|business)$", "", topic, flags=re.I)
    return topic if usable_topic(topic) else ""


def infer_category(name: str, description: str) -> str:
    """Extract an offering from a verified self-description. Never invent a query."""
    if not name.strip() or len(description) > 512 or not description.isprintable():
        return ""
    brand = re.escape(brand_name(name))
    subject = re.match(rf"(?:{brand}(?:{_LEGAL})?|we|our) +", without_listings(description).strip(), re.I)
    if not subject:
        return ""
    rest = subject.string[subject.end() :]
    topic = offering_category(rest)
    if not _CLAIM.match(rest) and not (
        subject[0].strip().casefold() == "our"
        and re.search(r"\b(?:software|platform|tools?|solutions?|systems?|services?|suite|app)$", topic, re.I)
    ):
        return ""
    return topic


def offering_category(offering: str) -> str:
    """Read a seller's predicate object after the caller has established attribution."""
    if (
        len(offering) > 512
        or not offering.isprintable()
        or re.search(r"[:/@<>|]|\w\.\w|\b(?:OR|AND|NOT)\b", offering)
        or _NEGATIVE.search(offering)
    ):
        return ""
    # Peel away attribution, marketing modifiers and empty containers. Keep
    # the specific product phrase before audience and purpose qualifiers.
    while prefix := _CLAIM.match(offering):
        offering = offering[prefix.end() :]
    topic = re.split(
        r"[,.;!()–—]| +(?:for|to|with|that|which|used|designed|across|in|by|so|who|from|helps?)\b",
        offering,
        maxsplit=1,
        flags=re.I,
    )[0].strip()
    # Keep a coordinated phrase such as "oil and gas equipment" intact.
    # When the first offering is complete, keep it separate from a second one.
    parts = re.split(r" +and +| *& *", topic, maxsplit=1, flags=re.I)
    if len(parts) == 2:
        if len(parts[0].split()) > 1:
            topic = parts[0]
        elif _CLAIM.match(parts[1]):
            return ""
    return _offering(topic)


def usable_topic(topic: str, *, allow_single: bool = False) -> bool:
    """Reject slogans, incomplete clauses and instructions as market descriptions."""
    plain = _plain(topic)
    return (
        _safe(plain)
        and (len(plain.split()) >= 2 or (allow_single and plain.isalpha() and len(plain) >= 6))
        and bool(_anchors(topic))
        and not _NEGATIVE.search(topic)
        and not re.search(
            r"^(?:about|to|for|in|on|at|from|with|we|our|your|how|why|what|discover|welcome|"
            r"transform|replace|build|create|get|start|learn|explore|meet|try|find|see|join)\b|"
            r"^(?:the )?(?:technology and expertise|(?:fast[- ]growing|global|leading) company)$|"
            r"\b(?:homepage|official website|contact us|about us|future|world|mission|leaders?|"
            r"better|together|innovation|read more|leading|reviews?|competitors?|alternatives?)\b",
            topic,
            re.I,
        )
    )


def _branded_heading(name: str, title: str) -> str:
    fields = re.split(r"\s*[|–—]\s*|\s+-\s+", title)
    if len(fields) == 1:
        fields = re.split(r"\s*:\s*", title)
    if len(fields) != 2:
        return ""
    for brand, topic in (fields, fields[::-1]):
        if brand_name(brand).casefold() == brand_name(name).casefold() and (
            ":" in topic or not re.search(rf"(?<!\w){re.escape(brand_name(name))}(?!\w)", topic, re.I)
        ):
            return topic
    return ""


def title_category(name: str, title: str) -> str:
    """Extract a labelled offering from a company homepage title in either order."""
    return _offering(_branded_heading(name, title))


_LABEL = re.compile(
    r"^(?:(?:operates?|(?:business )?(?:is|are) organi[sz]ed) (?:through|in|into|across) |has |have )?"
    r"(?:(?:two|three|four|five|six|\d+) )?(?:(?:operating|reportable|business) )?"
    r"(?:segments|divisions|business units|products|services|solutions|(?:product )?portfolio)"
    r"(?:\s*[:,–—]\s*| (?:includes?|are|comprises?|consists? of):? +)",
    re.I,
)
_OFFERING_END = re.compile(
    r"[.!?–—]| +(?:for|to|with|that|which|used|designed|across|in|by|so|who|from|helps?)\b", re.I
)


def segment_label(passage: str) -> str:
    """Identify a named operating segment which explicitly supplies something."""
    match = re.match(
        rf"^(?:The|Our) ([A-Z][\w &-]{{2,71}}?(?: \([A-Z][A-Z0-9&-]{{1,9}}\))?) "
        rf"(?i:(?:business |operating )?(?:segment|division) (?:{OFFERING_VERBS})\b)",
        passage,
    )
    return match[1] if match else ""


def branded_predicate(name: str, passage: str) -> str:
    """Locate the seller's verb after a named product, even in a formatted highlight."""
    subject = re.match(
        rf"(?i:(?:the )?{re.escape(brand_name(name))}(?:['’]s)?) +"
        r"(?:[A-Z0-9][\w’'™®-]* +){0,6}"
        r"(?i:platform|service|solution|product|suite|system|software|network|appliance|tool) +",
        passage,
    )
    if not subject:
        return ""
    predicate = passage[subject.end() :]
    return predicate if re.match(rf"(?:{OFFERING_VERBS}) +", predicate, re.I) else ""


def offering_options(name: str, passage: str, *, title: bool) -> list[str]:
    """Read a branded heading, an explicit portfolio label or a seller's list.

    Every emitted phrase must occur verbatim. Abbreviations identify the
    end of a label, never the category itself.
    """
    if _NEGATIVE.search(passage) or re.search(r"[/@<>]|\w\.\w|\b(?:OR|AND|NOT)\b", passage):
        return []
    if title:
        items = _branded_heading(name, passage)
        if items.count(":") == 1:
            # A product subtitle may precede the exact vendor label.
            # Keep each task and its literal, less promotional wording.
            options = []
            for part in items.split(":"):
                if brand_name(name).casefold() in part.casefold():
                    continue
                simpler = re.sub(
                    r"^(?:agentic|(?:AI|cloud)[- ](?:powered|native|driven|enabled)) +",
                    "",
                    part.strip(),
                    flags=re.I,
                )
                for phrase in (part.strip(), simpler):
                    if (topic := _offering(phrase)) and topic not in options:
                        options.append(topic)
            return options
        first = _offering(items)
    elif segment := segment_label(passage):
        items, first = segment, ""
    else:
        subject = re.match(
            rf"(?:{re.escape(brand_name(name))}(?:{_LEGAL})?(?:['’]s?)?|we|our) +", passage, re.I
        )
        predicate = branded_predicate(name, passage)
        rest = predicate or (passage[subject.end() :] if subject else passage)
        # Publisher profiles often give the broad industry before the
        # company's own segment list. Stay within this subject's clause.
        if subject and (
            intro := re.match(
                r"(?:is|are) [\w &-]{1,125}? (?:built around|organi[sz]ed (?:into|around)|operating through) ",
                rest,
                re.I,
            )
        ):
            rest = rest[intro.end() :]
        if label := _LABEL.match(rest):
            items = rest[label.end() :]
            first = ""
        elif subject or predicate:
            first = offering_category(rest) if predicate else infer_category(name, passage)
            seller = re.match(
                rf"(?:{OFFERING_VERBS}|(?:is|are) (?:an? )?(?:leading )?provider of|"
                r"(?:helps?|enables?|empowers?) [\w -]{3,90}? (?:through|with our|using(?: our)?)) +",
                rest,
                re.I,
            )
            items = rest[seller.end() :] if seller else ""
        else:
            return []
    options = [first] if first and first in passage else []
    if not items or ":" in items:
        return options
    items = _OFFERING_END.split(items, maxsplit=1)[0]
    for item in re.split(r"[,;]|(?<=\)) +and +", items, flags=re.I):
        item = re.sub(r"^and +", "", item.strip(), flags=re.I)
        if re.fullmatch(r"or [A-Z][A-Z0-9&-]{1,9}", item):
            continue
        item = re.sub(r" +\([A-Z][A-Z0-9&-]{1,9}\)$", "", item)
        # Keep "oil and gas equipment" intact. A complete first label
        # can also be cited separately from the following offering.
        parts = re.split(r" +and +| *& *", item, maxsplit=1, flags=re.I)
        if len(parts) == 2 and len(parts[0].split()) > 1:
            if len(parts[1].split()) == 1:
                parts.insert(0, item)
        else:
            parts = [item]
        for part in parts:
            if re.search(rf"\b(?:{OFFERING_VERBS}|is|are|was|were|we|our|their)\b", part, re.I):
                continue
            if (topic := _offering(part.strip())) and topic not in options:
                options.append(topic)
    return options


def _forms(word: str) -> set[str]:
    """Allow inflection, not fuzzy substrings or arbitrary synonyms."""
    forms = {word}
    if len(word) >= 6 and word.endswith("ing"):
        base = word[:-3]
        forms.update((base, base + "e"))
        if base[-1] == base[-2]:
            forms.add(base[:-1])
    elif len(word) >= 8 and word.endswith("ement"):
        forms.add(word[:-4])
    return forms


def matches_task(category: str, text: str) -> str:
    """Return the literal, contiguous task phrase covering all specific terms."""
    if not _safe(_plain(category)):
        return ""
    terms = _anchors(category)
    if len(set(terms)) < 2 or len(terms) > 8:
        return ""
    anchors = [_forms(word) for word in terms]
    # When the category already names an activity ("editing"), do not
    # turn a second, unrelated activity ("podcasting") into its object.
    activity = any(word.endswith("ing") for word in terms)
    coordinated = re.search(r"\band\b|&", category, re.I)
    separator = r" +|-| *& *" if coordinated else r" +|-"
    # A narrow window allows "editing podcasts" or "editing of podcasts".
    # Never bridge another activity, punctuation or a sentence boundary.
    words = list(_WORD.finditer(text[:8192]))
    for start, first in enumerate(words):
        if first.start() and re.match(r"[\w@./_-]", text[first.start() - 1]):
            continue
        remaining = anchors.copy()
        end = first.start()
        for word in words[start : start + 8]:
            if end != word.start() and not re.fullmatch(separator, text[end : word.start()]):
                break
            end = word.end()
            term = _singular(word[0])
            if (
                term in {"of", "the", "your", "their", "our"} or (coordinated and term == "and")
            ) and word != first:
                continue
            forms = {term} if activity else _forms(term)
            hit = next((anchor for anchor in remaining if forms & anchor), None)
            if not hit:
                break
            remaining.remove(hit)
            if not remaining:
                phrase = text[first.start() : end]
                if (
                    _safe(_plain(phrase))
                    and _affirmative(text, first.start(), end)
                    and not re.match(r"[\w@/_-]|\.\w", text[end : end + 2])
                ):
                    return phrase
                break
    return ""


def task_phrase(category: str, text: str) -> str:
    """Use an explicit, specific offering. Generic sector membership is insufficient."""
    if not any(len(word) >= 3 for word in _anchors(category)):
        return ""
    return literal_topic(category, text) or matches_task(category, text)
