"""Select Context.dev pages from screened evidence at deterministic graph boundaries."""

from datetime import date

from .analysis import eligible, extract
from .entities import issuer_aliases
from .identity import company_identities, overview_domain, overview_offerings
from .models import Candidate, ResearchRequest, Source
from .pricing import official
from .search import ContextResearch, _comparisons, _rank, domain_for, keep_discovery


def enrich_discovery(
    provider: ContextResearch,
    req: ResearchRequest,
    rivals: list[Candidate],
    pages: list[Source],
    *,
    reserve: int = 4,
) -> tuple[list[Candidate], list[Source]]:
    """Leave one product request for each subject still awaiting its first lookup."""
    name = req.company
    hint = domain_for(name)
    allowed = [s for s in pages if provider.can_read(s, reserve=reserve)]
    overviews = [s for s in allowed if overview_domain(name, hint, s)]
    comparisons = _comparisons(req, allowed)
    unknown = not hint and not company_identities(name, pages)
    # A profile helps disambiguate an unknown firm. Otherwise seek named comparisons.
    options = (overviews if unknown or not req.industry else []) or (comparisons if len(rivals) < 3 else [])
    if not options:
        return rivals, pages
    page = options[0]
    richer = provider.read_page(page, subject=req.company)
    if not richer:
        return rivals, pages
    by_id = {s.id: s for s in pages}
    if page in overviews:
        domain = overview_domain(name, hint, page)
        if not overview_domain(name, hint, richer) or not overview_offerings(name, domain, richer):
            return rivals, pages
        by_id[page.id] = richer
    else:
        keep_discovery(by_id, richer, req)
    updated = list(by_id.values())
    if by_id[page.id] is page:
        return rivals, pages
    # Replacing a snippet must not erase a verified identity or expose an issuer as its own rival.
    if not issuer_aliases(name, pages).keys() <= issuer_aliases(name, updated).keys():
        return rivals, pages
    if not {i.domain for i in company_identities(name, pages)} <= {
        i.domain for i in company_identities(name, updated)
    }:
        return rivals, pages
    ranked = _rank(req, updated)
    if not {c.name for c in rivals} <= {c.name for c in ranked}:
        return rivals, pages
    return ranked, updated


def enrich_product(
    provider: ContextResearch, req: ResearchRequest, candidate: Candidate, sources: list[Source], today: date
) -> list[Source]:
    """Use a spare request only for a missing field on an eligible vendor page."""
    if not candidate.domain or not provider.can_read():
        return sources

    def fields(pages: list[Source]) -> set[str]:
        profile = extract(candidate, pages, req, today)
        return {key for key in ("features", "pricing", "positioning") if getattr(profile, key)}

    before = fields(sources)
    missing = []
    if "features" not in before or "positioning" not in before:
        missing.append("features")
    if "pricing" not in before:
        missing.append("pricing")
    for kind in missing:
        for page in sources:
            if (
                page.kind != kind
                or not provider.can_read(page)
                or not official(candidate, page)
                or not eligible(kind, page, candidate, req, today)
            ):
                continue
            richer = provider.read_page(page, subject=candidate.name)
            if richer:
                updated = [richer if s.id == page.id else s for s in sources]
                if (
                    not issuer_aliases(req.company, sources).keys()
                    <= issuer_aliases(req.company, updated).keys()
                ):
                    return sources
                if fields(updated) > before:
                    return updated
            return sources
    return sources
