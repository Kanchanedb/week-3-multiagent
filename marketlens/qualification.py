"""Explain the boundary between discovery, product evidence and a buying decision."""

import re

from .capabilities import assertions
from .comparison import product_claims, refs, requirement_refs
from .identity import possible_offering
from .models import Candidate, Claim, Profile, ResearchRequest, Source
from .peers import seller_task
from .pricing import official
from .products import brand_name, product_pattern
from .target import profile_topics
from .vocabulary import offering_options, usable_topic


def qualify_relationships(
    description: str, rivals: list[Candidate], pages: list[Source], *, retried: bool
) -> list[Candidate]:
    """Treat single-source matches conservatively when discovery or the seller role is uncertain."""
    indexed = {p.id: p for p in pages}
    result = []
    for candidate in rivals:
        reason = ""
        if candidate.relationship == "direct" and len(candidate.source_ids) == 1:
            page = indexed[candidate.source_ids[0]]
            if re.search(r"\binstalls?\b", description, re.I) and not re.search(
                rf"{re.escape(candidate.name)}\s+(?:installs?\b|(?:offers?|provides?) [^.]*\binstallation\b)",
                page.excerpt,
                re.I,
            ):
                reason = "Supplying materials alone does not establish installation services. Verify who installs them."
            elif retried:
                reason = (
                    "Only one comparison surfaced on retry. Verify buyer and product overlap independently."
                )
        result.append(
            candidate.model_copy(update={"relationship": "potential", "relationship_reason": reason})
            if reason
            else candidate
        )
    return result


def _scope(req: ResearchRequest, base: Profile, sources: dict[str, Source]) -> list[Claim]:
    """Label inferences separately and keep the submitted scope intact."""
    notes = []
    target = base.candidate
    for ref in target.domain_source_ids:
        page = sources[ref]
        if not official(target, page) or not req.industry:
            continue
        for sentence in re.split(r"(?<=[.!?])\s+|\n", page.excerpt):
            if not (
                product_pattern(brand_name(target.name)).match(sentence)
                and possible_offering(sentence)
                and req.industry.casefold() in sentence.casefold()
            ):
                continue
            if (
                not req.audience
                and seller_task(
                    req.industry, product_pattern(brand_name(target.name)).sub("", sentence, count=1).strip()
                )
                and (
                    buyer := re.search(
                        rf"\b{re.escape(req.industry)} for ((?:[\w-]+ ){{0,3}}(?:teams|businesses|enterprises|"
                        r"employers|factories|manufacturers|restaurants|hotels|retailers|studios|supermarkets|"
                        r"hospitals|schools|students|developers|customers|organizations))\.$",
                        sentence,
                        re.I,
                    )
                )
            ):
                notes.append(
                    Claim(
                        text=f"Inferred audience — {buyer[1]}. Confirm this buyer group before comparing suppliers.",
                        source_ids=[ref],
                    )
                )
            options = offering_options(target.name, sentence, title=False)
            if len(options) > 1 and req.industry.casefold() in {x.casefold() for x in options}:
                other = [
                    x
                    for x in options
                    if x.casefold() != req.industry.casefold() and usable_topic(x, allow_single=True)
                ]
                if other:
                    notes.append(
                        Claim(
                            text=f"Discovery focused on {req.industry}. Research {other[0].removesuffix(' on a single platform')} separately.",
                            source_ids=[ref],
                        )
                    )
            tag = re.fullmatch(
                rf"{re.escape(brand_name(target.name))}\s*[|–—]\s*([\w-]+(?: [\w-]+){{1,8}})",
                page.title,
                re.I,
            )
            if (
                tag
                and possible_offering(tag[1])
                and re.search(
                    r"\b(?:powered|native|intelligent|leading|next-generation|orchestration|innovative)\b",
                    tag[1],
                    re.I,
                )
                and tag[1].casefold() != req.industry.casefold()
            ):
                notes.append(
                    Claim(
                        text=f"Vendor positioning — “{tag[1]}”. The product description guided discovery.",
                        source_ids=[ref],
                    )
                )
            if notes:
                return notes
    # A named profile may list several distinct lines. Flag related areas for
    # further work without using them as evidence for the selected rivals.
    for ref in target.source_ids:
        topics = profile_topics(target.name, sources[ref])
        task = req.industry.casefold()
        if not task or task not in {topic.casefold() for topic in topics}:
            continue
        related = next(
            (
                topic
                for topic in topics
                if topic.casefold() != task and topic.casefold().split()[-1] == task.split()[-1]
            ),
            "",
        )
        if related:
            notes.append(
                Claim(
                    text=f"Discovery focused on {req.industry}. The profile also lists {related}. Research it separately.",
                    source_ids=[ref],
                )
            )
            break
    return notes


def _capability(req: ResearchRequest, profiles: list[Profile], sources: dict[str, Source]) -> list[Claim]:
    if not req.capability:
        return []
    notes = []
    qualified = [p for p in profiles[1:] if p.requirement and p.requirement.status == "supported"]
    if qualified and req.capability.casefold() != "gantt charts":
        names = ", ".join(p.candidate.name for p in qualified)
        notes.append(
            Claim(
                text=f"Qualified alternatives for {req.capability} — {names}. Confirm plan eligibility before buying.",
                source_ids=[ref for p in qualified for ref in requirement_refs(p)],
            )
        )
    for p in profiles:
        name = p.candidate.name
        if not p.requirement:
            continue
        if req.capability.casefold() == "gantt charts" and p.requirement.status == "supported":
            notes.append(
                Claim(
                    text=f"{name} supports Gantt charts. Check plan eligibility and feature restrictions.",
                    source_ids=requirement_refs(p),
                )
            )
        if p.requirement.status == "conflicting":
            next_step = (
                "Turn on “Search once more for gaps” to seek another source."
                if not req.follow_up
                else "Check the current product documentation before relying on it."
            )
            notes.append(
                Claim(
                    text=f"{name} has conflicting evidence for {req.capability}. {next_step}",
                    source_ids=requirement_refs(p),
                )
            )
        # A general feature name in a published plan is weaker than direct
        # evidence for a specified chart type. Never promote the plan verdict.
        if (
            req.capability.casefold() != "gantt charts"
            or p.requirement.status != "unverified"
            or not p.pricing
        ):
            continue
        for ref in p.pricing.source_ids:
            page = sources[ref]
            if page.kind != "pricing" or not official(p.candidate, page):
                continue
            statements = [
                (polarity, clause)
                for line in re.split(r"(?<=[.!?])\s+|\n", page.excerpt)
                for polarity, clause in assertions(line.rstrip("."), "Gantt", product=name)
            ]
            if (
                statements
                and all(v == "supported" for v, _ in statements)
                and any(
                    re.match(
                        r"^(?:It|The plan|This plan|The subscription) (?:includes|offers|supports|provides) ",
                        text,
                        re.I,
                    )
                    and re.search(r"\bGantt(?: planning| views?)?(?:$|,| and )", text, re.I)
                    and not re.search(
                        r"\b(?:plugins?|integrations?|guides?|external|add-ons?|third-party|competitors?|alternatives?|tutorials?)\b",
                        re.split(r"\bgantt\b", text, flags=re.I)[0],
                        re.I,
                    )
                    for _, text in statements
                )
            ):
                notes.append(
                    Claim(
                        text=f"{name} lists general Gantt support. Confirm chart availability and plan eligibility.",
                        source_ids=[ref],
                    )
                )
                break
    return notes


# These are diligence questions, never assertions that a provider lacks a service.
_CHECKS = (
    (
        r"\b(?:freight|shipping|transport|logistics|trucking)\b",
        "geographic coverage, transport routes and service capabilities",
    ),
    (
        r"\b(?:restoration|renovation|repair|refurbishment|installation)\b",
        "geographic coverage, project capacity and commercial specialization",
    ),
    (
        r"\b(?:trainings?|courses?|workshops?|education)\b",
        "training specialization, delivery model and geographic coverage",
    ),
    (
        r"\b(?:flowers?|produce|food|fruits?|vegetables?|dairy|seafood|poultry|beverages?)\b",
        "geographic overlap and distribution coverage",
    ),
)
_CODING = re.compile(r"\b(?:sdlc|software development|coding|code generation|code completion)\b", re.I)


def _coding(rivals: list[Profile], sources: dict[str, Source]) -> list[Claim]:
    result = []
    for profile in rivals:
        candidate = profile.candidate
        for ref in candidate.source_ids:
            statement = re.search(
                rf"(?:^|(?<=[.!?])\s+)({re.escape(candidate.name)} "
                r"(?:is an? (?:[\w-]+ ){0,3}(?:coding (?:assistant|agent)|software engineer)|"
                r"supports (?:code (?:generation|completion|review)|the software development lifecycle))\.)",
                sources[ref].excerpt,
                re.I,
            )
            if statement and possible_offering(statement[1]):
                result.append(Claim(text=f"Comparison source — {statement[1]}", source_ids=[ref]))
                break
    if result:
        result.append(
            Claim(
                text="Enterprise suitability and end-to-end SDLC coverage remain unverified. Test each tool on the same development task.",
                source_ids=refs(*result),
            )
        )
    return result


def comparison_notes(
    req: ResearchRequest, base: Profile, rivals: list[Profile], sources: dict[str, Source]
) -> list[Claim]:
    """Synthesize decision guidance from cited evidence, without changing product verdicts."""
    profiles = [base, *rivals]
    notes = _scope(req, base, sources) + _capability(req, profiles, sources)
    if not rivals:
        return notes
    thin = [p for p in rivals if p.candidate.confidence == "weak" and p.candidate.source_ids]
    for pattern, checks in _CHECKS:
        if thin and re.search(pattern, req.industry, re.I):
            names = ", ".join(p.candidate.name for p in thin)
            notes.append(
                Claim(
                    text=f"For {names}, {checks} remain unverified.",
                    source_ids=[ref for p in thin for ref in p.candidate.source_ids],
                )
            )
            break
    if re.search(r"\benterprises?\b", f"{req.industry} {req.audience}", re.I):
        entry = [
            p.pricing
            for p in profiles
            if p.pricing and re.search(r"\b(?:starter|basic|entry|standard)\b.*\bmonth", p.pricing.text, re.I)
        ]
        if entry:
            notes.append(
                Claim(
                    text="Entry-level prices leave enterprise capabilities unverified. Include implementation and operating expenses alongside the advertised subscription when estimating total cost of ownership.",
                    source_ids=refs(*entry),
                )
            )
    features = [product_claims(p) for p in profiles]
    warehouse = [
        next((c for c in group if re.search(r"\bdata warehous(?:es?|ing)\b", c.text, re.I)), None)
        for group in features
    ]
    if all(warehouse):
        notes.append(
            Claim(
                text="Data warehousing is the verified overlap. Verify other platform capabilities individually.",
                source_ids=refs(*warehouse),
            )
        )
    intelligence = [c for c in features[0] if re.search(r"\bprocess intelligence\b", c.text, re.I)]
    mining = [c for group in features[1:] for c in group if re.search(r"\bprocess mining\b", c.text, re.I)]
    if intelligence and mining:
        notes.append(
            Claim(
                text="The target describes process intelligence. Rival evidence covers process mining, a narrower activity. Functional overlap remains unverified. Test the same workflow in both products.",
                source_ids=refs(*intelligence, *mining),
            )
        )
    if _CODING.search(req.industry):
        notes.extend(_coding(rivals, sources))
    return notes
