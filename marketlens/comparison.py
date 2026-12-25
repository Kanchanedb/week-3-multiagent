"""Derive decisions from checked passages. A model may choose evidence, never supply new facts."""

import re

from pydantic import BaseModel, ConfigDict

from .models import Claim, Profile, ResearchRequest
from .pricing import comparison_status


class Decision(BaseModel):
    """Constrain the optional model's synthesis to a verifiable decision and evidence pointers."""

    model_config = ConfigDict(extra="forbid")
    lead: str
    rival_feature_id: str
    baseline_feature_id: str
    news_id: str | None


def refs(*claims: Claim | None) -> list[str]:
    return list(dict.fromkeys(i for c in claims if c for i in c.source_ids))


# Retain negative and audience statements in the report, but never present
# them as affirmative evidence of a switching advantage.
LIMITATION = re.compile(
    r"\b(?:no(?![- ]code\b)|not|never|cannot|without(?! leaving\b)|lacks?|missing|excludes?|excluded|unsupported|unavailable|discontinued|removed|"
    r"(?:does|do|is|are|ca|wo)n['’]t)\b",
    re.I,
)


def product_claims(p: Profile) -> list[Claim]:
    return [c for c in p.features if not LIMITATION.search(c.text)]


def eligible_rival(p: Profile) -> bool:
    """A ranked competitor can remain in the research without qualifying as a replacement."""
    return (
        p.candidate.confidence != "weak"
        and bool(product_claims(p))
        and (p.requirement is None or p.requirement.status == "supported")
    )


def requirement_refs(p: Profile) -> list[str]:
    return refs(*p.requirement.evidence) if p.requirement else []


def all_claims(p: Profile) -> list[Claim]:
    required = p.requirement.evidence if p.requirement else []
    return [c for c in [*p.features, p.positioning, *p.news, p.pricing, *required] if c]


def validate_decision(decision: Decision, baseline: Profile, profiles: list[Profile]) -> Profile:
    lead = next((p for p in profiles if p.candidate.name == decision.lead), None)
    if (
        not lead
        or not eligible_rival(lead)
        or (baseline.requirement is not None and lead.requirement is None)
        or decision.rival_feature_id not in refs(*product_claims(lead))
        or decision.baseline_feature_id not in refs(*product_claims(baseline))
        or (decision.news_id is not None and decision.news_id not in refs(*baseline.news, *lead.news))
    ):
        raise ValueError("Unverified decision evidence")
    return lead


# A hypothesis pairs a cited capability with a buyer test. Absence from the
# other company's snippets does not establish that the capability is exclusive.
TESTS = [
    (r"chat|messages?|comments?", "turning a conversation into assigned work"),
    (r"gantt|dependencies|timeline", "rescheduling dependent work"),
    (r"assign new requests|routing requests", "routing requests to the right person"),
    (r"automations?|automate", "automating repetitive steps"),
    (r"kanban|boards?|cards?", "tracking work visually"),
    (r"dashboards?|reports?|analytics", "spotting delays in a shared report"),
    (r"integrations?|connect", "moving work between existing tools"),
    (r"inventory|stock", "keeping stock accurate across channels"),
    (r"checkout|payments?|cart", "completing a purchase with fewer steps"),
    (r"shipping|fulfillment", "fulfilling an order"),
    (r"storefront|catalog|online store", "publishing a product catalog"),
    (r"cancellation|refund", "changing a reservation"),
    (r"entire homes?|private homes?|vacation homes?", "finding an entire home"),
    (r"listings?|filters?|accommodation|stays?", "finding a suitable stay"),
    (r"reservations?|bookings?", "confirming a booking"),
    (r"workflows?", "coordinating a workflow"),
    (r"tasks?|subtasks?", "assigning and tracking tasks"),
]


def buyer_task(
    profile: Profile, preferred_id: str | None = None, avoid: str | None = None
) -> tuple[str, Claim | None]:
    """Select a proposed buyer task and a supporting affirmative feature, if available."""
    items = product_claims(profile)
    if preferred_id:
        items = [c for c in items if preferred_id in c.source_ids]
    options = [
        (label, c)
        for c in items
        for pattern, label in TESTS
        if re.search(r"\b(?:" + pattern + r")\b", c.text, re.I)
    ]
    if options:
        return next((x for x in options if x[0] != avoid), options[0])
    if items:
        return "the workflow described in the cited product evidence", items[0]
    return "", None


def comparisons(
    req: ResearchRequest, baseline: Profile, profiles: list[Profile], decision: Decision | None = None
):
    """Generate the case for and against, plus the three-question executive decision."""
    target = req.company
    usable = [p for p in profiles if eligible_rival(p) and (not req.capability or p.requirement)]
    lead = validate_decision(decision, baseline, usable) if decision else next(iter(usable), None)
    base_test, base_fact = buyer_task(baseline, decision.baseline_feature_id if decision else None)
    if not base_fact:
        lead = None
    for rival in profiles:
        rival.comparability = comparison_status(baseline, rival, req)
        name = rival.candidate.name
        preferred = decision.rival_feature_id if decision and rival is lead else None
        test, fact = buyer_task(rival, preferred, avoid=base_test)
        both = refs(fact, base_fact)
        if req.capability and (not rival.requirement or rival.requirement.status != "supported"):
            status = rival.requirement.status if rival.requirement else "unverified"
            evidence = requirement_refs(rival) or refs(fact) or rival.candidate.source_ids[:1]
            if evidence:
                guidance = {
                    "unsupported": "Exclude this option while the capability is mandatory.",
                    "conflicting": "Resolve the conflicting evidence before considering a switch.",
                    "unverified": f"Consider {name} only if the vendor confirms it on the intended plan.",
                }
                rival.advantage = Claim(
                    text=f"Support for {req.capability} is {status} for {name}. " + guidance[status],
                    source_ids=evidence,
                )
                rival.limitation = Claim(
                    text=f"Require direct confirmation of {req.capability} on the intended plan before comparing workflows with {target}.",
                    source_ids=evidence,
                )
            continue
        if rival.candidate.confidence == "weak" or not (fact and base_fact):
            evidence = list(dict.fromkeys(rival.candidate.source_ids[:1] + both))
            if not evidence:
                continue
            gap = (
                "Direct competition is weakly supported"
                if rival.candidate.confidence == "weak"
                else "Comparable product evidence is incomplete"
            )
            rival.advantage = Claim(
                text=f"{gap}. No verified advantage for {req.audience} over {target}.", source_ids=evidence
            )
            rival.limitation = Claim(
                text=f"Check the same buyer workflow in {name} and {target} before judging fit.",
                source_ids=evidence,
            )
            continue
        if test == base_test:
            upside = (
                f"Both address {test}. For {req.audience}, {name} would need to finish that task "
                f"with less effort than {target}."
            )
            downside = f"The evidence shows overlap. A switch from {target} needs a demonstrated improvement."
        else:
            upside = (
                f"For {req.audience} who prioritize {test}, trial {name} alongside {target}. "
                f"Check whether it saves a step."
            )
            risk = {
                "spotting delays in a shared report": "A dashboard can reveal a delay without fixing its cause",
                "rescheduling dependent work": "Rebuilding dependencies can take time when plans change",
                "automating repetitive steps": "Maintaining rules could offset the time saved on routine tasks",
                "completing a purchase with fewer steps": "A shorter checkout may still carry higher payment costs",
                "keeping stock accurate across channels": "Reconciling stock can add manual work during migration",
                "finding a suitable stay": "Search convenience may hide differences in the final booking terms",
                "changing a reservation": "Policies may depend on the individual listing",
            }.get(test, f"The benefit of {test} may not cover the cost of switching")
            downside = f"{risk}. Check whether {name} can match {target} on {base_test}."
        rival.advantage = Claim(text=upside, source_ids=both)
        rival.limitation = Claim(text=downside, source_ids=both)
    if not lead:
        evidence = list(
            dict.fromkeys(
                refs(*all_claims(baseline))[:1] + [i for p in profiles for i in p.candidate.source_ids[:1]]
            )
        )
        if req.capability:
            evidence = list(dict.fromkeys([i for p in profiles for i in requirement_refs(p)] + evidence))
            conditional = next(
                (
                    p
                    for p in profiles
                    if p.requirement
                    and p.requirement.status == "unverified"
                    and p.candidate.confidence != "weak"
                    and product_claims(p)
                    and base_fact
                ),
                None,
            )
            summary = f"No preferred alternative yet. A recommendation requires verified support for {req.capability} and comparable product evidence."
            if conditional:
                summary = (
                    f"Consider {conditional.candidate.name} only if current plan documentation "
                    f"confirms {req.capability}. Support remains unverified."
                )
                evidence = list(dict.fromkeys(evidence + refs(*product_claims(conditional))[:1]))
            excluded = [
                p.candidate.name for p in profiles if p.requirement and p.requirement.status == "unsupported"
            ]
            if excluded:
                summary += f" The requirement for {req.capability} rules out {', '.join(excluded)}."
            disputed = [
                p.candidate.name for p in profiles if p.requirement and p.requirement.status == "conflicting"
            ]
            action = f"Ask vendors for current plan documentation and a demonstration of {req.capability} for {req.audience}."
            if disputed:
                action = (
                    f"Resolve conflicting evidence for {', '.join(disputed)} before recommending a switch. "
                    + action
                )
            return {
                "summary": summary,
                "counterpoint": "Unverified support may reflect incomplete documentation. Conflicting statements may describe different plans.",
                "action": action,
                "change_trigger": f"Reconsider a rival once it demonstrates {req.capability} on an eligible plan and the same buyer can compare it with {target}.",
                "summary_ids": evidence,
                "action_ids": evidence,
                "counterpoint_ids": evidence,
                "change_ids": evidence,
            }
        return {
            "summary": "There is too little corroborated evidence on both sides to name a preferred alternative.",
            "counterpoint": "An incomplete product profile can hide a direct substitute. Missing evidence does not establish a feature gap.",
            "action": f"Ask {req.audience} to demonstrate the same task on {target} and the shortlisted products. Obtain the missing official terms.",
            "change_trigger": "Revisit the shortlist when comparable product evidence and a customer trial support the same use case.",
            "summary_ids": evidence,
            "action_ids": evidence,
            "counterpoint_ids": evidence,
            "change_ids": evidence,
        }
    name = lead.candidate.name
    chosen, fact = buyer_task(lead, decision.rival_feature_id if decision else None, avoid=base_test)
    both = list(dict.fromkeys(refs(fact, base_fact) + requirement_refs(lead)))
    news = [n for p in (lead, baseline) for n in p.news]
    update = (
        next((n for n in news if decision.news_id in n.source_ids), None)
        if decision
        else next(iter(news), None)
    )
    prefix = "Confirm whether the cited update applies to the buyer’s plan. " if update else ""
    requirement = f"Confirm {req.capability} on the proposed plan. " if req.capability else ""
    prefix = requirement + prefix
    return {
        "summary": (
            f"Start with {name} as a challenger to {target} for {req.audience}. {requirement}"
            f"Compare the effort involved in {chosen} before deciding whether to switch."
        ),
        "summary_ids": list(dict.fromkeys(lead.candidate.source_ids[:1] + both)),
        "counterpoint": (
            f"Keeping {target} preserves the current process for {base_test}. "
            f"If {name} cannot preserve that workflow, the disruption could outweigh the benefit."
        ),
        "counterpoint_ids": both,
        "action": (
            prefix + f"Have the same buyer try {chosen} in {target} and {name}. "
            "Record completion time, errors and any extra charges under equivalent terms."
        ),
        "action_ids": list(dict.fromkeys(both + refs(update))),
        "change_trigger": (
            f"Prioritize a response to {name} only if buyers finish faster without additional errors "
            f"and can still handle {base_test} at an acceptable total cost."
        ),
        "change_ids": both,
    }
