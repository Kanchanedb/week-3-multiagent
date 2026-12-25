"""Bounded Tavily discovery and research. No language model or API calls on import."""

import json
import re
import unicodedata
import weakref
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
from hashlib import sha256
from threading import Lock, Thread, local
from typing import cast
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

from tavily import TavilyClient
from tavily.errors import ForbiddenError, InvalidAPIKeyError, MissingAPIKeyError, UsageLimitExceededError

from .capabilities import assertions
from .models import Candidate, Confidence, ResearchRequest, Source, SourceKind
from .products import ALIAS_TARGETS, attributed, canonical_product, product_pattern
from .runtime import RunControl

# Domain hints are used only after a name appears in a comparison. Unknown
# products can also enter via explicit comparison titles and best-for lists.
_DOMAINS = {
    "Asana": "asana.com",
    "GanttPRO": "ganttpro.com",
    "GanttProject": "ganttproject.net",
    "ClickUp": "clickup.com",
    "Trello": "trello.com",
    "monday.com": "monday.com",
    "Wrike": "wrike.com",
    "Notion": "notion.com",
    "Basecamp": "basecamp.com",
    "Smartsheet": "smartsheet.com",
    "Airtable": "airtable.com",
    "Jira": "atlassian.com",
    "Jira Service Management": "atlassian.com",
    "Confluence": "atlassian.com",
    "Linear": "linear.app",
    "Todoist": "todoist.com",
    "Microsoft Project": "microsoft.com",
    "Microsoft Planner": "microsoft.com",
    "Zoho Projects": "zoho.com",
    "Slack": "slack.com",
    "Microsoft Teams": "microsoft.com",
    "Microsoft Excel": "microsoft.com",
    "Zoom": "zoom.com",
    "Google Meet": "workspace.google.com",
    "Google Drive": "workspace.google.com",
    "Google Chat": "workspace.google.com",
    "Google Sheets": "workspace.google.com",
    "Google Docs": "workspace.google.com",
    "Salesforce": "salesforce.com",
    "HubSpot": "hubspot.com",
    "Pipedrive": "pipedrive.com",
    "Zoho CRM": "zoho.com",
    "Zoho Desk": "zoho.com",
    "Freshsales": "freshworks.com",
    "Freshdesk": "freshworks.com",
    "Zendesk": "zendesk.com",
    "Figma": "figma.com",
    "Canva": "canva.com",
    "Adobe XD": "adobe.com",
    "Shopify": "shopify.com",
    "WooCommerce": "woocommerce.com",
    "Wix": "wix.com",
    "Squarespace": "squarespace.com",
    "BigCommerce": "bigcommerce.com",
    "Teamwork": "teamwork.com",
    "ProofHub": "proofhub.com",
    "PrestaShop": "prestashop.com",
    "Ecwid": "ecwid.com",
    "Square Online": "squareup.com",
    "Big Cartel": "bigcartel.com",
    "Adobe Commerce": "business.adobe.com",
    "Magento": "business.adobe.com",
    "Shift4Shop": "shift4shop.com",
    "OpenCart": "opencart.com",
    "Webflow": "webflow.com",
    "Airbnb": "airbnb.com",
    "Vrbo": "vrbo.com",
    "Booking.com": "booking.com",
    "Expedia": "expedia.com",
    "Plum Guide": "plumguide.com",
    "HomeToGo": "hometogo.com",
    "Agoda": "agoda.com",
    "Tripadvisor": "tripadvisor.com",
    "Vacasa": "vacasa.com",
    "Hipcamp": "hipcamp.com",
    "Holidu": "holidu.com",
    "Trip.com": "trip.com",
}
_COMPARISON = re.compile(
    r"\b(alternatives?|competitors?|vs|versus|compar\w+|similar|instead|rivals?)\b", re.I
)
_NAME = r"[A-Z][\w.+&-]*(?: [A-Z][\w.+&-]*){0,2}"
_STOP = re.compile(
    r"\b(Top|Best|Competitors?|Alternatives?|Comparison|Tool|Software|Review|Pricing|"
    r"Guide|Plan|Free|The|Why|Which|Is|And|Pros|Cons|How|What|Features|For|AI)\b",
    re.I,
)


def _mentions(name: str, text: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I))


def _product_key(name: str) -> str:
    return re.sub(r"\W", "", name.lower().removesuffix(".com"))


_KNOWN_NAMES = {_product_key(name): name for name in _DOMAINS}
_DOTTED_BRANDS = {name.casefold() for name in _DOMAINS if "." in name}


def domain_for(name: str) -> str:
    """Return a known vendor domain, never infer a website from a display name."""
    key = _product_key(canonical_product(name.strip()))
    return _DOMAINS.get(_KNOWN_NAMES.get(key, ""), "")


def _names(target: str, pages: list[Source]) -> list[str]:
    """Extract candidate names without making up domains for new products."""
    names = _KNOWN_NAMES.copy()
    patterns = [
        rf"(?i:{re.escape(target)}\s+(?:vs\.?|versus))\s+({_NAME})",
        rf"^({_NAME})\s+(?i:(?:vs\.?|versus)\s+{re.escape(target)})",
        rf"(?:^|[\n*#]|\d+[.)])\s*({_NAME})\s*[:–—-]\s*(?i:best for)",
    ]
    for page in pages:
        for pattern in patterns:
            for raw in re.findall(pattern, page.title + "\n" + page.excerpt):
                name = raw.strip(".- ")
                if 2 <= len(name) <= 40 and not _STOP.search(name):
                    names.setdefault(_product_key(canonical_product(name)), name)
    self_key = _product_key(canonical_product(target))
    return [n for key, n in names.items() if key != self_key]


def _published(value: str | None) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except (TypeError, ValueError):
        try:
            return parsedate_to_datetime(value).date()
        except (ValueError, TypeError, OverflowError):
            return None


def _source(row: dict, kind: SourceKind) -> Source | None:
    """Drop unusable records. Deduplicate tracking URLs within each evidence type."""
    try:
        raw_url = row.get("url") or ""
        if len(raw_url) > 4096 or not raw_url.isprintable() or any(c.isspace() for c in raw_url):
            return None
        parts = urlsplit(raw_url)
        if not parts.hostname or "." not in parts.hostname or parts.username is not None:
            return None
        pairs = [
            (k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith(("utm_", "gclid", "fbclid"))
        ]
        url = parts._replace(netloc=parts.netloc.lower(), query=urlencode(pairs), fragment="").geturl()
        excerpt = (row.get("content") or "").strip()
        if not excerpt:
            return None
        return Source(
            id=kind[0] + sha256(url.encode()).hexdigest()[:14],
            url=url,
            kind=kind,
            title=(row.get("title") or "").strip()[:350] or parts.hostname,
            excerpt=excerpt[:2200],
            published=_published(row.get("published_date")),
        )
    except (TypeError, AttributeError, ValueError, OverflowError):
        return None


# Category vocabularies describe the buying task. A vendor directory entry alone
# never proves fit. The matched language must appear beside the product name.
_TASK = {
    "projects": r"project (?:management|tracking|planning)|kanban|tasks?|boards?|workflows?|sprint planning|gantt",
    "stores": r"e-?commerce|online (?:stores?|shops?|sales)|storefronts?|checkouts?|inventory|shopping carts?|selling online",
    "stays": r"vacation (?:rentals?|homes?)|(?:holiday|short.term) (?:homes?|rentals?)|whole homes?|home rentals?|"
    r"private (?:homes?|stays?)|book(?:ing)? (?:homes?|stays?|accommodation)|property listings?|lodging",
}
_ADJACENT = {
    "projects": {
        "Slack",
        "Microsoft Teams",
        "Google Meet",
        "Google Chat",
        "Zoom",
        "Figma",
        "Adobe XD",
        "Canva",
    },
    "stores": {"Stripe", "PayPal", "Klaviyo", "Mailchimp", "Google Analytics", "Amazon", "Etsy"},
    "stays": {"Google Maps", "Google Flights", "Priceline Flights", "AirDNA", "Beyond Pricing"},
}


def _sector(req: ResearchRequest) -> str:
    if re.search(r"vacation|rentals?|lodging|accommodation|travel|hospitality", req.industry, re.I):
        return "stays"
    if re.search(r"commerce|online store|shopping cart|online retail", req.industry, re.I):
        return "stores"
    if re.search(r"project|task management|work management", req.industry, re.I):
        return "projects"
    return "other"


def _market(region: str, text: str) -> bool:
    if _product_key(region) in {"us", "usa", "unitedstates", "unitedstatesofamerica"}:
        # Case-sensitive abbreviations prevent "contact us" from counting as US coverage.
        return bool(re.search(r"\b(?:(?i:United States|American)|U\.?S\.?A?)\b", text))
    if _product_key(region) in {"uk", "unitedkingdom", "britain"}:
        return bool(re.search(r"\b(?:United Kingdom|Britain|British|U\.?K)\b", text, re.I))
    return _mentions(region, text)


def _audience(audience: str, text: str) -> bool:
    if _mentions(audience, text):
        return True
    groups = (
        r"small (?:business(?:es)?|(?:remote )?teams?|merchants?|retailers?|sellers?)|SMBs?|startups?",
        r"families|family travel(?:l)?ers?|family groups?",
        r"hosts?|property owners?",
        r"enterprises?|large companies",
    )
    return any(
        re.search(rf"\b(?:{g})\b", audience, re.I) and re.search(rf"\b(?:{g})\b", text, re.I) for g in groups
    )


@dataclass(frozen=True)
class _Match:
    page: Source
    task: str
    direct: bool
    audience: bool
    region: bool
    capability: bool

    def quality(self):
        return self.capability, self.region and self.audience, self.audience, self.region, self.direct


def _match(req: ResearchRequest, name: str, page: Source, sector: str) -> _Match | None:
    # Evaluate the candidate's own clauses, not every word on a multi-product page.
    title, body = page.title, page.excerpt
    # Some publishers shorten monday.com to Monday in head-to-head titles only.
    named = product_pattern(name).search(title) is not None or (
        name == "monday.com" and _mentions("Monday", title)
    )
    direct = (
        named
        and product_pattern(req.company).search(title) is not None
        and bool(re.search(r"\b(?:vs|versus|compar\w+|alternative to)\b", title, re.I))
    )
    pieces = re.split(r"\n+|(?<=[.!?;])\s+|(?=\s[*#]+\s+)", body)
    context = []
    for i, sentence in enumerate(pieces):
        match = product_pattern(name).search(sentence)
        if not match:
            continue
        prefix = sentence[max(0, match.start() - 70) : match.start()]
        if re.search(
            r"integrat(?:es?|ions?) with|connects? to|powered by|add-ons? for|via\s*$", prefix, re.I
        ):
            continue
        context.append(sentence[max(0, match.start() - 75) : match.end() + 145])
        if i + 1 < len(pieces) and re.match(
            r"^(?:(?:it is|it['’]s) )?(?:only available|available only|not available|unavailable) in\b",
            pieces[i + 1],
            re.I,
        ):
            context.append(pieces[i + 1][:80])
    if not direct and not context:
        return None
    if direct:
        context.extend([title, *pieces[:1]])
    local = " ".join(context)
    if re.search(
        r"\b(?:not (?:a |an )?(?:direct |true )?(?:alternative|competitor|substitute)|"
        r"not available in|unavailable in|no longer available)\b",
        local,
        re.I,
    ):
        return None
    task = re.search(rf"\b(?:{_TASK.get(sector, re.escape(req.industry))})\b", local, re.I)
    if not task:
        return None
    scope = title + " " + local
    market = _market(req.region, scope)
    if not market and re.search(
        r"available only in|\bonly available in|\b(?:US|UK|Canada|India|Europe)[- ]only\b", scope, re.I
    ):
        return None
    audience = _audience(req.audience, scope) and not re.search(
        r"too (?:costly|complex)|overwhelming|poor fit|heavy for|unsuitable|not (?:ideal|recommended) for",
        local,
        re.I,
    )
    support = {
        status
        for line in context
        for status, clause in assertions(line, req.capability)
        if product_pattern(name).search(clause)
    }
    required = support == {"supported"}
    return _Match(page, task[0].lower(), direct, audience, market, required)


def _publisher(url: str) -> str:
    """Conservatively group sibling hosts, including common country-code namespaces."""
    labels = (urlsplit(url).hostname or "").rstrip(".").split(".")
    compound = (
        len(labels) > 2
        and len(labels[-1]) == 2
        and labels[-2]
        in {
            "ac",
            "co",
            "com",
            "edu",
            "gov",
            "net",
            "org",
            "ne",
            "or",
        }
    )
    return ".".join(labels[-3:] if compound else labels[-2:])


_VENDOR_SITES = frozenset(_publisher("https://" + host) for host in _DOMAINS.values()) | {
    "hostinger.com",
    "projectmanager.com",
}


def _independent(matches: list[_Match]) -> tuple[list[_Match], list[_Match]]:
    """Group related hosts and reused content before counting outside publishers.

    An excerpt skipped as a second page from publisher A may itself appear on
    publisher B. Connect all such copies before selecting representatives so
    a different search order cannot turn those into two independent votes.
    """
    parents: dict[str, str] = {}
    owners: dict[str, str] = {}

    def publisher_group(site: str) -> str:
        parents.setdefault(site, site)
        while parents[site] != site:
            parents[site] = parents[parents[site]]
            site = parents[site]
        return site

    records = []
    for match in matches:
        page = match.page
        site = _publisher(page.url)
        content = unicodedata.normalize("NFKC", page.excerpt.strip() or page.title).casefold()
        fingerprint = " ".join(re.findall(r"\w+", content))
        if fingerprint:
            owner = owners.setdefault(fingerprint, site)
            parents[publisher_group(site)] = publisher_group(owner)
        records.append((site, match))

    external: dict[str, _Match] = {}
    vendors: dict[str, _Match] = {}
    for site, match in sorted(records, key=lambda row: row[1].quality(), reverse=True):
        group = publisher_group(site)
        bucket = vendors if site in _VENDOR_SITES else external
        bucket.setdefault(group, match)
    # A copy of a known vendor's comparison adds no outside corroboration.
    return [item for group, item in external.items() if group not in vendors], list(vendors.values())


def _rank(req: ResearchRequest, sources: list[Source]) -> list[Candidate]:
    """Order by specific evidence before frequency, without numerical confidence scores."""
    comparisons = [
        p
        for p in sources
        if product_pattern(req.company).search(p.title + " " + p.excerpt)
        and _COMPARISON.search(p.title + " " + p.excerpt)
    ]
    # A cheap negative check avoids splitting every page into sentences for
    # every vendor in the directory. _match still proves a positive hit.
    indexed = [(p, (p.title + " " + p.excerpt).casefold()) for p in comparisons]
    sector = _sector(req)
    ranked = []
    for name in _names(req.company, comparisons):
        if name in _ADJACENT.get(sector, set()):
            continue
        matches: list[_Match] = []
        needle = "monday" if name == "monday.com" else name.casefold()
        for page, content in indexed:
            if needle not in content and (
                name not in ALIAS_TARGETS or not product_pattern(name).search(content)
            ):
                continue
            match = _match(req, name, page, sector)
            if not match:
                continue
            matches.append(match)
        hits, vendors = _independent(matches)
        direct = any(h.direct for h in hits)
        if len(hits) < 2 and not direct and not any(h.direct for h in vendors):
            continue
        region = any(h.region for h in hits)
        audience = any(h.audience for h in hits)
        capability = any(h.capability for h in hits)
        backed = len(hits) >= 2
        confidence: Confidence = (
            "strong"
            if backed and region and audience and (not req.capability or capability)
            else ("moderate" if backed or region or audience else "weak")
        )
        # A single feature comparison cannot displace a corroborated buyer match.
        order = (
            bool(hits),
            confidence == "strong",
            confidence != "weak",
            capability,
            region and audience,
            audience,
            region,
            backed,
            direct,
            len(hits),
        )
        specifics = [f"“{(hits or vendors)[0].task}”"]
        gaps: list[str] = []
        for value, present in [(req.audience, audience), (req.region, region), (req.capability, capability)]:
            if value:
                (specifics if present else gaps).append(value)
        if not backed:
            gaps.append("a second comparison site" if hits else "independent corroboration")
        subject = f"{len(hits)} comparison sites link" if backed else "One comparison site links"
        direct_note = " One compares them head to head." if direct and backed else ""
        reason = (
            f"{subject} {name} to the same use case as {req.company}.{direct_note} "
            f"Evidence covers {', '.join(specifics)}."
        )
        if not hits:
            reason = f"Only vendor comparisons link {name} to {req.company} for {specifics[0]}."
        if vendors:
            publishers = ", ".join(sorted(_publisher(h.page.url) for h in vendors))
            reason += f" Vendor claims from {publishers} do not count as independent evidence."
        if gaps:
            reason += f" Unconfirmed in these comparisons — {', '.join(gaps)}."
        ranked.append(
            (
                order,
                Candidate(
                    name=name,
                    domain=domain_for(name),
                    reason=reason,
                    confidence=confidence,
                    source_ids=[h.page.id for h in [*hits, *vendors]],
                ),
            )
        )
    ranked.sort(key=lambda item: item[1].name.casefold())
    ranked.sort(key=lambda item: item[0], reverse=True)
    picks: list[Candidate] = []
    for _, candidate in ranked:
        if candidate.domain and any(c.domain == candidate.domain for c in picks):
            continue
        picks.append(candidate)
        if len(picks) == 3:
            break
    return picks


# Search hints only. A canonical URL becomes a source only if Tavily returns it.
_PRICE_PATHS = {
    "asana.com": "/pricing",
    "clickup.com": "/pricing",
    "monday.com": "/pricing",
    "trello.com": "/en/pricing",
    "shopify.com": "/pricing",
    "airbnb.com": "/help/article/1857",
}


def _price_priority(source: Source) -> int:
    """Prefer vendor plan or fee schedules over advice articles and promotions."""
    path = urlsplit(source.url).path.lower().rstrip("/")
    host = (urlsplit(source.url).hostname or "").removeprefix("www.")
    if _PRICE_PATHS.get(host) == path:
        return 0
    if re.fullmatch(r"(?:/[a-z]{2}(?:-[a-z]{2})?)?/(?:pricing|plans|fees)", path):
        return 0
    if "/blog/" not in path and re.search(
        r"pricing|plans|service fees|commission", path + source.title, re.I
    ):
        return 1
    return 2


# Deep-agent input supplies only ordinary search terms. Network destination,
# search topic, date window, vendor scope and result limits stay in this module.
_SENSITIVE = re.compile(
    r"\b(?:sk-|tvly-|gh[pousr]_|akia[A-Z0-9]{12}|bearer\b|authorization\b|"
    r"(?:api|private|secret|access)[ _-]?(?:key|token)\b|password\b|credentials?\b|"
    r"secrets?\b|tokens?\b)|[a-z0-9]{28,}",
    re.I,
)
_OPERATOR = re.compile(
    r"\b(?:https?|ftp|www|localhost|filetype|inurl|intitle|site|curl|wget|"
    r"before|after|since|yesterday|tomorrow|today|max[- ]results|search[- ]depth|"
    r"include[- ]domains|exclude[- ]domains|start[- ]date|end[- ]date|(?:19|20)\d\d)\b|"
    r"\b(?:last|past|next)\s+(?:\d+\s+)?(?:days?|weeks?|months?|years?)\b|"
    r"\b(?:ignore|override|disregard)\b.*\b(?:instructions?|prompt|rules?)\b",
    re.I,
)


def _terms(value: str, credential: str, *, model: bool = False) -> str:
    """Reject unsafe text before reserving a search. Error messages never echo it."""
    if not isinstance(value, str) or len(value) > 120 or not value.isprintable():
        raise ValueError("Expected a short, single-line search phrase.")
    text = " ".join(unicodedata.normalize("NFKC", value).split())
    if not text or _SENSITIVE.search(text) or (len(credential) >= 8 and credential in text):
        raise ValueError("Search input must be public research terms.")
    if model:
        # Only word separators are allowed, no operators, URLs or quoted expressions.
        if (
            len(text) > 120
            or len(text.split()) > 16
            or not any(c.isalpha() for c in text)
            or not re.fullmatch(r"[^\W_]+(?:[ '-][^\W_]+)*", text)
            or _OPERATOR.search(text)
            or re.search(r"\b(?:OR|NOT|AND)\b", text)
        ):
            raise ValueError("Use plain topic words without dates, addresses or search operators.")
    else:
        # Names like Booking.com may originate in the curated directory. Never
        # accept arbitrary dotted hosts from search excerpts or scope fields.
        dotted_brand = text.casefold() in _DOTTED_BRANDS
        region = text.upper() in ("U.S.", "U.S.A.", "U.K.")
        if not dotted_brand and not region and not re.fullmatch(r"[\w &+',()’-]+", text):
            raise ValueError("Invalid company or research scope.")
    return text


def _public_result(page: Source, credential: str) -> bool:
    """Source validates the URL. Never publish a reflected secret in any field."""
    data = f"{unquote(page.url)} {page.title} {page.excerpt}"
    if len(credential) >= 8 and credential in data:
        return False
    return not re.search(
        r"\b(?:sk-(?:proj-)?|tvly-)[a-z0-9_-]{8,}|"
        r"\b(?:api[_-]?key|access[_-]?token|token|secret|password|signature)\s*[=:]\s*\S+|"
        r"\bbearer\s+[a-z0-9._-]{8,}",
        data,
        re.I,
    )


def _scoped_query(scope: str, phrase: str) -> str:
    text = " ".join(f"{scope} {phrase}".split())
    if len(text) > 400:
        raise ValueError("Shorten the request or search phrase to preserve the research scope.")
    return text


@dataclass(frozen=True)
class _Query:
    text: str
    kind: SourceKind
    limit: int
    options: dict[str, object] = field(default_factory=dict)

    def key(self) -> str:
        # Date, topic and domain filters are part of the identity. Do not
        # conflate different markets or distinct searches for the same product.
        return json.dumps(
            (" ".join(self.text.split()).casefold(), self.kind, self.limit, self.options), sort_keys=True
        )


class TavilyResearch:
    """Per-run provider pool. Network I/O, limits and result screening live here."""

    def __init__(self, api_key: str, *, follow_up: bool = False, keyless: bool = False):
        if keyless and api_key != "":
            raise ValueError("Public search cannot use an account key.")
        self.keyless = keyless
        if not keyless and (not api_key or not api_key.strip()):
            raise ValueError("Set TAVILY_API_KEY before running live research.")
        self.control: RunControl | None = None
        self._prefix = ""
        self._key = api_key.strip()
        self._lock = Lock()
        self.limit = 18 if follow_up else 14
        self.attempts = 0
        self._stop = ""
        self._failed = False
        self._warnings: set[str] = set()
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="marketlens-search")
        self._results: dict[str, Future[list[Source]]] = {}
        self._worker = local()
        self._sessions = ExitStack()
        # The workflow explicitly closes each owned adapter. Independently
        # constructed adapters also release idle connections when discarded.
        self._cleanup = weakref.finalize(self, self._sessions.close)

    def bind_run(self, control: RunControl, company: str) -> None:
        """Outstanding futures and counters are scoped to one graph."""
        with self._lock:
            if self.control or self._results:
                raise ValueError("Use a new Tavily adapter for each run.")
            self.control = control
            name = " ".join(company.casefold().split())
            self._prefix = sha256((self._key + "\0" + name).encode()).hexdigest() + "."
            if control.cache:
                control.cache.invalidate(self._prefix, control.refresh)

    def close(self) -> None:
        def drain() -> None:
            self._pool.shutdown(wait=True, cancel_futures=True)
            self._cleanup()

        if self.control and self.control.stopped:
            # A worker already inside the provider can finish its bounded read.
            # Keep its own session alive until then and drop queued work.
            self._pool.shutdown(wait=False, cancel_futures=True)
            Thread(target=drain, daemon=True).start()
        else:
            drain()

    @property
    def warnings(self) -> list[str]:
        with self._lock:
            return sorted(self._warnings)

    @property
    def had_failure(self) -> bool:
        """An uncovered vendor domain is a research gap, not a provider failure."""
        with self._lock:
            return self._failed

    @property
    def blocked(self) -> bool:
        with self._lock:
            return bool(self._stop or (self.control and self.control.stopped))

    def _reserve_search(self) -> None:
        # Check again on the worker, so requests queued before a terminal
        # provider error cannot dispatch after it becomes known.
        with self._lock:
            if self._stop:
                raise RuntimeError(self._stop)
            if self.attempts >= self.limit:
                raise RuntimeError("Tavily search budget reached.")
            if self.control:
                self.control.search(keyless=self.keyless)
            self.attempts += 1

    def _client(self) -> TavilyClient:
        # Keep one HTTP session per worker. No session is shared by threads.
        if not hasattr(self._worker, "client"):
            with self._lock:
                client = self._sessions.enter_context(TavilyClient(api_key=self._key))
            client.session.max_redirects = 0
            if self.keyless:
                # The SDK takes an explicit empty string to disable key lookup.
                # Do not inherit .netrc, account routing headers or proxy credentials.
                client.session.trust_env = False
                client.session.proxies.clear()
                for header in ("X-Project-ID", "X-Tavily-Orgid"):
                    client.session.headers.pop(header, None)
                if (
                    client.session.headers.get("X-Tavily-Access-Mode") != "keyless"
                    or "Authorization" in client.session.headers
                    or client.session.auth
                ):
                    raise RuntimeError("Keyless access unavailable. No search sent.")
            self._worker.client = client
        return self._worker.client

    def _failure(self, kind: str, error: Exception) -> RuntimeError:
        # Never propagate provider diagnostics, which may contain credentials.
        status = getattr(getattr(error, "response", None), "status_code", None)
        if isinstance(error, (ForbiddenError, InvalidAPIKeyError, MissingAPIKeyError)) or status in (
            401,
            403,
            432,
            433,
        ):
            stop = "Tavily denied access. Check the API key and project permissions."
        elif isinstance(error, UsageLimitExceededError) or status in (402, 429):
            stop = "Tavily quota or rate limit reached. Remaining searches stopped."
        else:
            stop = ""
        with self._lock:
            self._failed = True
            self._stop = self._stop or stop
            message = self._stop or f"Tavily {kind} request failed. Other available evidence was retained."
            self._warnings.add(message)
        return RuntimeError(message)

    def _query(self, query: str, kind: SourceKind, limit: int, **options) -> list[Source]:
        """One provider attempt. All public methods schedule this through _batch."""
        self._reserve_search()
        topic = options.pop("topic", "news" if kind == "news" else "general")
        try:
            reply = self._client().search(
                query=query,
                topic=topic,
                search_depth="basic",
                max_results=limit,
                include_answer=False,
                include_usage=True,
                timeout=min(18, max(0.01, self.control.remaining)) if self.control else 18,
                **options,
            )
            if self.control and isinstance(reply, dict):
                self.control.search_receipt(reply.get("usage"))
            if not isinstance(reply, dict) or not isinstance(reply.get("results"), list):
                raise ValueError("Invalid provider response")
        except Exception as exc:
            raise self._failure(kind, exc) from None

        results: dict[str, Source] = {}
        for row in reply["results"]:
            source = _source(row, kind)
            if source and _public_result(source, self._key):
                results.setdefault(source.id, source)
                if len(results) >= limit:
                    break
        return list(results.values())

    def _resolve(self, request: _Query) -> list[Source]:
        control = self.control
        if control:
            control.check()
        cache = control.cache if control else None
        if cache and control:
            # Opaque identity partitions sessions further when the provider account changes.
            key = self._prefix + sha256(request.key().encode()).hexdigest()
            cached = cache.get(key, request.kind, control.refresh)
            if cached is not None:
                pages, age = cached
                control.hit(age, request.kind)
                return pages
        results = self._query(request.text, request.kind, request.limit, **request.options)
        if cache and control and not control.stopped:
            control.stage(key, results)
        return results

    def _schedule(self, request: _Query) -> Future[list[Source]]:
        # A duplicate query joins its outstanding request or reads its success.
        # A later explicit request may recover from a transient failure, but
        # this layer never automatically retries a failed POST.
        key = request.key()
        with self._lock:
            future = self._results.get(key)
            if future is None or (future.done() and future.exception() is not None):
                future = self._pool.submit(self._resolve, request)
                self._results[key] = future
            return future

    def _batch(self, requests: list[_Query]) -> list[tuple[SourceKind, list[Source]]]:
        """Launch independent queries together, returning results in plan order."""
        futures = [(r.kind, self._schedule(r)) for r in requests]
        received = []
        failures = []
        for kind, future in futures:
            try:
                results = self.control.wait_for(future) if self.control else future.result()
                received.append((kind, [source.model_copy() for source in results]))
            except RuntimeError as exc:
                failures.append(exc)
        if failures and not received:
            raise failures[0]
        return received

    def validate_scope(self, req: ResearchRequest) -> None:
        """Check all request text before any model or search receives it."""
        if not isinstance(req, ResearchRequest):
            raise ValueError("Expected a research request.")
        for value in (req.company, req.industry, req.audience, req.region):
            _terms(value, self._key)
        if req.capability != "":
            _terms(req.capability, self._key)

    def scoped_search(
        self, req: ResearchRequest, candidate: Candidate | None, kind: str, query: str
    ) -> list[Source]:
        """Only the short topic comes from the model. The graph owns company and scope."""
        self.validate_scope(req)
        if kind not in ("discovery", "pricing", "features", "news"):
            raise ValueError("Invalid research category.")
        if (kind == "discovery") != (candidate is None):
            raise ValueError("Discovery takes no subject. Product research requires a subject.")
        phrase = _terms(query, self._key, model=True)
        if candidate is None:
            scope = (
                f'"{req.company}" alternatives and competitor comparisons '
                f"{req.industry} for {req.audience} in {req.region} {req.capability}"
            )
            return self._batch([_Query(_scoped_query(scope, phrase), "discovery", 10)])[0][1]
        return self._evidence(req, candidate, (cast(SourceKind, kind),), retry=False, phrase=phrase)

    def discover(self, req: ResearchRequest) -> tuple[list[Candidate], list[Source]]:
        self.validate_scope(req)
        queries = (
            f"best alternatives to {req.company} {req.industry} for {req.audience} in {req.region}",
            f'"{req.company}" vs competitors {req.industry} comparison {req.capability} {req.region}'.strip(),
        )
        pages: dict[str, Source] = {}
        for _, results in self._batch([_Query(q[:400], "discovery", 10) for q in queries]):
            for src in results:
                pages.setdefault(src.id, src)
        evidence = list(pages.values())
        return _rank(req, evidence), evidence

    def gather(self, req: ResearchRequest, candidate: Candidate) -> list[Source]:
        self.validate_scope(req)
        return self._evidence(req, candidate, ("pricing", "features", "news"), retry=False)

    def follow_up(self, req: ResearchRequest, candidate: Candidate, kind: str) -> list[Source]:
        """One targeted query. The orchestrator decides if a retry is warranted."""
        self.validate_scope(req)
        if kind in ("positioning", "capability", "limitation", "advantage"):
            kind = "features"
        if kind not in ("pricing", "features", "news"):
            raise ValueError("Unknown research category.")
        return self._evidence(req, candidate, (cast(SourceKind, kind),), retry=True)

    def _evidence(
        self,
        req: ResearchRequest,
        candidate: Candidate,
        kinds: tuple[SourceKind, ...],
        retry: bool,
        phrase: str = "",
    ) -> list[Source]:
        if not isinstance(candidate, Candidate) or candidate.domain != domain_for(candidate.name):
            raise ValueError("Subject and official vendor domain must match.")
        _terms(candidate.name, self._key)
        if "pricing" in kinds and not candidate.domain:
            # Verification cannot accept a price without an approved vendor.
            kinds = tuple(kind for kind in kinds if kind != "pricing")
            with self._lock:
                self._warnings.add(f"{candidate.name} — pricing search skipped. Official domain unverified.")
        today = date.today()
        start = today - timedelta(days=req.news_days - 1)
        queries = [self._plan(req, candidate, kind, start, retry, phrase) for kind in kinds]
        found = []
        for kind, pages in self._batch(queries):
            found.extend(self._filter(candidate, kind, pages, start, today, retry))
        return found

    @staticmethod
    def _plan(
        req: ResearchRequest, candidate: Candidate, kind: SourceKind, start: date, retry: bool, phrase: str
    ) -> _Query:
        name = candidate.name
        domain = candidate.domain.lower()
        options: dict[str, object] = {"include_domains": [domain]} if domain else {}
        sector = _sector(req)
        if kind == "pricing":
            # Canonical landing pages first, then region-specific billing or fee help.
            if sector == "stays":
                role = "host" if re.search("host|property owner", req.audience, re.I) else "guest"
                terms = (
                    f"help center how {role} fees are calculated cancellation taxes"
                    if retry
                    else f"official {role} service fee percentage per booking"
                )
            else:
                unit = "per store transaction fees" if sector == "stores" else "per user"
                terms = (
                    f"billing FAQ {unit} monthly annual {req.capability}"
                    if retry
                    else f"official pricing plans {unit} billed annually"
                )
            hint = domain + _PRICE_PATHS[domain] if not retry and domain in _PRICE_PATHS else ""
            query = f'"{name}" {hint} {terms} {req.region}'
            options["max_age_hours"] = 24
        elif kind == "features":
            task = {
                "stores": "storefront checkout payments",
                "stays": "vacation rental booking protection",
                "projects": "tasks workflows",
            }.get(sector, req.industry)
            angle = "help center availability limits and use cases" if retry else "product features built"
            query = f'"{name}" {req.capability} {task} {angle} for {req.audience} {req.region}'
        else:
            if not retry:
                options.clear()
            options.update(
                start_date=start.isoformat(),
                filter_by_published_date=True,
                include_published_date=True,
                topic="general" if retry else "news",
            )
            subject = {
                "stores": "ecommerce checkout payments",
                "stays": "vacation rentals booking fees",
                "projects": "project management",
            }.get(sector, req.industry)
            angle = "newsroom releases changelog" if retry else "launch product updates announcement"
            query = f'"{name}" {subject} {angle}'
        if phrase:
            if kind == "news":
                query += f" {req.region}"
            query = _scoped_query(query, phrase)
        return _Query(query[:400], kind, 5, options)

    @staticmethod
    def _filter(
        candidate: Candidate, kind: str, pages: list[Source], start: date, today: date, retry: bool
    ) -> list[Source]:
        name, domain = candidate.name, candidate.domain
        found: dict[str, Source] = {}
        for page in pages:
            host = urlsplit(page.url).hostname or ""
            vendor = bool(domain and (host == domain or host.endswith("." + domain)))
            if not attributed(candidate, page):
                continue
            if domain and (kind != "news" or retry) and not vendor:
                continue
            if not vendor and not product_pattern(name).search(page.title + " " + page.excerpt):
                continue
            if kind == "news":
                if not page.published or not start <= page.published <= today:
                    continue
                if not vendor and not product_pattern(name).search(page.title):
                    continue
                if re.search(
                    r"\b(?:stock|shares|earnings|price target|analyst ratings?|dividends?|"
                    r"best|reviews?|guides?|alternatives?|coupons?)\b",
                    page.title,
                    re.I,
                ):
                    continue
            elif re.search(r"\b(?:alternatives?|vs\.?|competitors?)\b", page.title, re.I):
                continue
            found.setdefault(page.id, page)
        if kind == "news":
            return sorted(found.values(), key=lambda page: page.published or date.min, reverse=True)
        if kind == "pricing":
            return sorted(found.values(), key=_price_priority)
        return list(found.values())
