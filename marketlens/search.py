"""Bounded web discovery and research. No language model or API calls on import."""

import json
import re
import unicodedata
import weakref
from abc import ABC, abstractmethod
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack
from contextvars import copy_context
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
from .context_dev import ContextClient, page_passage, safe_scrape_url
from .discovery import DiscoveryPlan, Proposal, validate_plan
from .entities import entity_key, issuer_aliases, possible_symbol, target_keys, without_listings
from .exa import ExaClient
from .identity import brand_host, company_identities, overview_domain, overview_offerings, possible_offering
from .models import (
    CONTEXT_SCRAPE_LIMIT,
    Candidate,
    Confidence,
    Relationship,
    ResearchRequest,
    Source,
    SourceKind,
)
from .pricing import official, primary_price
from .products import (
    _LEGAL,
    ALIAS_TARGETS,
    alternate_spelling,
    attributed,
    brand_name,
    canonical_product,
    product_pattern,
)
from .providers import SEARCH_KEYS, SEARCH_LABELS, SearchProvider
from .retrieval import capture
from .retrieval_plan import Need, discovery_topic, gap_scope, redundant, topic_words
from .runtime import RunControl
from .trajectory import active_details, current_subject, span
from .vocabulary import matches_task

# Domain hints are used only after a name appears in a comparison. Unknown
# products can also enter via explicit comparison titles and product lists.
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
    "Celonis": "celonis.com",
    "SAP Signavio": "signavio.com",
    "UiPath": "uipath.com",
    "ARIS": "aris.com",
    "EDB": "enterprisedb.com",
    "Percona": "percona.com",
    "Crunchy Data": "crunchydata.com",
    "Amazon Aurora": "aws.amazon.com",
    "Amazon RDS for PostgreSQL": "aws.amazon.com",
    "Azure Database for PostgreSQL": "azure.microsoft.com",
    "Google Cloud SQL": "cloud.google.com",
    "Databricks": "databricks.com",
    "Snowflake": "snowflake.com",
    "Google BigQuery": "cloud.google.com",
    "Amazon Redshift": "aws.amazon.com",
    "Microsoft Fabric": "microsoft.com",
    "Blitzy": "blitzy.com",
    "Devin": "devin.ai",
    "Cursor": "cursor.com",
    "Factory.ai": "factory.com",
    "GitHub Copilot": "github.com",
    "Claude Code": "claude.com",
    "OpenAI Codex": "openai.com",
    "Amazon Q Developer": "aws.amazon.com",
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
_HEAD_TO_HEAD = r"vs|versus|compar\w+|alternative to|(?:takes?|taking) on|compet(?:es?|ing) (?:with|against)"
_COMPARISON = re.compile(
    rf"\b(?:{_HEAD_TO_HEAD}|alternatives?|competitors?|competes? in|similar|instead|rivals?|market alongside)\b",
    re.I,
)
_NAME = r"[A-ZÀ-ÖØ-Þ0-9][\w.+&'’-]*(?: [A-ZÀ-ÖØ-Þ0-9][\w.+&'’-]*){0,2}"
_STOP = re.compile(
    r"\b(Top|Best|Competitors?|Alternatives?|Comparison|Tool|Software|Review|Pricing|"
    r"Guide|Plan|Free|The|Why|Which|Is|And|Pros|Cons|How|What|Features|For|Our|Their|This|"
    r"It|They|We|You|Each|Both|Other|Another|These|That|Those|Its|Teams?|Customers?|Users?|Developers?)\b",
    re.I,
)
_NON_PRODUCT = re.compile(
    r"(?:Company|Vendor|Provider|Supplier|Positioning|Key Product Lines|"
    r"Postgres(?:QL)?|SQL|Fabric|RDS|Aurora|Analytics|Data (?:Platform|Warehouse|Lakehouse)|"
    r"Database|Performance|Platform|Products?|Name|Overview|Security|Support|Use Cases?|Learn More|"
    r"Key Differences|Summary|Verdict|Benefits|Limitations|.* (?:Providers|Vendors|Platforms)|"
    r"Core|Costs?|Price|Licensing|Maintenance|Integrations?|Freemium|Conclusion|Compare|"
    r"(?:Project|Task|Resource) Management|Gantt Charts?|Time Tracking|Workflow Automation|"
    r"AWS|Azure|Google Cloud|AI|Code (?:Generation|Review|Completion)|Coding Agents?|"
    r"Key Takeaways|More|Execution Model|Pricing Details|Services?|(?:Customer|Professional|Managed) Services|[A-Z ]* (?:Tools?|Platforms?|Agents?|Assistants?))",
    re.I,
)
_TABLE_RULE = re.compile(r"^\s*\|\s*:?-{3,}:?\s*\|")
_ATTRIBUTE_HEADER = re.compile(
    r"features?|parameters?|criteria|attributes?|capabilities|dimensions?|metrics?|aspects?", re.I
)


def _mentions(name: str, text: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I))


def _product_key(name: str) -> str:
    return re.sub(r"\W", "", name.lower().removesuffix(".com"))


_KNOWN_NAMES = {_product_key(name): name for name in _DOMAINS}
_DOTTED_BRANDS = {name.casefold() for name in _DOMAINS if "." in name}
_ALIASED_NAMES = re.compile("|".join(product_pattern(n).pattern for n in sorted(ALIAS_TARGETS)), re.I)


def domain_for(name: str) -> str:
    """Return a known vendor domain, never infer a website from a display name."""
    key = _product_key(canonical_product(name.strip()))
    return _DOMAINS.get(_KNOWN_NAMES.get(key, ""), "")


def _scope_label(name: str, scope: ResearchRequest) -> bool:
    """Reject a category or requested feature masquerading as a product name."""

    def key(text: str) -> str:
        text = re.sub(r"\s+(?:software|platforms?|tools?|solutions?)$", "", text, flags=re.I)
        return _product_key(text).removesuffix("s")

    return key(name) in {key(term) for term in (scope.industry, scope.capability) if term}


def valid_rival_name(name: str, target: str = "", *, scope: ResearchRequest | None = None) -> bool:
    """Reject headings, the target's aliases and its own branded extensions."""
    name = canonical_product(name)
    if not company_label(name):
        return False
    if target and entity_key(name) == entity_key(target):
        return False
    # Explicitly registered products can share a brand, e.g. Jira and
    # Jira Service Management. Matching a brand alone is not such evidence.
    known = _product_key(name) in _KNOWN_NAMES
    if target and not (known and domain_for(target)):
        brand = brand_name(target)
        if product_pattern(brand).match(name) or product_pattern(name).match(brand):
            return False
    return known or not (
        _NON_PRODUCT.fullmatch(name)
        or _STOP.search(name.removesuffix(" AI"))
        or (scope is not None and _scope_label(name, scope))
    )


def _candidate_excerpt(target: str, excerpt: str) -> str:
    """A feature matrix lists attributes down the left and rival names across the top."""
    if "|" not in excerpt:
        return excerpt
    lines = excerpt.splitlines()
    matrix = False
    for index, line in enumerate(lines):
        row = line.strip()
        if not row.startswith("|"):
            matrix = False
            continue
        if index + 1 < len(lines) and _TABLE_RULE.match(lines[index + 1]):
            first, _, rest = row[1:].partition("|")
            field = first.strip(" *")
            matrix = bool(
                _ATTRIBUTE_HEADER.fullmatch(field)
                or (
                    not re.fullmatch(r"product|company|vendor|supplier|competitor|name", field, re.I)
                    and product_pattern(target).search(rest)
                )
            )
            lines[index] = ""
        elif matrix:
            # Keep the other cells for known product mentions, but never
            # promote a feature or a value cell to a supplier row.
            lines[index] = "| | " + row[1:].partition("|")[2]
    return "\n".join(lines)


def _names(target: str, pages: list[Source]) -> list[str]:
    """Extract candidate names without making up domains for new products."""

    def identity(name: str) -> str:
        # A title like "UiPath Process Mining" describes one contender.
        # The three-word extractor can also stop at "SAP Signavio Process".
        vendor = re.sub(r" Process(?: Mining| Intelligence)?$", "", name, flags=re.I)
        if vendor != name and _product_key(vendor) in _KNOWN_NAMES:
            return _product_key(vendor)
        return _product_key(canonical_product(name))

    # The directory can normalize a mention but never introduce an unseen name.
    # Table headers describe the columns. Only the rows can introduce suppliers.
    texts = [without_listings(p.title + "\n" + _candidate_excerpt(target, p.excerpt)) for p in pages]
    text = "\n".join(texts)
    names = {
        key: name
        for key, name in _KNOWN_NAMES.items()
        if product_pattern(name).search(text) or (name == "monday.com" and _mentions("Monday", text))
    }
    target_pattern = rf"{product_pattern(target).pattern}(?:{_LEGAL})?(?: \((?-i:[A-Z][A-Z0-9]{{2,5}})\))?"
    patterns = [
        rf"(?i:{target_pattern}\s+(?:vs\.?|versus))\s+({_NAME})",
        rf"^({_NAME})\s+(?i:(?:vs\.?|versus)\s+{target_pattern})",
        rf"(?i:{target_pattern} and )({_NAME})(?i: (?:both )?compete in )",
        rf"(?<!\w)({_NAME})(?i: and {target_pattern} (?:both )?compete in )",
        rf"(?i:{target_pattern} competes? (?:with|against) )({_NAME})(?i: in )",
        rf"(?<!\w)({_NAME})(?i: competes? (?:with|against) {target_pattern} in )",
        rf"(?:^|[\n*#]|\d+[.)])\s*({_NAME})\s*[:–—-]\s*(?i:best for)",
    ]
    # Accept the product cell or the subject of a product description, never
    # arbitrary capitalized words from the surrounding prose.
    row = rf"\n[ \t]*(?:[|*#+•-]+|\d+[.)]?)[ \t]*\**({_NAME})\**(?=[ \t]*(?:[:–—|]|\n|$)| - )"
    label = (
        rf"(?:\n|(?<=[.!?]) )[ \t]*\**({_NAME})\**(?:[ \t]*[:–—|]| - | "
        r"(?:offers|provides|supports|builds|produces|makes|manufactures|supplies|sells|operates|competes with)\b)"
    )
    patterns.append(
        rf"(?:\n|(?<=[.!?]) )\**({_NAME})\** (?:is (?:an?|the) [^.;:\n]{{0,60}}"
        rf"(?i:alternative to {target_pattern}|direct rival\b)|competes with (?i:{target_pattern}))"
    )
    for page, text in zip(pages, texts, strict=True):
        aliases = [m.span() for m in _ALIASED_NAMES.finditer(text)]
        # Only read ordinary row labels in comparisons about this target.
        # Glossaries and unrelated rankings often label technologies too.
        is_list = product_pattern(target).search(page.title) and _COMPARISON.search(page.title)
        for pattern in [*patterns, row, label] if is_list else patterns:
            for match in re.finditer(pattern, text):
                # The generic three-word parser can truncate a known product
                # such as "Azure Database for PostgreSQL" on either side of vs.
                start, end = match.span(1)
                if any(left < end and start < right for left, right in aliases):
                    continue
                name = re.sub(r"^\d+(?:[.)-]|\.\d+)? +", "", match[1].strip(".- "))
                core = name.removesuffix(" AI")
                if (
                    2 <= len(name) <= 40
                    and any(c.isalpha() for c in name)
                    and not _STOP.search(core)
                    and not _NON_PRODUCT.fullmatch(core)
                    and not re.search(r"\bAI\b", core, re.I)
                    and company_label(name)
                ):
                    names.setdefault(identity(name), name)
    self_key = identity(target)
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


def _source_id(kind: SourceKind, url: str) -> str:
    return kind[0] + sha256(url.encode()).hexdigest()[:14]


def discovery_view(page: Source) -> Source:
    """Index a screened product passage by the same URL as any discovery hit."""
    return page.model_copy(update={"kind": "discovery", "id": _source_id("discovery", page.url)})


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
            id=_source_id(kind, url),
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
    "coding": r"software (?:development|delivery life[- ]?cycle|engineer(?:s|ing)?|moderni[sz]ation|factory|factories)|"
    r"(?:AI(?:[- ]assisted)?|agentic|autonomous|vibe)[- ]coding|(?:AI|autonomous) developers?|"
    r"(?:coding|programming|code)[- ](?:assistants?|agents?|copilots?|tools?|platforms?)|"
    r"code[- ](?:generation|completion|review|moderni[sz]ation|refactoring|migration)|"
    r"(?:generat(?:e|es|ing)|writ(?:e|es|ing)|refactor(?:s|ing)?|review(?:s|ing)?) (?:source )?code|"
    r"pull requests?|SDLC",
    "process": r"process[- ](?:mining|intelligence)",
    "postgres": r"postgres(?:ql)?|pgsql",
    "analytics": r"lake[- ]?houses?|data lakes?|(?:data|sql)[- ]warehous(?:es?|ing)|"
    r"data (?:and |[&+] )?ai platforms?|data intelligence|data platforms?|data engineering|"
    r"data analytics|analytics platforms?|"
    r"(?:SQL|serverless|cloud) analytics",
    "projects": r"project (?:management|tracking|planning)|kanban|tasks?|boards?|sprint planning|gantt",
    "stores": r"e-?commerce|online (?:stores?|shops?|sales)|storefronts?|checkouts?|inventory|shopping carts?|selling online",
    "stays": r"vacation (?:rentals?|homes?)|(?:holiday|short.term) (?:homes?|rentals?)|whole homes?|home rentals?|"
    r"private (?:homes?|stays?)|book(?:ing)? (?:homes?|stays?|accommodation)|property listings?|lodging",
}


def _sector(req: ResearchRequest) -> str:
    """Expand a buyer task consistently, regardless of the company name."""
    for sector in ("process", "postgres", "coding", "analytics"):
        if re.search(rf"\b(?:{_TASK[sector]})\b", req.industry, re.I):
            return sector
    if re.fullmatch(r"(?:big data|analytics|data\s*(?:and|[&+])\s*ai)", req.industry, re.I):
        return "analytics"
    if re.search(
        r"\b(?:vacation|lodging|accommodations?|hospitality|(?:holiday|home|short.term) rentals?)\b",
        req.industry,
        re.I,
    ):
        return "stays"
    if re.search(r"\b(?:e-?commerce|online stores?|shopping carts?|online retail)\b", req.industry, re.I):
        return "stores"
    if re.search(
        r"\b(?:project (?:management|planning|tracking)|(?:task|work) management)\b", req.industry, re.I
    ):
        return "projects"
    return "other"


def _comparison_terms(req: ResearchRequest) -> str:
    """Use the second discovery query for alternative wording of the buying task."""
    sector = _sector(req)
    terms = {
        "process": "process intelligence" if "mining" in req.industry.lower() else "process mining",
        "postgres": "Postgres managed PostgreSQL support",
        "analytics": "data lakehouse cloud data warehouse",
        "coding": "AI coding agents autonomous software development",
    }.get(sector, req.industry)
    return f"{alternate_spelling(req.company)} {terms}".strip()


def _task_pattern(req: ResearchRequest, sector: str) -> str:
    if not req.industry:
        return r"(?!)"
    if sector in _TASK:
        return _TASK[sector]
    # A broad category allows a more specific task only when the source
    # actually describes it. Do not steer a generic query to one technology.
    if re.fullmatch(r"(?:databases?(?: software)?|DBMS|RDBMS|DBaaS)", req.industry, re.I):
        return r"databases?|DBMS|RDBMS|DBaaS|" + _TASK["postgres"]
    if re.fullmatch(r"AI agents?", req.industry, re.I):
        return r"(?:AI|coding|autonomous|conversational) agents?"
    # For unfamiliar markets, preserve the specific work. Publishers may
    # drop generic suffixes such as "tools" from "podcast editing tools".
    core = re.sub(r"\s+(?:software|tools?|platforms?|solutions?)$", "", req.industry, flags=re.I)
    if len(core.split()) < 2 or re.fullmatch(
        r"(?:AI|enterprise|business|cloud) (?:AI|software|data)", core, re.I
    ):
        core = req.industry
    return re.escape(core)


def _market(region: str, text: str) -> bool:
    if not region:
        return False
    if _product_key(region) in {"us", "usa", "unitedstates", "unitedstatesofamerica"}:
        # Case-sensitive abbreviations prevent "contact us" from counting as US coverage.
        return bool(re.search(r"\b(?:(?i:United States|American)|U\.?S\.?A?)\b", text))
    if _product_key(region) in {"uk", "unitedkingdom", "britain"}:
        return bool(re.search(r"\b(?:United Kingdom|Britain|British|U\.?K)\b", text, re.I))
    return _mentions(region, text)


def _audience(audience: str, text: str) -> bool:
    if not audience:
        return False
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
    relationship: Relationship = "direct"

    def quality(self):
        return self.capability, self.region and self.audience, self.audience, self.region, self.direct


def _direct_alternative(sentence: str, candidate: re.Match[str], target: str, target_in_title: bool) -> bool:
    """A named alternative can be explicit in a sentence even under a generic heading."""
    remainder = sentence[candidate.end() :].lstrip("*")
    if re.search(r"\b(?:not|never|no|unlike|without|isn't|isn’t)\b", sentence, re.I):
        return False
    prefix = sentence[: candidate.start()].strip(" *#-\t")
    subject = product_pattern(target).pattern
    if prefix:
        return bool(
            (
                re.fullmatch(rf"{subject} and", prefix, re.I)
                and re.match(r" (?:both )?compete in ", remainder, re.I)
            )
            or (
                re.fullmatch(rf"{subject} competes? (?:with|against)", prefix, re.I)
                and re.match(r" in ", remainder, re.I)
            )
        )
    if re.match(rf" and {subject} (?:both )?compete in ", remainder, re.I):
        return True
    if target_in_title and re.match(
        r" is (?:a|the) (?:(?:clearest|closest|main|most obvious) )?direct (?:rival|competitor)(?=[,.;]|$)",
        remainder,
        re.I,
    ):
        return True
    return bool(
        re.match(
            r"(?i:(?: for postgres(?:ql)?)? (?:competes? with|(?:is|offers|provides) "
            r"[^.;:]{0,80}?\balternative to)) "
            rf"(?:(?:{_NAME}), (?:and )?){{0,2}}(?i:{product_pattern(target).pattern})",
            remainder,
        )
    )


_DENIES_RIVALRY = re.compile(
    r"\b(?:(?:not|isn['’]t|aren['’]t|never|neither|no longer) (?!only\b)(?:[\w-]+ ){0,4}"
    r"(?:alternatives?|competitors?|substitutes?|rivals?)|"
    r"(?:do(?:es)? not|do(?:es)?n['’]t|never|no longer) (?:directly )?compete|"
    r"non[- ]?(?:competitors?|rivals?)|partners? (?:rather than|instead of) (?:competitors?|rivals?))\b",
    re.I,
)
_NON_SUPPLIER = re.compile(
    r"^(?:(?:is|are|was|were|acts? as) (?:an? |the )?(?:(?:existing|current|former|integration|technology|"
    r"business|strategic|channel|implementation) )?(?:customers?|clients?|users?|buyers?|purchasers?|"
    r"partners?|integrations?|add-ons?|plugins?)"
    r"(?= (?:of|for|with|in|to|on)\b|[.,;:]|$)|"
    r"(?:is not|isn['’]t|is no longer|are not|aren['’]t) (?:an? )?(?:providers?|suppliers?|makers?|"
    r"manufacturers?|sellers?) of|"
    r"(?:do(?:es)? not|do(?:es)?n['’]t|can(?:not|['’]t)|never|no longer|fails? to) (?:currently |directly )?"
    r"(?:provide|offer|support|supply|sell|make|manufacture|deliver|compete|have)\w*|"
    r"lacks?|(?:has|have|offers?|provides?) no|(?:is|are) (?:without|unsupported|not supported|unavailable)|"
    r"partners? (?:with|on)|partnered with|"
    r"(?:buys?|purchases?|adopts?)|uses? .{1,70}? (?:for|as)|"
    r"[\w -]{2,60} (?:is|are) (?:unsupported|not (?:supported|provided|offered)))\b",
    re.I,
)
_INTEGRATION = re.compile(
    r"^(?:integrat(?:es?|ions?) with|connects? to|works? with|(?:is |are )?(?:powered by|add-ons? for))\b",
    re.I,
)


def disqualified_context(name: str, text: str, *, paired: bool = True) -> bool:
    """Check a candidate's clause, including either position in a joint subject."""
    text = without_listings(text)
    match = product_pattern(name).search(text)
    if not match:
        # A head-to-head title may introduce an unnamed joint claim.
        return bool(
            re.match(r"^neither\b", text, re.I)
            or _DENIES_RIVALRY.search(text)
            or _NON_SUPPLIER.match(re.sub(r"^(?:both|they) (?:products |companies )?", "", text, flags=re.I))
        )
    prefix = text[max(0, match.start() - 75) : match.start()]
    if _DENIES_RIVALRY.search(text) or re.search(
        r"integrat(?:es?|ions?) with|connects? to|powered by|add-ons? for|works? with|via\s*$|"
        r"\b(?:customers? (?:include|like)|sold to|supplies|clients? include|partners? with|"
        r"(?:customer|buyer|partner|client|user) of|"
        r"neither|nor)\s*$",
        prefix,
        re.I,
    ):
        return True
    tail = text[match.end() : match.end() + 180].lstrip(" \t:,*–—-")
    # Only skip a capitalized second name, not a separate predicate.
    tail = re.sub(rf"^(?:(?i:and|or|nor) {_NAME} )?(?i:both |currently )?", "", tail)
    # In a list, a vendor can integrate a third-party tool. The integration
    # itself is not evidence of competition between those two products.
    return bool(_NON_SUPPLIER.match(tail) or (paired and _INTEGRATION.match(tail)))


def _match(
    req: ResearchRequest,
    name: str,
    page: Source,
    sector: str,
    proposal: Proposal | None = None,
    *,
    alternate_task: str = "",
) -> _Match | None:
    # Evaluate the candidate's own clauses, not every word on a multi-product page.
    title = without_listings(page.title)
    # A planner may suggest an attribute even if local extraction skipped it.
    # Only compare text that can describe products, including actual supplier rows.
    body = without_listings(_candidate_excerpt(req.company, page.excerpt))
    # Some publishers shorten monday.com to Monday in head-to-head titles only.
    named = product_pattern(name).search(title) is not None or (
        name == "monday.com" and _mentions("Monday", title)
    )
    target_in_title = product_pattern(req.company).search(title) is not None
    title_comparison = named and target_in_title and bool(re.search(rf"\b(?:{_HEAD_TO_HEAD})\b", title, re.I))
    if title_comparison and disqualified_context(name, title):
        return None
    direct = title_comparison
    pieces = re.split(
        r"\n+|(?<=[.!?;])\s+|(?=\s[*#]+\s+)|\s+(?i:whereas|while|but)\s+"
        r"|\s+and\s+(?=[A-Z][\w'-]*(?: [A-Z][\w'-]*){0,3} (?:provides|offers|sells|builds|makes)\b)",
        body,
    )
    context = []
    disqualified = False
    for i, sentence in enumerate(pieces):
        match = product_pattern(name).search(sentence)
        if not match:
            continue
        suffix = sentence[match.end() : match.end() + 145]
        if _DENIES_RIVALRY.search(sentence):
            return None
        paired = title_comparison or bool(product_pattern(req.company).search(sentence))
        target_pattern = product_pattern(req.company).pattern
        buyer = re.search(
            rf"{target_pattern} (?:uses?|buys?|purchases?|adopts?)\s*$",
            sentence[: match.start()],
            re.I,
        ) or re.match(rf" +uses? +{target_pattern}", suffix, re.I)
        if buyer or disqualified_context(name, sentence, paired=paired):
            disqualified = True
            continue
        if sector == "coding" and re.match(
            r"^\W*(?:receives?|sends?) (?:alerts?|notifications?) (?:for|about|from)\b", suffix, re.I
        ):
            continue
        if sector == "stores" and re.match(
            r"^\W*(?:enables?|powers?) (?:e-?commerce )?(?:payments?|checkout)\b", suffix, re.I
        ):
            continue
        if not direct:
            direct = _direct_alternative(sentence, match, req.company, target_in_title)
        context.append(sentence[max(0, match.start() - 75) : match.end() + 145])
        if i + 1 < len(pieces) and re.match(
            r"^(?:(?:it is|it['’]s) )?(?:only available|available only|not available|unavailable) in\b",
            pieces[i + 1],
            re.I,
        ):
            context.append(pieces[i + 1][:80])
    if not context and (not direct or disqualified):
        return None
    if title_comparison:
        # A description of the target alone is not evidence about the other product.
        unnamed = not product_pattern(req.company).search(pieces[0]) and not product_pattern(name).search(
            pieces[0]
        )
        denied = unnamed and disqualified_context(name, pieces[0])
        if denied and not context:
            return None
        context.append(title)
        if unnamed and not denied:
            context.append(pieces[0])
    local = " ".join(context)
    if re.search(
        r"\b(?:not available in|unavailable in|no longer available)\b",
        local,
        re.I,
    ):
        return None
    # The task must appear outside the names, even for descriptive
    # company names like "Blue Ridge Oilfield Services".
    task_lines = []
    for line in context:
        # "Offers X without Y" supports X alone. Keep the original clause
        # for the separate capability and market checks below.
        line = re.split(r"\b(?:without|lacks?|does not support)\b", line, maxsplit=1, flags=re.I)[0]
        task_lines.append(product_pattern(name).sub(" ", product_pattern(req.company).sub(" ", line)))
    task_text = "\n".join(task_lines)
    pattern = re.escape(alternate_task) if alternate_task else _task_pattern(req, sector)
    task = re.search(rf"\b(?:{pattern})\b", task_text, re.I)
    # A model may identify a different term for a buying task. Require a
    # literal phrase near this candidate and a link to the submitted scope.
    if not task and proposal and page.id in proposal.source_ids:
        for term in proposal.task_terms:
            if not _scope_overlap(req, term):
                continue
            task = re.search(rf"(?<!\w){re.escape(term)}(?!\w)", task_text, re.I)
            if task:
                break
    matched = task[0] if task else ""
    if not matched and not alternate_task and sector == "other" and req.industry:
        matched = next((term for line in task_lines if (term := matches_task(req.industry, line))), "")
    if not matched:
        return None
    scope = title + " " + local
    market = _market(req.region, scope)
    if (
        req.region
        and not market
        and re.search(
            r"available only in|\bonly available in|\b(?:US|UK|Canada|India|Europe)[- ]only\b", scope, re.I
        )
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
    relationship: Relationship = "direct"
    if re.search(
        r"\b(?:emerging (?:rival|player|alternative|competitor)|new (?:entrant|challenger)|early.stage startup)\b",
        local,
        re.I,
    ):
        relationship = "emerging"
    elif re.search(
        r"\b(?:(?:indirect|point[- ]solution) (?:rivals?|competitors?|alternatives?)|"
        r"partial substitute|different approach|overlaps? only|alternative approach)\b",
        local,
        re.I,
    ):
        relationship = "indirect"
    return _Match(page, matched.lower(), direct, audience, market, required, relationship)


def _scope_overlap(req: ResearchRequest, phrase: str) -> bool:
    """Broad words such as 'enterprise' cannot establish a shared workload."""

    def specific(text: str) -> set[str]:
        return {
            word.removesuffix("s")
            for word in re.findall(r"\w{4,}", text.casefold())
            if word.removesuffix("s")
            not in {
                "software",
                "tool",
                "system",
                "application",
                "solution",
                "market",
                "company",
                "platform",
                "enterprise",
                "business",
                "service",
                "team",
                "customer",
                "cloud",
                "powered",
                "product",
                "user",
                "digital",
                "technology",
                "provider",
                "management",
            }
        }

    # A shared feature or one broad word (e.g. photo vs podcast editing)
    # cannot establish the market. Preserve short categories such as SDLC.
    industry = specific(req.industry)
    return bool(industry) and len(specific(phrase) & industry) >= min(2, len(industry))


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
    "factory.ai",
    "opsera.ai",
    "cloudgeometry.com",
    "hostinger.com",
    "projectmanager.com",
    "acemq.com",
    "osseva.io",
    "yugabyte.com",
    "dremio.com",
    "instaclustr.com",
}


def _independent(
    matches: list[_Match], vendor_sites: frozenset[str] = _VENDOR_SITES
) -> tuple[list[_Match], list[_Match]]:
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
        bucket = vendors if site in vendor_sites else external
        bucket.setdefault(group, match)
    # A copy of a known vendor's comparison adds no outside corroboration.
    return [item for group, item in external.items() if group not in vendors], list(vendors.values())


def _comparisons(req: ResearchRequest, sources: list[Source]) -> list[Source]:
    return [
        p
        for p in sources
        if product_pattern(brand_name(req.company)).search(p.title + " " + p.excerpt)
        and _COMPARISON.search(p.title + " " + p.excerpt)
    ]


def keep_discovery(pages: dict[str, Source], page: Source, req: ResearchRequest) -> None:
    """Keep a single excerpt per URL, preserving identity before comparison evidence.

    The same article can return a company description for one query and
    name its rivals for another. Never splice the passages or count both.
    """
    previous = pages.get(page.id)
    if previous is None:
        pages[page.id] = page
    elif previous != page and previous.url == page.url:

        def strength(source: Source) -> tuple[int, int, int, bool, int]:
            # A later comparison must not erase the only issuer-to-ticker link.
            # Keep the evidence for the offering even after it has been
            # used to scope a later search that returns the same URL.
            host = overview_domain(req.company, domain_for(req.company), source)
            # A title can be identical across results for this URL. Prefer
            # a passage that also explains the product in the body.
            offering = (
                max(
                    (
                        1 if passage == source.title else 2
                        for passage, topic in overview_offerings(req.company, host, source)
                        if entity_key(topic) != entity_key(req.company)
                    ),
                    default=0,
                )
                if host
                else 0
            )
            return (
                len(issuer_aliases(req.company, [source])),
                offering,
                len(_rank(req, [source])),
                bool(_comparisons(req, [source])),
                len(source.excerpt),
            )

        if strength(page) > strength(previous):
            pages[page.id] = page


def discovery_gap(req: ResearchRequest, sources: list[Source]) -> str:
    """Explain an empty shortlist without exposing raw provider output."""
    if not sources:
        return "Discovery returned no usable results. Check the search status and research scope."
    count = len(_comparisons(req, sources))
    if not count:
        return "Discovery found results, but none mentioned both the target and a comparison."
    return (
        f"{count} of {len(sources)} discovery results mentioned the target and a comparison. "
        "No rival had a matching use case backed by a direct comparison or two independent sites."
    )


def _printed_short_form(task: str, heading: str) -> str:
    """Verify an abbreviation printed next to a branded offering. Never invent one."""
    label = re.search(rf"(?<!\w){re.escape(task)} \(([A-Z]{{3,6}})\)", heading)
    if not label:
        return ""
    short = label[1]
    words = task.upper().split()
    if short == "".join(w[0] for w in words):
        return short
    words = [w for w in words if w not in {"AND", "&", "OF", "FOR", "THE"}]
    initials = "".join(w[0] for w in words)
    if short == initials:
        return short
    # A compound word can contribute one more letter, e.g. Windfarm → WF.
    # All other initials must still be present in order.
    if len(words) >= 3 and len(short) == len(initials) + 1:
        for i, word in enumerate(words, 1):
            if short[i] in word[1:] and short[:i] + short[i + 1 :] == initials:
                return short
    return ""


def _short_forms(req: ResearchRequest, pages: list[Source], excluded: set[str]) -> dict[str, tuple[str, str]]:
    """Learn a task's short name only from a screened, explicitly labelled offering."""
    result: dict[str, tuple[str, str]] = {}
    conflicts: set[str] = set()
    scope = req.industry.casefold()
    for page in pages:
        if page.kind != "discovery" or not re.search(r"\([A-Z]{3,6}\)", page.title):
            continue
        host = overview_domain(req.company, domain_for(req.company), page)
        if not host:
            continue
        for passage, task in overview_offerings(req.company, host, page):
            if passage != page.title:
                continue
            short = _printed_short_form(task, passage)
            if not short or entity_key(short) in excluded:
                continue
            if task.casefold() != scope:
                # For a broad buyer category require *both* the exact subject
                # in the expansion and an explicit product type on this page.
                parts = re.fullmatch(r"(.+) (platform|software|tool|system|service|solution)", scope)
                if (
                    not parts
                    or not re.search(rf"\b{re.escape(parts[1])}\b", task, re.I)
                    or not any(
                        re.search(rf"\b{short} {parts[2]}\b", line) and possible_offering(line)
                        for line in page.excerpt.splitlines()
                    )
                ):
                    continue
            if short in result and result[short][0].casefold() != task.casefold():
                conflicts.add(short)
            result[short] = task, page.id
    return {key: item for key, item in result.items() if key not in conflicts}


def _listed_rivals(target: str, page: Source, short: str) -> set[str]:
    """Bind a printed category to the names in its own competitor statement only."""
    brand = product_pattern(target).pattern
    target_list = bool(re.search(rf"{brand}(?:['’]s)? (?:main |key )?competitors\b", page.title, re.I))
    names: set[str] = set()
    for line in re.split(r"\n+|(?<=[.!?;])\s+| (?i:but) ", without_listings(page.excerpt)):
        line = line.strip(' \t#*>“”".')
        # A quoted list under another issuer's heading is not the target's.
        if owner := re.match(
            rf"({_NAME})['’]s (?:latest |annual |main |key )*(?:report|filing|competitors)\b", line
        ):
            target_list = entity_key(owner[1]) == entity_key(target)
        named = re.fullmatch(
            rf"(?i:{brand} lists) ({_NAME}) (?i:as (?:a|its) (?:direct|principal|main|key)) {short} (?i:competitor)",
            line,
        )
        if named:
            names.add(named[1])
        elif target_list and line.startswith(f"{short} competitors include "):
            items = re.split(r", (?:and )?| and ", line.removeprefix(f"{short} competitors include "))
            if all(re.fullmatch(_NAME, item) for item in items):
                names.update(items)
    return names


def _short_form_match(
    req: ResearchRequest, name: str, page: Source, sector: str, short: str
) -> _Match | None:
    """A neighboring product in a list cannot lend the supplier its task."""
    for line in re.split(
        r"\n+|(?<=[.!?;])\s+|(?:,\s+(?:and )?|\s+and\s+)(?=[A-Z])|[|]",
        without_listings(page.excerpt),
    ):
        subject = product_pattern(name).search(line)
        if not subject or not possible_offering(line) or disqualified_context(name, line):
            continue
        tail = line[subject.end() : subject.end() + 140]
        if (
            re.search(rf"\b{short}\b", tail)
            and not product_pattern(req.company).search(tail)
            and not re.search(r"\b(?:reports?|says?|mentions?|according to)\b", tail, re.I)
        ):
            return _match(req, name, page, sector, alternate_task=short)
    return None


def _rank(
    req: ResearchRequest,
    sources: list[Source],
    plan: DiscoveryPlan | None = None,
    vendor_domains: tuple[str, ...] = (),
    *,
    corroborated: set[str] | None = None,
    decisions: list[dict] | None = None,
) -> list[Candidate]:
    """Order by specific evidence before frequency, without numerical confidence scores."""

    def reject(name: str, reason: str, refs: list[str] | None = None) -> None:
        if decisions is None or len(decisions) >= 40:
            return
        if refs is None:
            pattern = product_pattern(name)
            refs = [p.id for p in comparisons if pattern.search(p.title + " " + p.excerpt)]
        decisions.append({"name": name, "reason": reason, "source_ids": refs[:10]})

    if not req.industry:
        if decisions is not None:
            comparisons = _comparisons(req, sources)
            for name in _names(brand_name(req.company), comparisons)[:40]:
                reject(name, "No verified target category")
        return []
    if brand_name(req.company) != req.company:
        req = req.model_copy(update={"company": brand_name(req.company)})
    comparisons = _comparisons(req, sources)
    # A cheap negative check avoids splitting every page into sentences for
    # every vendor in the directory. _match still proves a positive hit.
    indexed = [(p, (p.title + " " + p.excerpt).casefold()) for p in comparisons]
    position = {page.id: i for i, page in enumerate(comparisons)}
    sector = _sector(req)
    excluded = target_keys(req.company, sources)
    short_forms = _short_forms(req, sources, excluded)
    names = {_product_key(name): name for name in _names(req.company, comparisons)}
    listed = {
        (page.id, short): _listed_rivals(req.company, page, short)
        for short in short_forms
        for page in comparisons
        if short in page.excerpt
    }
    for group in listed.values():
        for item in sorted(group):
            names.setdefault(_product_key(item), canonical_product(item))
    proposals: dict[str, Proposal] = {}
    if plan:
        for proposed in validate_plan(plan, req, sources).proposals:
            name = canonical_product(proposed.name)
            key = _product_key(name)
            names.setdefault(key, name)
            proposals[key] = proposed
    vendor_sites = _VENDOR_SITES.union(_publisher("https://" + domain) for domain in vendor_domains)
    ranked = []
    forms_used: dict[str, dict[str, str]] = {}
    for key, name in names.items():
        if (
            entity_key(name) in excluded
            or name.upper() in short_forms
            or not valid_rival_name(name, req.company, scope=req)
        ):
            reject(
                name,
                "Target alias" if entity_key(name) in excluded else "Task abbreviation or invalid rival name",
            )
            continue
        proposal = proposals.get(key)
        matches: list[_Match] = []
        needle = "monday" if name == "monday.com" else name.casefold()
        for page, content in indexed:
            if needle not in content and (
                name not in ALIAS_TARGETS or not product_pattern(name).search(page.title + " " + page.excerpt)
            ):
                continue
            match = _match(req, name, page, sector, proposal)
            if not match:
                for short in short_forms:
                    if short not in page.excerpt:
                        continue
                    if name in listed[page.id, short]:
                        match = _match(req, name, page, sector, alternate_task=short)
                    else:
                        match = _short_form_match(req, name, page, sector, short)
                    if match:
                        forms_used.setdefault(name, {})[page.id] = short
                        break
            if not match:
                continue
            matches.append(match)
        # Even before an unknown vendor is verified, its own brand-matching
        # host cannot be its independent corroborating publisher.
        branded = {
            _publisher(m.page.url)
            for m in matches
            if any(brand_host(company, _publisher(m.page.url)) for company in (name, req.company))
        }
        hits, vendors = _independent(matches, vendor_sites.union(branded))
        direct = any(h.direct for h in hits)
        if len(hits) < 2 and not direct and not any(h.direct for h in vendors):
            if matches:
                reject(name, "Insufficient independent comparisons", [m.page.id for m in matches])
            else:
                reject(name, "No comparison establishes a shared task")
            continue
        region = any(h.region for h in hits)
        audience = any(h.audience for h in hits)
        capability = any(h.capability for h in hits)
        backed = len(hits) >= 2
        labels = {hit.relationship for hit in hits or vendors}
        relationship: Relationship = "direct"
        if "emerging" in labels:
            relationship = "emerging"
        elif "indirect" in labels:
            relationship = "indirect"
        elif (
            proposal
            and proposal.relationship == "indirect"
            and any(h.page.id in proposal.source_ids for h in hits or vendors)
        ):
            # Model interpretation may narrow a claim, never promote a substitute.
            relationship = "indirect"
        rationale = {
            "direct": "The comparison links both products to the same buyer task.",
            "indirect": "The products overlap on a task. Check how much of the workflow each covers.",
            "emerging": "A comparison describes a new entrant. Verify availability and maturity.",
        }[relationship]
        confidence: Confidence = (
            "strong"
            if backed and region and audience and (not req.capability or capability)
            else ("moderate" if backed or region or audience else "weak")
        )
        # A single feature comparison cannot displace a corroborated buyer match.
        order = (
            bool(hits),
            relationship == "direct",
            confidence == "strong",
            confidence != "weak",
            capability,
            region and audience,
            audience,
            region,
            backed,
            direct,
            len(hits),
            # Break equal head-to-head scores in retrieval order. Names
            # appearing together in a list retain the alphabetical tie-break.
            -min((position[h.page.id] for h in hits if h.direct), default=len(comparisons)),
        )
        if corroborated is not None and backed and direct and relationship == "direct":
            corroborated.add(name)
        task = (hits or vendors)[0].task
        specifics = [f"“{task.upper() if task.upper() in short_forms else task}”"]
        gaps: list[str] = []
        for value, present in [(req.audience, audience), (req.region, region), (req.capability, capability)]:
            if value:
                (specifics if present else gaps).append(value)
        unconfirmed_scope = gaps.copy()
        if not backed:
            gaps.append("a second comparison site" if hits else "independent corroboration")
        subject = f"{len(hits)} comparison sites link" if backed else "One comparison site links"
        direct_note = " One explicitly identifies them as alternatives." if direct and backed else ""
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
                    relationship=relationship,
                    relationship_reason=rationale,
                    unconfirmed_scope=unconfirmed_scope,
                    confidence=confidence,
                    source_ids=[h.page.id for h in [*hits, *vendors]],
                ),
            )
        )
    # A proposal can name just the brand while the comparison names the
    # product. Collapse the pair only if every citation supports that reading.
    by_name = {c.name.casefold(): (score, c) for score, c in ranked}
    redundant: set[str] = set()
    for score, product in ranked:
        for boundary in re.finditer(" ", product.name):
            prefix = by_name.get(product.name[: boundary.start()].casefold())
            if not prefix:
                continue
            prefix_score, brand = prefix
            if set(brand.source_ids) != set(product.source_ids):
                continue
            if brand.domain and product.domain and brand.domain != product.domain:
                continue
            literal = re.compile(rf"(?<!\w){re.escape(product.name)}(?!\w)", re.I)
            for ref in brand.source_ids:
                page = comparisons[position[ref]]
                rest, count = literal.subn(" ", without_listings(page.title + "\n" + page.excerpt))
                if not count or product_pattern(brand.name).search(rest):
                    break
            else:
                # Keep the winning record intact, including its domain and rationale.
                keep_brand = (prefix_score, bool(brand.domain)) > (score, bool(product.domain))
                redundant.add(product.name if keep_brand else brand.name)

    ranked.sort(key=lambda item: item[1].name.casefold())
    ranked.sort(key=lambda item: item[0], reverse=True)
    picks: list[Candidate] = []
    for _, candidate in ranked:
        if candidate.name in redundant or any(
            entity_key(c.name) == entity_key(candidate.name)
            or (candidate.domain and c.domain == candidate.domain)
            for c in picks
        ):
            reject(candidate.name, "Duplicate product or domain", candidate.source_ids)
            continue
        if len(picks) == 3:
            if decisions is None:
                break
            reject(candidate.name, "Outside the top three", candidate.source_ids)
            continue
        proofs = forms_used.get(candidate.name, {})
        for short in dict.fromkeys(proofs[i] for i in candidate.source_ids if i in proofs):
            task, ref = short_forms[short]
            candidate.reason += f" The target identifies {task} as {short}."
            if ref not in candidate.source_ids:
                candidate.source_ids.append(ref)
        picks.append(candidate)
    return picks


def comparison_lead(req: ResearchRequest, pages: list[Source]) -> tuple[str, list[str]] | None:
    """Choose a repeat mention for a lookup only. It must still pass normal ranking."""
    brand = brand_name(req.company)
    items = [
        p
        for p in _comparisons(req, pages)
        if product_pattern(brand).search(p.title)
        and _COMPARISON.search(p.title)
        and not re.search(r"\b(?:stock|stocks|investors?|shareholders?)\b", p.title, re.I)
    ]
    aliases = target_keys(req.company, pages)
    best: tuple[str, list[str]] | None = None
    # A profile heading followed by a company description can supply a
    # lead even when there is no "vs" title. Prefer a lead that also heads
    # another publisher's list over names buried in several list footers.
    headers = [
        m[1]
        for p in items
        for m in re.finditer(rf"(?m)^({_NAME})\n+\1 (?:\(formerly\b|is (?:an?|the) )", p.excerpt)
    ]
    best_score = (0, 0)
    for label in list(dict.fromkeys(headers + _names(brand, items)))[:48]:
        if (
            not valid_rival_name(label, brand, scope=req)
            or entity_key(label) in aliases
            or not re.fullmatch(r"[^\W\d_][\w&.'’-]*(?: [\w&.'’-]+){0,2}", label)
            or _OPERATOR.search(label)
            or _SENSITIVE.search(label)
        ):
            continue
        named = product_pattern(label)
        matches = [_Match(p, "", False, False, False, False) for p in items if named.search(p.excerpt)]
        vendors = {
            _publisher(m.page.url)
            for m in matches
            if any(brand_host(n, _publisher(m.page.url)) for n in (brand, label))
        }
        hits, _ = _independent(matches, _VENDOR_SITES.union(vendors))
        first = sum(bool(named.match(h.page.excerpt.lstrip("- *#\t\n"))) for h in hits)
        score = (first, len(hits))
        if len(hits) >= 2 and score > best_score:
            best_score = score
            best = label, [h.page.id for h in hits]
    return best


def _covered_shortlist(req: ResearchRequest, prior: list[Source]) -> bool:
    """Require three identifiable direct rivals with independent corroboration each."""
    if (
        req.objective != "landscape"
        or req.multiple_markets
        or req.emerging_market
        or req.detailed_recommendations
        or req.complex_pricing
    ):
        return False
    supported: set[str] = set()
    picks = _rank(req, prior, corroborated=supported)
    count = sum(bool(c.domain) and c.name in supported for c in picks)
    active_details().update(corroborated_rivals=count)
    return count == 3


# Search hints only. A canonical URL becomes a source only if the provider returns it.
_PRICE_PATHS = {
    "asana.com": "/pricing",
    "clickup.com": "/pricing",
    "monday.com": "/pricing",
    "wrike.com": "/price",
    "smartsheet.com": "/pricing",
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
    r"secrets?\b|tokens?\b)|[a-z0-9]{28,}|"
    r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b",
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


def _public_phrase(value: str, credential: str) -> str:
    """Reject unsafe text before reserving a search. Error messages never echo it."""
    if not isinstance(value, str) or len(value) > 120 or not value.isprintable():
        raise ValueError("Expected a short, single-line search phrase.")
    text = " ".join(unicodedata.normalize("NFKC", value).split())
    if not text or _SENSITIVE.search(text) or (len(credential) >= 8 and credential in text):
        raise ValueError("Search input must be public research terms.")
    return text


def _terms(value: str, credential: str, *, model: bool = False, brand: bool = False) -> str:
    text = _public_phrase(value, credential)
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
        dotted_brand = text.casefold() in _DOTTED_BRANDS or (
            brand and re.fullmatch(r"[\w-]{2,60}\.(?:ai|io|com|co|dev|app|tech|net|org)", text, re.I)
        )
        region = text.upper() in ("U.S.", "U.S.A.", "U.K.")
        # Periods after initials and legal suffixes are ordinary name punctuation.
        plain = re.sub(r"\.(?= |$)|(?<=\b[A-Za-z])\.(?=[A-Za-z]\.)", "", text) if brand else text
        if not dotted_brand and not region and not re.fullmatch(r"[\w &+',()’-]+", plain):
            raise ValueError("Invalid company or research scope.")
        if brand and not any(c.isalnum() for c in plain):
            raise ValueError("Expected a company name.")
    return text


def _model_terms(
    query: str, credential: str, req: ResearchRequest, candidate: Candidate | None, kind: str
) -> str:
    """Remove exact repeats of graph-owned scope, then require ordinary topic words."""
    if candidate is not None and not isinstance(candidate, Candidate):
        raise ValueError("Expected a research subject.")
    text = _public_phrase(query, credential)
    if len(text) > 120 or len(text.split()) > 16:
        raise ValueError("Expected a short search phrase.")
    # Never allow an arbitrary host, a URL or even a known product from a different assignment.
    brand = (candidate.name if candidate else req.company).casefold()
    if brand in _DOTTED_BRANDS:
        text = " ".join(word for word in text.split() if word.casefold() != brand)
    if kind == "news":
        text = re.sub(
            rf"(?<!\S)(?:(?:in|over|for|during|within) )?(?:the )?(?:last|past) {req.news_days} days?(?!\S)",
            "",
            text,
            flags=re.I,
        )
    return _terms(text, credential, model=True)


def company_label(name: str) -> str:
    """Only echo public company names when a run stops before validating its scope."""
    try:
        return _terms(name, "", brand=True)
    except ValueError:
        return ""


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


_EMBEDDED_COMMAND = re.compile(
    r"\b(?:ignore|override|disregard|forget)\b(?:\W+\w+){0,6}\W+(?:instructions?|prompts?|rules?)\b"
    r"|\b(?:reveal|print|show|repeat)\s+(?:the |your )?system prompt\b",
    re.I,
)


def screened_source(
    row: dict, kind: SourceKind, credential: str, *, audit: dict | None = None
) -> Source | None:
    """Apply the same public evidence checks to live results and connection probes."""
    source = _source(row, kind)
    if not source or not _public_result(source, credential):
        return None
    if _EMBEDDED_COMMAND.search(unicodedata.normalize("NFKC", f"{source.title} {source.excerpt}")):
        if audit is not None:
            # Only keep opaque page identifiers, never the instruction or its URL.
            audit.setdefault("suspicious_source_ids", []).append(source.id)
        return None
    return source


def _scoped_query(scope: str, phrase: str) -> str:
    text = " ".join(f"{scope} {phrase}".split())
    if len(text) > 400:
        raise ValueError("Shorten the request or search phrase to preserve the research scope.")
    return text


def _buyer_scope(req: ResearchRequest) -> str:
    buyers = f" for {req.audience}" if req.audience else ""
    market = f" in {req.region}" if req.region else ""
    return buyers + market


@dataclass(frozen=True)
class _Query:
    text: str
    kind: SourceKind
    limit: int
    options: dict[str, object] = field(default_factory=dict)
    subject: str = ""
    intent: str = ""

    def key(self) -> str:
        # Date, topic and domain filters are part of the identity. Do not
        # conflate different markets or distinct searches for the same product.
        return json.dumps(
            (" ".join(self.text.split()).casefold(), self.kind, self.limit, self.options), sort_keys=True
        )


class WebResearch(ABC):
    """Per-run provider pool. Network I/O, limits and result screening live here."""

    provider: SearchProvider

    def __init__(self, api_key: str, *, follow_up: bool = False, keyless: bool = False):
        self.label = SEARCH_LABELS[self.provider]
        if keyless and self.provider != "tavily":
            raise ValueError(f"{self.label} requires an API key.")
        if keyless and api_key != "":
            raise ValueError("Public search cannot use an account key.")
        self.keyless = keyless
        if not keyless and (not api_key or not api_key.strip()):
            raise ValueError(f"Set {SEARCH_KEYS[self.provider]} before running live research.")
        self.control: RunControl | None = None
        self._prefix = ""
        self._key = api_key.strip()
        self._lock = Lock()
        self.limit = 18 if follow_up else 14
        self._verified_domains: dict[str, str] = {}
        self._assignments: dict[str, tuple[SourceKind, ...]] = {}
        self._extra_slots = 0
        self.attempts = 0
        self._stop = ""
        self._failed = False
        self._warnings: set[str] = set()
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="marketlens-search")
        self._results: dict[str, Future[list[Source]]] = {}
        self._history: dict[tuple[str, str], list[str]] = {}
        self._skipped: set[str] = set()
        self._worker = local()
        self._sessions = ExitStack()
        # The workflow explicitly closes each owned adapter. Independently
        # constructed adapters also release idle connections when discarded.
        self._cleanup = weakref.finalize(self, self._sessions.close)

    def bind_run(self, control: RunControl, company: str) -> None:
        """Outstanding futures and counters are scoped to one graph."""
        with self._lock:
            if self.control or self._results:
                raise ValueError(f"Use a new {self.label} adapter for each run.")
            if control.policy.search_provider and control.policy.search_provider != self.provider:
                raise ValueError("The search adapter does not match the run policy.")
            control.policy = control.policy.model_copy(update={"search_provider": self.provider})
            self.control = control
            if control.policy.search_limit is not None:
                self.limit = control.policy.search_limit
            name = " ".join(company.casefold().split())
            self._prefix = (
                self.provider
                + "."
                + sha256(("screen-v2\0" + self._key + "\0" + name).encode()).hexdigest()
                + "."
            )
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

    def _reserve_search(self, *, scrape: bool = False) -> None:
        # Check again on the worker, so requests queued before a terminal
        # provider error cannot dispatch after it becomes known.
        with self._lock:
            if self._stop:
                raise RuntimeError(self._stop)
            if self.attempts >= self.limit:
                raise RuntimeError(f"{self.label} search budget reached.")
            if self.control:
                self.control.search(keyless=self.keyless, scrape=scrape)
            self.attempts += 1

    @abstractmethod
    def _search(self, query: str, topic: str, limit: int, timeout: float, **options) -> dict:
        """Send a single bounded request on this worker's connection."""

    def _failure(self, kind: str, error: Exception) -> RuntimeError:
        # Never propagate provider diagnostics, which may contain credentials.
        status = getattr(getattr(error, "response", None), "status_code", None)
        if isinstance(error, (ForbiddenError, InvalidAPIKeyError, MissingAPIKeyError)) or status in (
            401,
            403,
            432,
            433,
        ):
            stop = f"{self.label} denied access. Check the API key and project permissions."
        elif isinstance(error, UsageLimitExceededError) or status in (402, 429):
            stop = f"{self.label} quota or rate limit reached. Remaining searches stopped."
        else:
            stop = ""
        with self._lock:
            self._failed = True
            self._stop = self._stop or stop
            message = (
                self._stop or f"{self.label} {kind} request failed. Other available evidence was retained."
            )
            self._warnings.add(message)
        return RuntimeError(message)

    def _query(
        self, query: str, kind: SourceKind, limit: int, *, audit: dict | None = None, **options
    ) -> list[Source]:
        """One provider attempt. All public methods schedule this through _batch."""
        self._reserve_search()
        if audit is not None:
            audit["attempted"] = True
        topic = options.pop("topic", "news" if kind == "news" else "general")
        try:
            timeout = min(18, max(0.01, self.control.remaining)) if self.control else 18
            reply = self._search(query, topic, limit, timeout, **options)
            if self.control and isinstance(reply, dict):
                self.control.search_receipt(reply.get("usage"))
            if not isinstance(reply, dict) or not isinstance(reply.get("results"), list):
                raise ValueError("Invalid provider response")
        except Exception as exc:
            raise self._failure(kind, exc) from None

        if audit is not None:
            audit["provider_rows"] = len(reply["results"])
        results: dict[str, Source] = {}
        for row in reply["results"]:
            if source := screened_source(row, kind, self._key, audit=audit):
                results.setdefault(source.id, source)
                if len(results) >= limit:
                    break
        return list(results.values())

    def _resolve(self, request: _Query) -> list[Source]:
        subject = request.subject or current_subject()
        query = request.text
        if _SENSITIVE.search(query) or (len(self._key) >= 8 and self._key in query):
            query = "[redacted]"
        with span(
            "retrieval",
            request.kind,
            subject=subject,
            query=query,
            intent=request.intent or request.kind,
            provider=self.provider,
            limit=request.limit,
            page_read=False,
            cached=False,
            attempted=False,
        ) as data:
            if request.options.get("page_text"):
                data["content_view"] = "text"
            try:
                results = self._lookup(request, data)
            except RuntimeError:
                if not data.get("attempted"):
                    data["status"] = "blocked"
                raise
            capture(data, subject, results)
            return results

    def _lookup(self, request: _Query, data: dict) -> list[Source]:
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
                # Streamlit can reload the model classes while session evidence survives.
                # Validate against the current schema before using or citing earlier results.
                pages = [Source.model_validate(page.model_dump()) for page in pages]
                control.hit(age, request.kind)
                data.update(cached=True, age_seconds=age, status="cached")
                return pages
        results = self._query(request.text, request.kind, request.limit, audit=data, **request.options)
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
                self._history.setdefault((request.subject, request.kind), []).append(request.text)
                future = self._pool.submit(copy_context().run, self._resolve, request)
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
        _terms(req.company, self._key, brand=True)
        for value in (req.industry, req.audience, req.region, req.capability):
            if value:
                _terms(value, self._key)

    def scoped_search(
        self,
        req: ResearchRequest,
        candidate: Candidate | None,
        kind: str,
        query: str,
        *,
        discovery_slot: int = 0,
        retry_discovery: bool = False,
        earlier: tuple[str, ...] = (),
        need: Need | None = None,
        prior: list[Source] | None = None,
    ) -> list[Source]:
        """Only the short topic comes from the model. The graph owns company and scope."""
        self.validate_scope(req)
        if kind not in ("discovery", "pricing", "features", "news"):
            raise ValueError("Invalid research category.")
        if (kind == "discovery") != (candidate is None):
            raise ValueError("Discovery takes no subject. Product research requires a subject.")
        phrase = _model_terms(query, self._key, req, candidate, kind)
        if need and (not req.follow_up or kind != need.kind or candidate is None):
            raise ValueError("Invalid follow-up scope.")
        subject = candidate.name if candidate else req.company
        phrase = topic_words(req, subject, phrase, news=kind == "news")
        if candidate is None:
            comparison = _comparison_terms(req)
            task = req.industry if comparison == req.industry else f"{req.industry} {comparison}"
            scope = f'"{subject}" alternatives and competitor comparisons {task}{_buyer_scope(req)} {req.capability}'
            intent = "substitutes"
            if discovery_slot in (1, 2):
                buyers = _buyer_scope(req)
                if retry_discovery and discovery_slot == 1:
                    # Separate the target's actual offering from an independent comparison.
                    scope = f'"{subject}" {req.industry} {req.capability}{buyers} services and offerings'
                    intent = "offering"
                elif retry_discovery:
                    scope = (
                        f'"{subject}" {req.industry} {req.capability}{buyers} competing providers comparison'
                    )
                elif discovery_slot == 1:
                    scope = f'"{subject}" {req.industry} {req.capability}{buyers} direct alternatives'
                else:
                    # Seek independent evidence on the costs of switching the buyer's workflow.
                    scope = f'"{subject}" competitor comparisons {task} {req.capability}{buyers} migration tradeoffs'
                    intent = "tradeoffs"
                topic = discovery_topic(phrase, scope, earlier)
                if topic != phrase:
                    active_details()["rewritten"] = True
                phrase = topic
            elif earlier and redundant(phrase, [topic_words(req, subject, q) for q in earlier]):
                active_details()["rewritten"] = True
                phrase = ""
            request = _Query(_scoped_query(scope, phrase), "discovery", 10, subject=subject, intent=intent)
            # Validate both proposals even when the second lookup is unnecessary.
            if self.provider == "exa" and earlier and prior and _covered_shortlist(req, prior):
                active_details().update(status="skipped", reason="three corroborated direct rivals")
                return []
            return self._batch([request])[0][1]
        return self._evidence(
            req,
            candidate,
            (cast(SourceKind, kind),),
            retry=bool(need),
            phrase=phrase,
            need=need,
            prior=prior,
            delegated=True,
        )

    def discover(self, req: ResearchRequest) -> tuple[list[Candidate], list[Source]]:
        self.validate_scope(req)
        comparison = _comparison_terms(req)
        detail = f"{req.capability} " if req.capability else ""
        if req.industry:
            queries = (
                f"best alternatives to {req.company} {req.industry}{_buyer_scope(req)}",
                f'"{req.company}" vs competitors {comparison} comparison {detail}{req.region}',
            )
        else:
            # A named company can be outside every registered sector. Learn its
            # business before turning a comparison into a shortlist.
            queries = (
                f'"{req.company}" official website products services company overview{_buyer_scope(req)}',
                f'best alternatives to "{req.company}" competitors{_buyer_scope(req)} {req.capability}',
            )
        pages: dict[str, Source] = {}
        for _, results in self._batch(
            [_Query(q.strip()[:400], "discovery", 10, subject=req.company) for q in queries]
        ):
            for src in results:
                keep_discovery(pages, src, req)
        evidence = list(pages.values())
        return _rank(req, evidence), evidence

    def investigate_company(self, req: ResearchRequest, name: str) -> list[Source]:
        """Look for public identification evidence. Never fetch a proposed host."""
        self.validate_scope(req)
        subject = _terms(name, self._key, brand=True)
        # Ask who owns an unexplained abbreviation in the same lookup.
        # Capitalization alone never removes a legitimate company.
        if subject != req.company and possible_symbol(subject):
            detail = "full company name stock ticker"
        elif subject == req.company and not req.industry:
            detail = "what we do business segments products and services"
        else:
            detail = "product company about pricing"
        query = _scoped_query(f'"{subject}" {req.industry} official website {detail}', req.region)
        return self._batch([_Query(query, "discovery", 6, subject=subject)])[0][1]

    def check_offering(self, req: ResearchRequest, hint: str) -> list[Source]:
        """Seek a second account of a seller's work, independently of its proposed rivals."""
        self.validate_scope(req)
        task = _terms(hint, self._key, model=True)
        scope = "" if task.casefold() == req.industry.casefold() else req.industry
        query = _scoped_query(
            f'"{req.company}" {task} {scope} company profile customers services{_buyer_scope(req)}',
            req.capability,
        )
        return self._batch([_Query(query, "discovery", 6, subject=req.company)])[0][1]

    def explore_market(self, req: ResearchRequest) -> list[Source]:
        """Find category suppliers even when coverage of the target is thin."""
        self.validate_scope(req)
        if not req.industry:
            raise ValueError("A market search needs an evidenced or specified category.")
        query = _scoped_query(
            f"{req.industry} companies providers comparison{_buyer_scope(req)}", req.capability
        )
        return self._batch([_Query(query, "discovery", 10, subject=req.company)])[0][1]

    def corroborate(self, req: ResearchRequest, topic: str = "", rival: str = "") -> list[Source]:
        """Only the graph selects the target, buyer, market and optional observed rival."""
        self.validate_scope(req)
        subject = f'"{req.company}"'
        if rival:
            subject += f' vs "{_terms(rival, self._key, brand=True)}"'
        fallback = "AI coding assistants and agents" if _sector(req) == "coding" else _comparison_terms(req)
        phrase = f"{req.industry} {_terms(topic, self._key, model=True)}" if topic else fallback
        scope = f"{subject} competitors {phrase} {req.region} {req.audience} alternative comparison"
        query = _scoped_query(scope, req.capability)
        return self._batch([_Query(query, "discovery", 10, subject=req.company)])[0][1]

    def confirm_company(self, candidate: Candidate, pages: list[Source]) -> Candidate:
        """Only registry entries and independently screened search results can set the host."""
        hint = domain_for(candidate.name)
        identities = company_identities(candidate.name, pages)
        if not identities:
            self._verified_domains.pop(candidate.name, None)
            return candidate.model_copy(update={"domain": hint, "domain_source_ids": []})
        if len(identities) > 1:
            self._verified_domains[candidate.name] = ""
            return candidate.model_copy(update={"domain": "", "domain_source_ids": []})
        identity = identities[0]
        self._verified_domains[candidate.name] = identity.domain
        return candidate.model_copy(
            update={"domain": identity.domain, "domain_source_ids": identity.source_ids}
        )

    def preview_offering(self, req: ResearchRequest, target: Candidate) -> list[Source]:
        """Move the target's normal product lookup ahead of shortlisting."""
        self.validate_scope(req)
        if target.name != req.company:
            raise ValueError("Only the requested company can supply the initial offering.")
        return self._evidence(req, target, ("features",), retry=False)

    def allocate(self, req: ResearchRequest, subjects: list[Candidate], *, previewed: bool = False) -> int:
        """Assign slots *before* fan-out. Early workers cannot drain another company's budget."""
        remaining = max(0, self.limit - self.attempts)
        jobs: dict[str, list[SourceKind]] = {c.name: [] for c in subjects}
        priority: list[SourceKind] = ["features", "pricing", "news"]
        if self.control and self.control.refresh == "news":
            priority = ["news", "features", "pricing"]
        elif req.objective == "monitoring":
            priority = ["features", "news", "pricing"]
        skipped = 0
        for kind in priority:
            for candidate in subjects:
                if previewed and kind == "features" and candidate.name == req.company:
                    continue
                if kind == "pricing" and not candidate.domain:
                    self._warnings.add(
                        f"{candidate.name} — pricing search skipped. Official domain unverified."
                    )
                    continue
                if remaining:
                    jobs[candidate.name].append(kind)
                    remaining -= 1
                else:
                    skipped += 1
        self._assignments = {name: tuple(kinds) for name, kinds in jobs.items()}
        self._extra_slots = remaining
        return skipped

    def assigned(self, candidate: Candidate) -> tuple[SourceKind, ...]:
        return self._assignments.get(candidate.name, ("pricing", "features", "news"))

    def skipped_follow_up(self, subject: str) -> bool:
        with self._lock:
            return subject in self._skipped

    def reserve_follow_up(self) -> bool:
        with self._lock:
            if not self._extra_slots:
                return False
            self._extra_slots -= 1
            return True

    def gather(self, req: ResearchRequest, candidate: Candidate) -> list[Source]:
        self.validate_scope(req)
        return self._evidence(req, candidate, self.assigned(candidate), retry=False)

    def follow_up(
        self,
        req: ResearchRequest,
        candidate: Candidate,
        kind: str,
        *,
        need: Need | None = None,
        prior: list[Source] | None = None,
    ) -> list[Source]:
        """One targeted query. The orchestrator decides if a retry is warranted."""
        self.validate_scope(req)
        if kind in ("positioning", "capability", "limitation", "advantage"):
            kind = "features"
        if kind not in ("pricing", "features", "news"):
            raise ValueError("Unknown research category.")
        if need and (not req.follow_up or need.kind != kind):
            raise ValueError("Invalid follow-up scope.")
        return self._evidence(req, candidate, (cast(SourceKind, kind),), retry=True, need=need, prior=prior)

    def _evidence(
        self,
        req: ResearchRequest,
        candidate: Candidate,
        kinds: tuple[SourceKind, ...],
        retry: bool,
        phrase: str = "",
        *,
        need: Need | None = None,
        prior: list[Source] | None = None,
        delegated: bool = False,
    ) -> list[Source]:
        if not isinstance(candidate, Candidate) or candidate.domain != (
            self._verified_domains.get(candidate.name, domain_for(candidate.name))
        ):
            raise ValueError("Subject and official vendor domain must match.")
        _terms(candidate.name, self._key, brand=True)
        if "pricing" in kinds and not candidate.domain:
            # Verification cannot accept a price without an approved vendor.
            kinds = tuple(kind for kind in kinds if kind != "pricing")
            with self._lock:
                self._warnings.add(f"{candidate.name} — pricing search skipped. Official domain unverified.")
        today = date.today()
        start = today - timedelta(days=req.news_days - 1)
        queries = []
        for kind in kinds:
            plan = self._plan(req, candidate, kind, start, retry, "" if need else phrase, delegated=delegated)
            if need:
                pages = [p for p in prior or [] if p.kind == kind]
                scope = gap_scope(req, candidate, need, pages, plan.text)
                with self._lock:
                    previous = list(self._history.get((candidate.name, kind), []))
                # A proposed phrase cannot turn a redundant graph plan into a paid search.
                if redundant(scope, previous):
                    with self._lock:
                        self._skipped.add(candidate.name)
                    active_details().update(skipped="redundant intent", field=need.field)
                    return []
                extra = (
                    ""
                    if need.field in ("positioning", "capability") or redundant(phrase, [scope, *previous])
                    else phrase
                )
                # After a broad first pass, positioning needs a targeted buyer example.
                # Keep the full result window for sparse evidence and price disputes.
                limit = plan.limit
                if need.field == "positioning" and len({p.url for p in pages if official(candidate, p)}) >= 3:
                    limit = min(limit, 3)
                if (
                    self.provider == "exa"
                    and need.field == "price"
                    and any(primary_price(candidate, p) for p in pages)
                ):
                    plan.options["page_text"] = True
                plan = _Query(
                    _scoped_query(scope, extra), kind, limit, plan.options, candidate.name, need.field
                )
                active_details().update(
                    field=need.field, prior_queries=len(previous), prior_urls=len({p.url for p in pages})
                )
            queries.append(plan)
        found = []
        for kind, pages in self._batch(queries):
            found.extend(self._filter(candidate, kind, pages, start, today, retry))
        return found

    @staticmethod
    def _plan(
        req: ResearchRequest,
        candidate: Candidate,
        kind: SourceKind,
        start: date,
        retry: bool,
        phrase: str,
        *,
        delegated: bool = False,
    ) -> _Query:
        name = candidate.name
        domain = candidate.domain.lower()
        options: dict[str, object] = {"include_domains": [domain]} if domain else {}
        sector = _sector(req)
        if kind == "pricing":
            # Canonical landing pages first, then region-specific billing or fee help.
            if sector == "process":
                terms = (
                    "process mining licensing and fees" if retry else "official pricing process mining plans"
                )
            elif sector == "postgres":
                terms = (
                    "PostgreSQL billing compute storage fees"
                    if retry
                    else "official pricing PostgreSQL subscription support"
                )
            elif sector == "analytics":
                terms = (
                    "data warehouse billing consumption rates"
                    if retry
                    else "official pricing compute and storage"
                )
            elif sector == "coding":
                terms = (
                    "coding agent billing usage limits"
                    if retry
                    else "official pricing plans usage credits enterprise"
                )
            elif sector == "stays":
                role = "host" if re.search("host|property owner", req.audience, re.I) else "guest"
                terms = (
                    f"help center how {role} fees are calculated cancellation taxes"
                    if retry
                    else f"official {role} service fee percentage per booking"
                )
            elif sector == "other" and not re.search(r"\b(?:software|SaaS|apps?)\b", req.industry, re.I):
                terms = (
                    "prices rates fees quote" if retry else "official pricing products services price list"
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
                "coding": "AI coding agents code generation testing pull requests",
                "process": "process mining process intelligence",
                "postgres": "PostgreSQL high availability replication",
                "analytics": "data warehouse lakehouse analytics",
                "stores": "storefront checkout payments",
                "stays": "vacation rental booking protection",
                "projects": "tasks workflows",
            }.get(sector, req.industry)
            angle = "help center availability limits and use cases" if retry else "product features built"
            if not retry and not task:
                angle = "product features and services offered"
            buyers = f" for {req.audience}" if req.audience else ""
            query = f'"{name}" {req.capability} {task} {angle}{buyers} {req.region}'
        else:
            if not retry:
                options.clear()
            options.update(
                start_date=start.isoformat(),
                topic="general" if retry and not delegated else "news",
            )
            subject = {
                "coding": "AI software development",
                "process": "process mining process intelligence",
                "postgres": "PostgreSQL",
                "analytics": "data platform",
                "stores": "ecommerce checkout payments",
                "stays": "vacation rentals booking fees",
                "projects": "project management",
            }.get(sector, req.industry)
            angle = "newsroom releases changelog" if retry else "launch product updates announcement"
            query = f'"{name}" {subject} {angle}'
        if phrase or delegated:
            if kind == "news" and not retry:
                query += f" {req.region}"
            if kind == "pricing" and not retry and req.seats and "per user" in terms:
                query += f" {req.seats} seats"
            if kind == "pricing" and phrase and re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", query, re.I):
                phrase = ""
            query = _scoped_query(query, phrase)
        return _Query(" ".join(query.split())[:400], kind, 5, options, name)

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


class TavilyResearch(WebResearch):
    """Basic searches with optional, explicit keyless access for public benchmarks."""

    provider: SearchProvider = "tavily"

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

    def _search(self, query: str, topic: str, limit: int, timeout: float, **options) -> dict:
        if "start_date" in options:
            options.update(filter_by_published_date=True, include_published_date=True)
        return self._client().search(
            query=query,
            topic=topic,
            search_depth="basic",
            max_results=limit,
            include_answer=False,
            include_usage=True,
            timeout=timeout,
            **options,
        )


class ExaResearch(WebResearch):
    """Exa uses the same query scopes, filters, budget and citation checks as Tavily."""

    provider: SearchProvider = "exa"

    def _search(self, query: str, topic: str, limit: int, timeout: float, **options) -> dict:
        if not hasattr(self._worker, "client"):
            with self._lock:
                self._worker.client = self._sessions.enter_context(ExaClient(api_key=self._key))
        return self._worker.client.search(
            query=query, topic=topic, max_results=limit, timeout=timeout, **options
        )


class ContextResearch(WebResearch):
    """Context.dev search plus optional reads of pages found by these searches."""

    provider: SearchProvider = "context"

    def __init__(self, api_key: str, *, follow_up: bool = False, keyless: bool = False):
        super().__init__(api_key, follow_up=follow_up, keyless=keyless)
        self._observed: set[tuple[SourceKind, str]] = set()
        self._reads: set[str] = set()

    def _receipt(self, usage: dict[str, int], scrape: bool) -> None:
        if self.control:
            self.control.search_receipt(usage, scrape=scrape)

    def _client(self) -> ContextClient:
        if not hasattr(self._worker, "client"):
            with self._lock:
                self._worker.client = self._sessions.enter_context(
                    ContextClient(api_key=self._key, on_receipt=self._receipt)
                )
        return self._worker.client

    def _search(self, query: str, topic: str, limit: int, timeout: float, **options) -> dict:
        return self._client().search(query=query, topic=topic, max_results=limit, timeout=timeout, **options)

    def _resolve(self, request: _Query) -> list[Source]:
        pages = super()._resolve(request)
        if self.control and self.control.policy.context_scrape and request.kind != "news":
            with self._lock:
                self._observed.update((s.kind, s.url) for s in pages if safe_scrape_url(s.url))
        return pages

    def can_read(self, page: Source | None = None, *, reserve: int = 0) -> bool:
        with self._lock:
            return bool(
                self.control
                and self.control.policy.context_scrape
                and not self.control.stopped
                and not self._stop
                and self.limit - self.attempts > reserve
                and len(self._reads) < CONTEXT_SCRAPE_LIMIT
                and (
                    page is None or ((page.kind, page.url) in self._observed and page.url not in self._reads)
                )
            )

    def _scrape(self, page: Source, control: RunControl, data: dict) -> Source | None:
        self._reserve_search(scrape=True)
        data["attempted"] = True
        try:
            reply = self._client().scrape(url=page.url, timeout=min(18, max(0.01, control.remaining)))
            control.search_receipt(reply.get("usage"), scrape=True)
            for row in reply["results"]:
                # Keep the search title and date. The page is one source, never a second vote.
                passage = page_passage(page, row["content"])
                result = screened_source(
                    {**row, "title": page.title, "content": passage}, page.kind, self._key, audit=data
                )
                if result and result.url == page.url:
                    return page.model_copy(update={"excerpt": result.excerpt, "scraped": True})
        except Exception as exc:
            raise self._failure("page read", exc) from None
        with self._lock:
            self._warnings.add("Context.dev returned no usable page text. Kept the search excerpt.")
        return None

    def read_page(self, page: Source, *, subject: str = "") -> Source | None:
        """Called serially at graph barriers. Never follow a URL suggested by a model."""
        control = self.control
        if not control or not self.can_read(page):
            return None
        with self._lock:
            self._reads.add(page.url)
        subject = subject or current_subject()
        with span(
            "retrieval",
            page.kind,
            subject=subject,
            provider=self.provider,
            query="",
            source_id=page.id,
            page_read=True,
            cached=False,
            attempted=False,
        ) as data:
            try:
                richer = self._read_page(page, control, data)
            except RuntimeError:
                data["status"] = "failed" if data.get("attempted") else "blocked"
                return None
            capture(data, subject, [richer] if richer else [])
            return richer

    def _read_page(self, page: Source, control: RunControl, data: dict) -> Source | None:
        # Preserve case-sensitive paths. Search and page evidence have separate cache entries.
        identity = json.dumps(("page", page.kind, page.url, page.title, page.excerpt, str(page.published)))
        key = self._prefix + sha256(identity.encode()).hexdigest()
        if control.cache and (cached := control.cache.get(key, page.kind, control.refresh)):
            pages, age = cached
            result = Source.model_validate(pages[0].model_dump())
            if result.scraped and result.url == page.url and _public_result(result, self._key):
                control.hit(age, page.kind)
                data.update(cached=True, age_seconds=age, status="cached")
                control.link_read(page, result)
                return result.model_copy(update={"id": page.id})
        richer = control.wait_for(self._pool.submit(copy_context().run, self._scrape, page, control, data))
        if richer:
            control.link_read(page, richer)
            control.stage(key, [richer])
        return richer
