"""Attribution rules for product families on shared vendor websites."""

import re
from functools import lru_cache
from urllib.parse import unquote, urlsplit

from .models import Candidate, Source

# The short slugs are URLs, not product aliases in prose (e.g. "teams").
# Explicit sibling evidence always overrides a generic vendor match.
_FAMILIES: dict[str, dict[str, tuple[str, str]]] = {
    "microsoft.com": {
        "microsoft project": (r"(?:microsoft|ms) project", r"(?:microsoft-)?project"),
        "microsoft teams": (r"(?:microsoft|ms) teams", r"(?:microsoft-)?teams"),
        "microsoft excel": (r"(?:microsoft|ms) excel", r"(?:microsoft-)?excel"),
        "microsoft planner": (r"microsoft planner", r"(?:microsoft-)?planner"),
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

ALIAS_TARGETS = frozenset(_ALIASES.values())


def canonical_product(name: str) -> str:
    return _ALIASES.get(_key(name), name)


@lru_cache(maxsize=256)
def product_pattern(name: str) -> re.Pattern[str]:
    rules = _BY_PRODUCT.get(_key(canonical_product(name)))
    alias = rules[1][rules[0]][0] if rules else re.escape(name)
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
