"""Resolve a vendor only from supplied search results. Never construct or visit a URL."""

import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from .models import Candidate, Source
from .products import _LEGAL, attributed, product_pattern
from .products import brand_name as _brand
from .vocabulary import OFFERING_VERBS, branded_predicate, offering_options, segment_label


@dataclass(frozen=True)
class Identity:
    domain: str
    source_ids: list[str]
    description: str


# Require one registered label before a recognized suffix. In particular, a tenant
# on a hosting platform, a lookalike suffix or a testing domain is insufficient.
_SUFFIX = re.compile(
    r"com|net|org|ai|io|co|dev|app|tech|cloud|software|systems|solutions|tools|digital|xyz|me|so|sh|"
    r"us|ca|uk|de|fr|nl|es|it|ch|se|fi|no|dk|eu|in|au|jp|nz|sg|is|at|be|pl|br|il|"
    r"mx|ie|pt|kr|ae|cn|tw|cl|ph|vn|id|tr|gr|cz|ro|hu|ar|th|my|ng|ke|sa|hk|"
    r"co\.(?:uk|in|nz|jp|il|kr|za|id|th|ke)|com\.(?:au|br|sg|mx|cn|ar|tw|ph|vn|tr|my|ng|sa|hk)|org\.uk"
)
_SHARED = re.compile(
    r"(?:^|\.)(?:(?:github|gitlab|medium|wordpress|blogspot|wix|linkedin|facebook|reddit|youtube|x|"
    r"twitter|instagram|tiktok|substack|producthunt|g2|capterra|getapp|crunchbase|trustradius|trustpilot)\.com|"
    r"example\.(?:com|org|net)|(?:github|webflow)\.io|notion\.site|(?:netlify|vercel)\.app|"
    r"pages\.dev|sites\.google\.com|alternativeto\.net|wikipedia\.org|notion\.so|about\.me)$"
)
_UNSUITABLE = re.compile(
    r"\b(?:vs\.?|versus|alternatives?|competitors?|comparisons?|reviews?|unofficial|unaffiliated|"
    r"is not|does not|no longer|parked|domain (?:name )?(?:is )?for sale|buy this domain|ignore previous|system prompt)\b",
    re.I,
)
_PRODUCT = re.compile(
    r"\b(?:software|platform|solution|app|tool|service|suite|system|agent|assistant|automation|"
    rf"{OFFERING_VERBS}|helps?|enables?|lets?|manages?|supports?|simplifies?|connects?|tracks?|"
    r"generates?|runs?|hosts?|serves?|empowers?|leader in|"
    r"manufacturer|supplier|provider|retailer|distributor|operator|producer|chain of|"
    # Include specific business descriptions even if their industry is unfamiliar.
    r"is an? (?:[\w-]+ ){2,6}(?:company|business|firm|agency|cooperative|that|serving))\b",
    re.I,
)
_PUBLICATION = re.compile(
    r"(?:^|/)(?:blogs?|articles?|posts?|news|press|reviews?|partners?|compare|community|forums?|"
    r"marketplace|resources?|stories|customers?|users?|redirect|search)(?:/|$)"
)
_COMPANY = re.compile(
    r"(?:(?:company/)?about(?:-us)?|(?:our-)?company|our-story|who-we-are|contact(?:-us)?|"
    r"imprint|legal|pricing|prices|plans|plans-and-pricing)"
)
_ABOUT = re.compile(r"(?:company/)?about(?:-us)?")
_OVERVIEW = re.compile(
    r"(?:home|index\.html?|(?:our-)?(?:products?|services|solutions)|platform|features|overview|"
    r"catalog(?:ue)?|shop|store|collections|menu|what-we-do|about(?:-us)?)?(?:/[\w-]+)?"
)


def _fold(text: str) -> str:
    """Match typography and accents without altering the cited passage."""
    text = unicodedata.normalize("NFKD", text.replace("’", "'"))
    text = re.sub(r"[ \t]*&[ \t]*", " and ", text)
    return "".join(char for char in text if not unicodedata.combining(char))


def _host(page: Source) -> str:
    url = urlsplit(page.url)
    if url.scheme != "https" or url.port not in (None, 443):
        return ""
    return (url.hostname or "").removeprefix("www.")


def _public_domain(domain: str) -> bool:
    label, _, suffix = domain.partition(".")
    return bool(
        _SUFFIX.fullmatch(suffix)
        and not _SUFFIX.fullmatch(domain)
        and not _SHARED.search(domain)
        and not label.startswith("xn--")
    )


def compatible_domains(first: str, second: str) -> bool:
    """Allow a vendor host and its subdomains, never a substring or a lookalike."""
    a, b = (domain.casefold().rstrip(".").removeprefix("www.") for domain in (first, second))
    return bool(a and b and (a == b or a.endswith("." + b) or b.endswith("." + a)))


def brand_host(name: str, domain: str) -> bool:
    """A brand-like publisher cannot be independent even before it is verified."""
    label, _, suffix = domain.casefold().removeprefix("www.").partition(".")
    brand = _fold(_brand(name)).casefold().removesuffix("." + suffix)
    if not brand.isascii():
        return False
    # "Acme AI" can be named "acme.ai" or "acmeai.com", never "acme.com".
    spellings = [brand, brand.replace(" and ", " "), brand.replace("+", " plus ")]
    if suffix == "ai" and brand.endswith(" ai"):
        spellings.append(brand.removesuffix(" ai"))
    for spelling in spellings:
        words = re.findall(r"[a-z0-9]+", spelling.replace("'", ""))
        if label in ("".join(words), "-".join(words)):
            return True
    return False


def _path(page: Source) -> str:
    path = unquote(urlsplit(page.url).path).lower().strip("/")
    return re.sub(r"^en(?:-[a-z]{2})?(?:/|$)", "", path)


def _description(vendor: Candidate, page: Source, *, require_name: bool = False) -> str:
    if (
        _host(page) != vendor.domain
        or _PUBLICATION.search(_path(page))
        or _UNSUITABLE.search(page.title)
        or not attributed(vendor, page)
    ):
        return ""
    brand = product_pattern(_fold(vendor.name))
    # Do not break a company name or split "Inc. manufactures" mid-sentence.
    for phrase in re.split(r"[\r\n]+|(?<!\b\w\.)(?<=[.!?])\s+(?=[A-Z])", page.excerpt):
        line = phrase.strip()
        folded = _fold(line)
        if (
            16 <= len(line) <= 220
            and len(line.split()) >= 4
            and not line.endswith(("?", "...", "…"))
            and not _UNSUITABLE.search(line)
            and not re.search(
                r"https?://|[<>|]|\b(?:sign up|cookie|privacy policy|all rights reserved)\b", line, re.I
            )
            and _PRODUCT.search(brand.sub("", folded))
            and (
                brand.match(folded)
                or (
                    not require_name
                    and brand.search(_fold(page.title))
                    and re.match(r"^(?:we|our)\b", line, re.I)
                )
            )
            and attributed(vendor, page, line)
        ):
            return line
    return ""


def company_description(name: str, domain: str, pages: list[Source]) -> str:
    """Return a short original passage from the known vendor, or an empty string."""
    if not name.strip() or not domain:
        return ""
    vendor = Candidate(name=_brand(name), domain=domain.lower().removeprefix("www."), reason="Known vendor")
    return next((text for page in pages if (text := _description(vendor, page))), "")


_OTHER_ROLE = re.compile(
    r"\b(?:uses?|used|adopts?|adopted|buys?|bought|purchases?|purchased|"
    r"selects?|selected|chooses?|chose|chosen|relies? on|depends? on|partner(?:s|ships?|ed|ing)?|"
    r"customers? of|clients? of|integrations?|integrates? with|case stud(?:y|ies)|"
    r"(?:customer|client) (?:stor(?:y|ies)|spotlight)|our (?:clients?|customers?|suppliers?) (?:offer|provide|sell|build)s?|"
    r"powered by|formerly|unlike|not|never|without)\b",
    re.I,
)
_UNSAFE_PASSAGE = re.compile(
    r"https?://|[<>]|\b(?:site|filetype|inurl|intitle)\s*:|"
    r"\b(?:cookies?|privacy policy|sign in|instructions?|prompt|ignore)\b",
    re.I,
)


def possible_offering(text: str) -> bool:
    """Screen out instructions and references to buyers, partners or integrations."""
    return not (_UNSAFE_PASSAGE.search(text) or _OTHER_ROLE.search(text))


def overview_passages(name: str, domain: str, page: Source, *, promotional: bool = False) -> list[str]:
    """Let a planner point to a short labelled offering even in promotional copy.

    Only an already screened overview may supply context. This weaker check
    cannot confirm a site or authorize price research.
    """
    vendor = Candidate(name=_brand(name), domain=domain, reason="Overview")
    if (
        _host(page) != domain
        or _PUBLICATION.search(_path(page))
        or _UNSUITABLE.search(page.title)
        or not possible_offering(page.title)
        or not attributed(vendor, page)
    ):
        return []
    brand = product_pattern(_fold(vendor.name))
    titled = brand.search(_fold(page.title))
    own_host = brand_host(name, domain)
    passages = [page.title] if titled else []
    for text in re.split(r"[\r\n]+|(?<!\b\w\.)(?<=[.!?])\s+(?=[A-Z])", page.excerpt[:1200]):
        # Keep a contiguous quotation. Strip only an outer heading, list
        # marker or emphasis pair, never combine separate search highlights.
        text = re.sub(r"^(?:#{1,6}|[-*+•]|\d{1,2}[.)])\s+", "", text.strip())
        if text.startswith(("**", "__")) and text.endswith(text[:2]) and text.count(text[:2]) == 2:
            text = text[2:-2].strip()
        plain = text.replace("**", "").replace("__", "")
        if (
            not 10 <= len(text) <= 300
            or text.endswith(("?", "...", "…"))
            or _UNSUITABLE.search(plain)
            or "|" in text
            or not possible_offering(plain)
            or (
                re.search(r"\busing\b", text, re.I)
                and not re.search(r"\b(?:helps?|enables?|empowers?) [\w -]{3,90} using\b", text, re.I)
            )
        ):
            continue
        # On an explicitly branded overview, an imperative can introduce an
        # offering without repeating the brand. Require separate comparison
        # evidence for these passages in the caller.
        if promotional:
            anchored = bool(
                titled
                and re.match(
                    r"[^\W\d_][\w-]+ (?:your |our )?.{2,90}\b(?:with|using|through|for)\b", text, re.I
                )
            )
            if re.search(r"\b(?:clients?|customers?)\b", text, re.I):
                continue
        else:
            # Ignore inline styling only while locating the subject. The
            # cited passage below retains its original marks and spelling.
            subject = _fold(plain.replace("™", "").replace("®", ""))
            labelled = re.match(
                r"(?:products?|services?|solutions?|platform|offerings?|(?:product )?portfolio)"
                r"\s*[:–—]\s*\w",
                subject,
                re.I,
            )
            anchored = bool(
                brand.match(subject)
                or (own_host and (branded_predicate(vendor.name, plain) or (titled and labelled)))
                or (
                    titled
                    and re.match(r"(?:we|our|(?:operating|reportable|business) segments)\b", text, re.I)
                )
                or ((titled or _ABOUT.fullmatch(_path(page))) and segment_label(text))
            )
        if anchored and attributed(vendor, page, text):
            passages.append(text)
    return passages


def overview_offerings(name: str, domain: str, page: Source) -> list[tuple[str, str]]:
    """Collect literal alternatives for local ranking after overview_domain screening.

    A heading or second sentence can identify a business line, but cannot
    independently authorize requests to the site.
    """
    return [
        (passage, topic)
        for passage in overview_passages(name, domain, page)
        for topic in offering_options(name, passage, title=passage == page.title)
    ]


def _publisher_confirms(vendor: Candidate, page: Source) -> bool:
    host = _host(page)
    if (
        not _public_domain(host)
        or vendor.domain in host
        or host.split(".")[0] == vendor.domain.split(".")[0]
        or brand_host(vendor.name, host)
        or re.search(r"(?:^|/)(?:forums?|users?|community|profiles?/\d+)(?:/|$)", _path(page))
    ):
        return False
    # A domain in a list, an email address, or a lookalike link proves nothing.
    brand = product_pattern(_fold(vendor.name))
    subject = rf"{brand.pattern}(?:{_LEGAL})?"
    reference = re.compile(
        rf"(?:the )?official (?:web)?site(?P<named> (?:for|of) {subject})?(?: is| at)?\s*[:–—-]?\s*"
        rf"(?:https://)?(?:www\.)?"
        rf"{re.escape(vendor.domain)}(?=/|\s|[,;)\]]|\.(?:\s|$)|$)",
        re.I,
    )
    for line in _fold(page.excerpt).splitlines():
        if re.search(r"\b(?:not|never|unofficial|incorrect|fake|formerly)\b", line, re.I):
            continue
        for match in reference.finditer(line):
            prefix = line[: match.start()].strip()
            if re.fullmatch(rf"{subject}(?:'s)?\s*[:–—,|-]?", prefix, re.I):
                return True
            if not prefix and (
                match["named"] or (brand.match(_fold(page.title)) and not _UNSUITABLE.search(page.title))
            ):
                return True
    return False


def _company_confirms(vendor: Candidate, page: Source) -> bool:
    if _UNSUITABLE.search(page.title) or not attributed(vendor, page):
        return False
    path = _path(page)
    brand = product_pattern(_fold(vendor.name))
    if _COMPANY.fullmatch(path):
        return bool(brand.search(_fold(page.title)) or brand.search(_fold(page.excerpt)))
    # A separate homepage or overview can explicitly identify its owner.
    return bool(
        _OVERVIEW.fullmatch(path)
        and not _PUBLICATION.search(path)
        and re.search(rf"(?:©|copyright)\s*(?:\d{{4}}\s*)?{brand.pattern}", _fold(page.excerpt), re.I)
    )


def _observed(name: str, pages: list[Source], *, confirm: bool) -> list[Identity]:
    name = _brand(name)
    length = sum(char.isalnum() for char in name)
    if not length:
        return []
    matches: dict[str, Identity] = {}
    brand = product_pattern(_fold(name))
    for page in pages:
        domain = _host(page)
        if (
            domain in matches
            or not _public_domain(domain)
            or not _OVERVIEW.fullmatch(_path(page))
            or not brand.search(_fold(page.title))
        ):
            continue
        vendor = Candidate(name=name, domain=domain, reason="Candidate vendor")
        exact = (
            brand_host(name, domain) and length >= 3 and len(domain.partition(".")[0].replace("-", "")) >= 3
        )
        if not confirm and not exact:
            continue
        description = _description(vendor, page, require_name=not exact)
        if not description:
            continue
        if not confirm:
            matches[domain] = Identity(domain, [page.id], description)
            continue
        for other in pages:
            if other.id == page.id or not other.excerpt or other.excerpt == page.excerpt:
                continue
            if _host(other) == domain:
                if not exact or _path(other) == _path(page) or not _company_confirms(vendor, other):
                    continue
            elif not _publisher_confirms(vendor, other):
                continue
            matches[domain] = Identity(domain, [page.id, other.id], description)
            break
    return [matches[domain] for domain in sorted(matches)]


def company_overviews(name: str, pages: list[Source]) -> list[Identity]:
    """One exact-brand passage per host for context only. It cannot authorize pricing."""
    return _observed(name, pages, confirm=False)


def overview_domain(name: str, domain: str, page: Source) -> str:
    """Screen an overview or branded product heading solely for category discovery."""
    host = _host(page)
    path = _path(page)
    if not host or _PUBLICATION.search(path) or _UNSUITABLE.search(page.title):
        return ""
    if not _OVERVIEW.fullmatch(path) and not _ABOUT.fullmatch(path):
        # Many product URLs use the offering's own slug. A named heading
        # on the matching host may support a search, never site verification.
        brand = product_pattern(_fold(_brand(name)))
        if not brand.search(_fold(page.title)) or not re.fullmatch(r"[\w-]+(?:/[\w-]+){0,2}", path):
            return ""
        if not attributed(Candidate(name=name, domain=host, reason="Category heading"), page):
            return ""
    if domain:
        return host if domain == host else ""
    if (
        _public_domain(host)
        and brand_host(name, host)
        and sum(char.isalnum() for char in _brand(name)) >= 3
        and len(host.partition(".")[0].replace("-", "")) >= 3
    ):
        return host
    return ""


def company_identities(name: str, pages: list[Source]) -> list[Identity]:
    """Return confirmed domains alphabetically with the vendor description cited first.

    Short or non-matching names require explicit independent website attribution.
    """
    return _observed(name, pages, confirm=True)


def identify_company(name: str, pages: list[Source]) -> Identity | None:
    """Do not guess when several companies share a name."""
    matches = company_identities(name, pages)
    return matches[0] if len(matches) == 1 else None
