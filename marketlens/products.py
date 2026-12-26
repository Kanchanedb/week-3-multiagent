"""Attribution rules for product families on shared vendor websites."""

import re
from functools import lru_cache
from urllib.parse import unquote, urlsplit

from .models import Candidate, Source

# Use the same spellings to normalize a submitted name and to find its mentions
# in comparisons. Product-specific words matter here: "SQL" or "Fabric" alone
# should never turn into a contender.
_PRODUCT_PATTERNS = {
    "Blitzy": r"blitzy(?: ai)?",
    "Devin": r"(?:cognition(?:['’]s)? )?devin(?: ai)?",
    "Cursor": r"cursor(?: ai)?",
    "OpenAI Codex": r"(?:openai )?codex",
    "Factory.ai": r"factory\.ai|factory droids?|(?-i:Factory)(?=[^.;\n]{0,80}\bDroids?\b)",
    "EDB": r"(?:edb(?:\s*\(enterprise ?db\))?|enterprise ?db(?:\s*\(edb\))?)"
    r"(?: postgres(?:ql)?(?: ai| advanced server)?)?",
    "Databricks": r"databricks",
    "Snowflake": r"snowflake",
    "Google BigQuery": r"(?:google (?:cloud )?)?bigquery",
    "Amazon Redshift": r"(?:(?:amazon|aws) )?redshift",
    "Microsoft Fabric": r"microsoft fabric",
    "Crunchy Data": r"crunchy (?:data|bridge)",
    "Percona": r"percona",
    "Amazon Aurora": r"(?:(?:amazon|aws) aurora(?: postgres(?:ql)?)?|aurora postgres(?:ql)?)",
    "Amazon RDS for PostgreSQL": r"(?:(?:amazon|aws) )?rds (?:for )?postgres(?:ql)?",
    "Azure Database for PostgreSQL": r"(?:microsoft )?azure (?:database for )?postgres(?:ql)?",
    "Google Cloud SQL": r"(?:google )?cloud sql",
}

# The short slugs are URLs, not product aliases in prose (e.g. "teams").
# Explicit sibling evidence always overrides a generic vendor match.
_FAMILIES: dict[str, dict[str, tuple[str, str]]] = {
    "github.com": {
        "github copilot": (r"github copilot", r"(?:features/)?copilot"),
    },
    "openai.com": {
        "openai codex": (_PRODUCT_PATTERNS["OpenAI Codex"], r"codex"),
    },
    "claude.com": {
        "claude code": (r"claude code", r"(?:product/)?claude-code"),
    },
    "microsoft.com": {
        "microsoft project": (r"(?:microsoft|ms) project", r"(?:microsoft-)?project"),
        "microsoft teams": (r"(?:microsoft|ms) teams", r"(?:microsoft-)?teams"),
        "microsoft excel": (r"(?:microsoft|ms) excel", r"(?:microsoft-)?excel"),
        "microsoft planner": (r"microsoft planner", r"(?:microsoft-)?planner"),
        "microsoft fabric": (_PRODUCT_PATTERNS["Microsoft Fabric"], r"(?:microsoft-)?fabric"),
        "azure database for postgresql": (
            _PRODUCT_PATTERNS["Azure Database for PostgreSQL"],
            r"(?:azure-database-for-)?postgresql",
        ),
    },
    "aws.amazon.com": {
        "amazon q developer": (r"amazon q developer", r"q/developer"),
        "amazon redshift": (_PRODUCT_PATTERNS["Amazon Redshift"], r"redshift"),
        "amazon aurora": (_PRODUCT_PATTERNS["Amazon Aurora"], r"aurora(?:-postgresql)?"),
        "amazon rds for postgresql": (
            _PRODUCT_PATTERNS["Amazon RDS for PostgreSQL"],
            r"rds(?:/|-)(?:for-)?postgresql",
        ),
    },
    "zoho.com": {
        "zoho projects": (r"zoho projects", r"projects"),
        "zoho crm": (r"zoho crm", r"crm"),
        "zoho desk": (r"zoho desk", r"desk"),
    },
    "google.com": {
        "google meet": (r"google meet", r"meet"),
        "google chat": (r"google chat", r"chat"),
        "google docs": (r"google docs", r"docs"),
        "google sheets": (r"google sheets", r"sheets"),
        "google drive": (r"google drive", r"drive"),
        "google bigquery": (_PRODUCT_PATTERNS["Google BigQuery"], r"bigquery"),
        "google cloud sql": (_PRODUCT_PATTERNS["Google Cloud SQL"], r"(?:cloud-)?sql"),
    },
    "atlassian.com": {
        "jira": (
            r"(?:atlassian )?jira(?! service management\b)(?: software)?",
            r"jira(?:-software)?(?!/service-management(?:/|$))",
        ),
        "confluence": (r"(?:atlassian )?confluence", r"confluence"),
        "trello": (r"trello", r"trello"),
        "jira service management": (
            r"jira service management",
            r"jira-service-management|jira/service-management",
        ),
    },
    "adobe.com": {
        "adobe xd": (r"adobe xd", r"xd"),
        "adobe commerce": (r"adobe commerce", r"commerce"),
        "magento": (r"magento", r"magento"),
    },
    "freshworks.com": {
        "freshsales": (r"freshsales", r"freshsales"),
        "freshdesk": (r"freshdesk", r"freshdesk"),
    },
}


def _key(name: str) -> str:
    return re.sub(r"\W", "", name.casefold())


_BY_PRODUCT = {_key(name): (name, family) for family in _FAMILIES.values() for name in family}


# Only these names can broaden an input product's identity. Generic words
# such as "project", "meet" and "teams" remain URL hints, never prose aliases.
_ALIASES = {
    "msproject": "Microsoft Project",
    "msteams": "Microsoft Teams",
    "msexcel": "Microsoft Excel",
    "jirasoftware": "Jira",
    "atlassianjira": "Jira",
    "atlassianjirasoftware": "Jira",
    "atlassianconfluence": "Confluence",
}

ALIAS_TARGETS = frozenset(_ALIASES.values()) | frozenset(_PRODUCT_PATTERNS)

# Alternate names may broaden how we spell the target in a search.
# They do not assign an industry or identify a competitor.
_SEARCH_SPELLINGS = {"EDB": ("EDB", "EnterpriseDB")}


def alternate_spelling(name: str) -> str:
    spellings = _SEARCH_SPELLINGS.get(canonical_product(name), ())
    return next((s for s in spellings if not _key(name).startswith(_key(s))), "")


_LEGAL = (
    r"(?:,?\s+(?:incorporated|inc|corporation|corp|limited|l\.?l\.?[cp]|plc|"
    r"(?:pvt\.? |pte\.? |pty\.? |private |co\.?,? )?ltd|gmbh(?: (?:&|and) co\.? kg)?|ag|s\.?a\.?s?|"
    r"s\.?r\.?l|b\.?v|n\.?v|oy|ab|(?<!& )(?<!and )co(?:mpany)?))\.?"
)


def brand_name(name: str) -> str:
    """Remove a trailing legal form without deleting product or business descriptors."""
    return re.sub(_LEGAL + "$", "", " ".join(name.split()), flags=re.I)


@lru_cache(maxsize=256)
def canonical_product(name: str) -> str:
    normalized = " ".join(name.split())
    for product, pattern in _PRODUCT_PATTERNS.items():
        if re.fullmatch(pattern, normalized, re.I):
            return product
    return _ALIASES.get(_key(name), name)


@lru_cache(maxsize=256)
def product_pattern(name: str) -> re.Pattern[str]:
    product = canonical_product(name)
    rules = _BY_PRODUCT.get(_key(product))
    alias = rules[1][rules[0]][0] if rules else _PRODUCT_PATTERNS.get(product, re.escape(name))
    return re.compile(rf"(?<!\w)(?:{alias})(?!\w)", re.I)


def attributed(candidate: Candidate, source: Source, passage: str | None = None) -> bool:
    """A shared host identifies the vendor. A separate signal identifies the product."""
    rules = _BY_PRODUCT.get(_key(canonical_product(candidate.name)))
    if rules:
        name, family = rules
    else:
        # Do not grant a new or misspelled product a vendor-wide exception.
        # Until its slugs are registered, require an explicit product name.
        domain = candidate.domain.casefold()
        shared = next(
            (group for host, group in _FAMILIES.items() if domain == host or domain.endswith("." + host)),
            None,
        )
        if not shared:
            return True
        name = candidate.name
        family = {**shared, name: (re.escape(name), "")}

    url = urlsplit(source.url)
    path = unquote(url.path).casefold()
    host = url.hostname or ""
    if name == "github copilot" and (host == "github.com" or host.endswith(".github.com")):
        # A public repository can mention Copilot without being a GitHub product page.
        if host in ("github.com", "www.github.com"):
            if not re.match(r"^/(?:features/)?copilot(?:/|$)", path):
                return False
        elif host != "docs.github.com":
            return False
    if candidate.domain and host.endswith("." + candidate.domain):
        path = "/" + host.removesuffix("." + candidate.domain).replace(".", "/") + path

    anchored = name == "trello" and candidate.domain == "trello.com"
    named_passage = False
    body_products = set()
    for product, (_, slug) in family.items():
        pattern = product_pattern(product)
        if pattern.search(source.title) or (slug and re.search(rf"/(?:{slug})(?:/|$)", path)):
            if product != name:
                return False
            anchored = True
        if passage and pattern.search(passage):
            if product != name:
                return False
            named_passage = True
        if pattern.search(source.excerpt):
            body_products.add(product)

    # A sibling-only body can contradict even a matching page heading. On
    # mixed pages, an unnamed card must not inherit another product's heading.
    if body_products - {name} and (name not in body_products or (passage is not None and not named_passage)):
        return False
    if passage is None:
        return anchored or name in body_products
    return anchored or named_passage
