"""Pre-dispatch market research. Only source-backed products enter the shortlist."""

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial

from .context_pages import enrich_discovery
from .discovery import DiscoveryPlan, validate_plan
from .entities import entity_key, issuer_aliases, possible_symbol, target_keys
from .models import Candidate, Claim, Depth, ResearchRequest, Source
from .peers import market_peers
from .products import brand_name, product_pattern
from .qualification import qualify_relationships
from .search import (
    ContextResearch,
    WebResearch,
    _comparisons,
    _rank,
    _sector,
    comparison_lead,
    discovery_view,
    keep_discovery,
)
from .semantic import ReviewRequest, ReviewScreen, SemanticReview, accepted_matches, prepare_review
from .target import offering_hint, profile_topics, resolve_target
from .trajectory import active_details
from .vocabulary import literal_topic, task_phrase, usable_topic

Planner = Callable[[ResearchRequest, list[Source]], DiscoveryPlan | None]
Verifier = Callable[[ReviewRequest], SemanticReview | None]


def _market_hints(plan: DiscoveryPlan, req: ResearchRequest, pages: list[Source]) -> tuple[str, ...]:
    """Try a grounded task from each proposal even when the model omitted topics."""
    if req.industry:
        return tuple(plan.topics)
    names = [brand_name(req.company), *issuer_aliases(req.company, pages), *(p.name for p in plan.proposals)]
    terms = (p.task_terms[i] for i in range(3) for p in plan.proposals if i < len(p.task_terms))
    hints: dict[str, str] = {}
    for term in (*plan.topics, *terms):
        if usable_topic(term, allow_single=True) and not any(product_pattern(n).search(term) for n in names):
            hints.setdefault(term.casefold(), term)
        if len(hints) == 8:
            break
    return tuple(hints.values())


@dataclass
class DiscoveryResult:
    target: Candidate
    rivals: list[Candidate]
    pages: list[Source]
    notes: list[str]
    planner_failed: bool
    scope: ResearchRequest
    planner_note: str
    # None means that the target's product lookup is still to be assigned.
    target_features: list[Source] | None = None
    leads: list[Claim] = field(default_factory=list)


def _needs_help(rivals: list[Candidate]) -> bool:
    matches = [c for c in rivals if c.confidence in ("moderate", "strong") and c.relationship == "direct"]
    # One regional mention can earn moderate confidence while the buyer or
    # required feature is still missing. Give that market another pass.
    return not matches or (len(matches) == 1 and bool(matches[0].unconfirmed_scope))


def _comparison_hint(offers: tuple[str, ...], independent: list[Source], *, tied: bool) -> str:
    """Use publisher coverage only to choose a query. Ranking still requires new evidence."""
    counts = {
        topic: sum(bool(literal_topic(topic, page.excerpt)) for page in independent) for topic in offers
    }
    if tied:
        active_details()["comparison_topic_counts"] = counts
    ranked = sorted((topic for topic in counts if counts[topic]), key=counts.__getitem__, reverse=True)
    if not ranked or (tied and len(ranked) > 1 and counts[ranked[0]] == counts[ranked[1]]):
        return ""
    return " ".join(ranked[0].replace("&", " and ").split())


def improve_discovery(
    provider: WebResearch,
    req: ResearchRequest,
    target: Candidate,
    rivals: list[Candidate],
    evidence: list[Source],
    ceiling: Depth,
    planner: Planner | None,
    halted: Callable[[], bool] = lambda: False,
    *,
    verifier: Verifier | None = None,
    retry_discovery: Callable[[ResearchRequest, int, bool], list[Source]] | None = None,
) -> DiscoveryResult:
    """Bound the exploration pass and keep one product search for each possible subject."""
    pages = {s.id: s for s in evidence}
    notes: list[str] = []
    # A higher ceiling permits more exploration; it never requires spending the allowance.
    submitted = req
    original = target
    # A name-only run uses one of its initial slots for identity. Allow
    # another comparison angle without reducing the four product slots.
    quick_limit = 1 if req.industry and target.domain else 2
    limit = min(
        {"tavily": quick_limit, "openai": 3, "deepagents": 6}[ceiling], provider.limit - provider.attempts - 4
    )
    explored = 0
    planner_failed = False
    planner_note = ""
    target_features = None

    def collect(search: Callable[[], list[Source]]) -> None:
        nonlocal explored
        explored += 1
        try:
            for source in search():
                if source.kind == "discovery":
                    keep_discovery(pages, source, req)
        except (RuntimeError, ValueError):
            notes.append("A discovery search was unavailable. Earlier comparisons were retained.")

    def available() -> bool:
        return explored < limit and not provider.blocked and not halted()

    plan: DiscoveryPlan | None = None

    def current_plan() -> tuple[DiscoveryPlan | None, tuple[str, ...]]:
        if not plan:
            return None, ()
        sources = list(pages.values())
        current = validate_plan(plan, submitted, sources)
        return current, _market_hints(current, submitted, sources)

    def resolve():
        current, hints = current_plan()
        return resolve_target(
            provider, submitted, original, list(pages.values()), () if submitted.industry else hints, current
        )

    def scoped(category: str) -> ResearchRequest:
        if submitted.industry or not category:
            return submitted
        return submitted.model_copy(update={"industry": category})

    unknown = not target.domain
    profile = resolve()
    # Two independent descriptions can establish a market, but neither
    # verifies the company's site. With a planner, reserve one further
    # lookup for a targeted comparison. Without one, preserve room for
    # both the general comparison and the supplier search.
    outside_support = len(profile.company.source_ids) >= 2 and bool(profile.category)
    if (
        available()
        and (not outside_support or limit - explored >= (2 if planner else 3))
        and (not profile.company.domain or (not submitted.industry and not profile.category))
    ):
        collect(lambda: provider.investigate_company(req, target.name))
        profile = resolve()

    # An initial search by name often returns directories or investor pages.
    # Use the target's reserved product query now, while the planner and
    # verifier can still act on it. A news refresh keeps its original priority.
    needs_offering = not profile.category and not (req.industry and profile.description)
    # A single overview can point to a broad market that none of the
    # comparisons cover. Check for a more specific offer before committing.
    if not submitted.industry and profile.category and profile.description:
        needs_offering = not _rank(scoped(profile.category), list(pages.values()))
    if (
        needs_offering
        and (not submitted.industry or not original.domain)
        and not provider.blocked
        and not halted()
        and provider.attempts < provider.limit
        and not (provider.control and provider.control.refresh == "news")
    ):
        target_features = []
        try:
            target_features = provider.preview_offering(scoped(profile.category), profile.company)
        except (RuntimeError, ValueError):
            notes.append("The early product search was unavailable. Other discovery checks continued.")
        for page in target_features:
            keep_discovery(pages, discovery_view(page), submitted)
        if target_features:
            notes.append("Checked the company's product evidence before selecting competitors.")
            profile = resolve()

    # A single independent profile can inform the next query. It cannot
    # establish the market or grant pricing authority by itself.
    if available() and not profile.category and not profile.description and not profile.unresolved_offerings:
        hint = offering_hint(submitted.company, list(pages.values()))
        if hint:
            hint = " ".join(hint.replace("&", " and ").split())
            if _comparisons(submitted, list(pages.values())):
                collect(partial(provider.check_offering, submitted, hint))
            elif (
                not profile.company.domain
                and limit - explored >= 2
                and (scope_hint := literal_topic(submitted.industry, hint))
            ):
                # Check the seller's offering before spending two slots on similar
                # comparisons. Leave room for the normal competitor search below.
                collect(partial(provider.check_offering, submitted, scope_hint))
            else:
                collect(partial(provider.corroborate, submitted, hint))
            profile = resolve()

    reserved = 3 if target_features is not None else 4
    if isinstance(provider, ContextResearch) and not halted() and provider.can_read(reserve=reserved):
        previous = pages
        ranked, enriched = enrich_discovery(provider, req, rivals, list(pages.values()), reserve=reserved)
        limit = min(limit, explored + provider.limit - provider.attempts - reserved)
        pages = {s.id: s for s in enriched}
        if pages != previous:
            updated = resolve()
            # A different passage can describe another line of business.
            if (
                (profile.category and profile.category.casefold() != updated.category.casefold())
                or (profile.description and not updated.description)
                or (
                    profile.company.source_ids
                    and not updated.company.source_ids
                    and not updated.company.domain
                )
            ):
                pages = previous
                profile = resolve()
            else:
                rivals, profile = ranked, updated
    target = profile.company
    req = scoped(profile.category)
    rivals = _rank(req, list(pages.values()), vendor_domains=(target.domain,) if target.domain else ())

    def can_search_market() -> bool:
        if not req.industry:
            return False
        if profile.description:
            return bool(
                (target.domain or profile.category) and task_phrase(req.industry, profile.description)
            )
        return len(target.source_ids) >= 2 and req.industry == profile.category

    # In name-only Quick Scans a broad list often mentions the same peer
    # without explaining the shared task. Use an existing discovery slot to
    # look up the pair. Never rank from frequency or a search hint alone.
    if (
        ceiling == "tavily"
        and available()
        and not submitted.industry
        and not rivals
        and (lead := comparison_lead(req, list(pages.values())))
    ):
        peer, links = lead
        hint = ""
        tied = profile.unresolved_offerings
        if not req.industry:
            offers = tied or tuple(topic for p in pages.values() for topic in profile_topics(req.company, p))
            if tied:
                active_details()["competing_categories"] = list(tied)
            # comparison_lead already grouped copied pages and related publishers.
            hint = _comparison_hint(offers, [pages[i] for i in links], tied=bool(tied))
        if hint or not tied:
            active_details()["pair_check"] = {
                "name": peer,
                "source_ids": links,
                "topic": req.industry or hint,
            }
            collect(partial(provider.corroborate, req, hint, peer))
            profile = resolve()
            target = profile.company
            req = scoped(profile.category)
            rivals = _rank(
                req, list(pages.values()), vendor_domains=(target.domain,) if target.domain else ()
            )

    # Give the planner a chance to read comparisons for a newly established
    # offering, even when the original name search returned none.
    early_comparison = False
    if (
        available()
        and not submitted.industry
        and can_search_market()
        and not _comparisons(req, list(pages.values()))
        and (explored + 1 < limit or (planner and target.domain))
    ):
        collect(partial(provider.corroborate, req))
        early_comparison = True
        profile = resolve()
        target = profile.company
        req = scoped(profile.category)
        rivals = _rank(req, list(pages.values()), vendor_domains=(target.domain,) if target.domain else ())
    # Lead with the target's own description when available. This is context,
    # never an independent comparison vote or permission to follow a link.
    context_ids = set(target.domain_source_ids + target.source_ids)
    comparisons = {p.id for p in _comparisons(req, list(pages.values()))}
    brand = product_pattern(brand_name(req.company))
    ordered = sorted(
        pages.values(),
        key=lambda p: (
            p.id not in context_ids,
            p.id not in comparisons,
            not brand.search(p.title + " " + p.excerpt),
        ),
    )
    # Ranking validates proposals against the same first 20 pages as the planner.
    pages = {p.id: p for p in ordered}

    named = [p for p in ordered if brand.search(p.title + " " + p.excerpt)]
    if (
        planner
        and (req.industry or profile.description or named)
        and (ordered or (available() and not provider.had_failure))
        and not provider.blocked
        and (_needs_help(rivals) or unknown or (_sector(req) == "other" and len(rivals) < 3))
    ):
        try:
            # Keep a name-only request blank for the planner. An inferred
            # marketing headline must not be treated as the buyer's scope.
            proposed = planner(submitted, ordered)
            if proposed is not None:
                plan = validate_plan(proposed, submitted, ordered)
                count = len(plan.proposals)
                if count:
                    noun = "name" if count == 1 else "names"
                    planner_note = (
                        f"Model-assisted discovery grounded {count} proposed {noun} in source excerpts. "
                        "Each still had to pass the comparison checks."
                    )
                else:
                    planner_note = (
                        "The discovery model found no additional names supported by the initial excerpts."
                    )
        except Exception:
            planner_failed = True
            planner_note = "The discovery model was unavailable. Local evidence checks continued."
        if plan and not submitted.industry:
            profile = resolve()
            target = profile.company
            req = scoped(profile.category)
    elif not planner:
        planner_note = "Quick Scan used search results and local checks without a discovery model."
    elif not named and not req.industry:
        planner_note = "Discovery skipped the model because no result identified the requested company."
    if planner_note:
        notes.append(planner_note)

    def rank() -> list[Candidate]:
        return _rank(req, list(pages.values()), plan, (target.domain,) if target.domain else ())

    rivals = rank()
    # For an unknown market a phrase in a named excerpt may guide another
    # search. It still cannot become a category without target attribution.
    current, hints = current_plan()
    topics = [
        t
        for t in hints
        if t.casefold() != req.industry.casefold()
        and (
            submitted.industry or any(literal_topic(t, p.title) or literal_topic(t, p.excerpt) for p in named)
        )
    ]
    if profile.unresolved_offerings and current:
        # A shared term can prioritize a lookup, never settle a tie by itself.
        paired = {
            term.casefold()
            for p in current.proposals
            for term in p.task_terms
            if any(task_phrase(term, offering) for offering in profile.unresolved_offerings)
        }
        topics.sort(key=lambda t: t.casefold() not in paired)
    # A general buyer query and then targeted corroboration serve different
    # purposes. Stop once comparisons cover the scope or give several credible options.
    angles = list(topics) or ([] if early_comparison else [""])
    has_focus = bool(rivals or (plan and plan.proposals))
    if len(angles) == 1 and (ceiling == "deepagents" or (ceiling == "openai" and has_focus)):
        angles.append("buyer migration alternatives")

    # A category search can uncover suppliers that do not appear on pages
    # comparing the target by name. Reserve room for it in sparse markets.
    allow_market = can_search_market()
    checked_pairs: set[str] = set()
    for index, topic in enumerate(angles):
        if not available() or not _needs_help(rivals):
            break
        if not req.industry and topic not in topics:
            break
        focus = ""
        # New evidence may invalidate a proposed company or search phrase.
        current, valid_hints = current_plan()
        if topic in hints and topic not in valid_hints:
            continue
        if not submitted.industry and not rivals and current:
            # Ask for a comparison of the observed pair. A rival's task alone
            # never establishes what the requested company actually sells.
            focus = next(
                (
                    p.name
                    for p in current.proposals
                    if p.name not in checked_pairs
                    and any(task_phrase(req.industry or topic, t) for t in p.task_terms)
                ),
                "",
            )
            if focus and req.industry:
                # An unrelated second business line can obscure an exact
                # buyer-task match. Search the identified pair on its own.
                topic = ""
                checked_pairs.add(focus)
        elif index:
            if rivals:
                focus = rivals[0].name
            elif current and current.proposals:
                focus = current.proposals[0].name
        if (
            allow_market
            and explored + 1 == limit
            and not rivals
            and (index or (not submitted.industry and not focus))
        ):
            break
        collect(partial(provider.corroborate, req, topic, focus))
        if not submitted.industry:
            profile = resolve()
            target = profile.company
            req = scoped(profile.category)
            allow_market = can_search_market()
        rivals = rank()
    # Before broadening the search to category peers, use an existing
    # exploration slot to check an unexplained short name on the shortlist.
    checked: set[str] = set()

    def investigate(rival: Candidate) -> None:
        if not available() or rival.name in checked:
            return
        if entity_key(rival.name) in target_keys(req.company, pages.values()):
            return
        if not provider.confirm_company(rival, list(pages.values())).domain:
            checked.add(rival.name)
            collect(partial(provider.investigate_company, req, rival.name))

    for rival in rivals:
        if possible_symbol(rival.name):
            investigate(rival)
            if checked:
                rivals = rank()
                break
    explored_market = False
    if allow_market and available() and _needs_help(rivals):
        collect(partial(provider.explore_market, req))
        explored_market = True
        rivals = rank()

    for rival in rivals:
        investigate(rival)

    def finalize_ranking(shortlist: list[Candidate] | None):
        nonlocal profile, target, req
        final = list(pages.values())
        profile = resolve()
        target = profile.company
        req = scoped(profile.category)
        proposed = rank() if shortlist is None else shortlist
        looked_up = [provider.confirm_company(c, final) for c in proposed]
        domains = tuple(c.domain for c in [target, *looked_up] if c.domain)
        rejected: list[dict] = []
        result = _rank(req, final, plan, domains, decisions=rejected)
        active_details().update(
            category=req.industry,
            category_source_ids=target.source_ids or target.domain_source_ids,
            comparison_rejections=rejected,
        )
        return final, domains, result

    final_pages, sites, rivals = finalize_ranking(rivals)
    reviewed: tuple[str, ...] = ()
    screen = ReviewScreen()
    if (
        ceiling != "tavily"
        and verifier
        and plan
        and plan.proposals
        and len(rivals) < 3
        and not provider.blocked
        and not halted()
        and (review := prepare_review(req, profile, rivals, final_pages, plan, sites, screen=screen))
    ):
        review_note = ""
        try:
            answer = verifier(review)
            if answer is not None:
                additions, anchor = accepted_matches(review, answer)
                reviewed = tuple(dict.fromkeys(option.name for option in review.options))
                if anchor and not req.industry:
                    req = scoped(anchor.task)
                    target = target.model_copy(update={"source_ids": list(anchor.corroboration)})
                    profile.description = ""
                elif anchor and submitted.industry:
                    refs = list(dict.fromkeys([*target.source_ids, *anchor.corroboration]))
                    target = target.model_copy(update={"source_ids": refs})
                added = additions[: 3 - len(rivals)]
                rivals.extend(added)
                count = len(reviewed)
                review_note = (
                    f"Semantic verification checked {count} proposed {'rival' if count == 1 else 'rivals'} "
                    f"for a shared buyer need. Added {len(added)} to the shortlist."
                )
                if not added:
                    review_note += " No proposed substitute passed both the buyer fit and citation checks."
        except Exception:
            planner_failed = True
            review_note = "Semantic verification was unavailable. Local evidence checks continued."
        if review_note:
            notes.append(review_note)
            planner_note = f"{planner_note} {review_note}".strip()
    elif verifier and plan and plan.proposals and not rivals and not provider.blocked and not halted():
        note = "Semantic verification skipped. " + screen.explanation()
        notes.append(note)
        planner_note = f"{planner_note} {note}".strip()

    leads: list[Claim] = []

    def add_suppliers() -> None:
        leads.clear()
        # Try existing evidence before authorizing another paid discovery search.
        if (explored_market or not rivals) and len(rivals) < 3 and can_search_market():
            options = market_peers(
                req,
                target,
                final_pages,
                rivals,
                reviewed=reviewed,
                leads=leads,
                rejections=active_details().get("comparison_rejections"),
            )
            if options:
                rivals.extend(options)
                notes.append(
                    "Independent sources identified other suppliers. Check whether they compete for the same buyers."
                )

    add_suppliers()
    retried = False
    if not rivals and retry_discovery:
        extra = retry_discovery(req, reserved, planner_failed)
        if extra:
            retried = True
            for source in extra:
                if source.kind == "discovery":
                    keep_discovery(pages, source, req)
            # Recheck identity, offer, publisher independence and comparison citations
            # together. Never turn an agent's proposed name directly into a candidate.
            final_pages, sites, rivals = finalize_ranking(None)
            add_suppliers()

    if not target.domain:
        notes.append("The target website could not be corroborated. Pricing remains unverified.")
    if profile.description:
        attribution = f"From {target.domain}" if target.domain else "Unconfirmed company overview"
        notes.append(f"{attribution} — {profile.description}")
    elif submitted.industry and profile.category and len(profile.company.source_ids) >= 2:
        notes.append(f"Two independent publishers describe the target offering “{profile.category}”.")
    if not submitted.industry:
        if req.industry:
            basis = "a company overview" if profile.description else "two independent sources"
            notes.append(f"Search category inferred from {basis} — {req.industry}.")
        else:
            if plan and plan.proposals:
                notes.append(
                    "The proposed names could not be ranked because the sources did not establish "
                    "a shared product or service for the requested company."
                )
            notes.append("The business category is unclear. Add a product or service in New research.")
    rivals = qualify_relationships(profile.description, rivals, final_pages, retried=retried)
    rivals = [provider.confirm_company(c, final_pages) for c in rivals]
    if explored:
        noun = "search" if explored == 1 else "searches"
        notes.append(f"Used {explored} additional discovery {noun} within the selected cap.")
    if rivals and _needs_help(rivals):
        notes.append("Direct competition remains uncertain. Confirm buyer fit before pursuing a switch.")
    return DiscoveryResult(
        target, rivals, final_pages, notes, planner_failed, req, planner_note, target_features, leads
    )
