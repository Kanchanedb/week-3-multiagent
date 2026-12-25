"""Read-only data for the comparison, executive finding and decision tests.

Only the archived example has a reviewed alternate price. Other reports pair
a suggested buyer test with the selected rival's own evidence.
"""

import json
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256

from .comparison import buyer_task, refs, requirement_refs
from .models import Briefing, Claim, Profile
from .pricing import primary_price
from .report import BriefView


@dataclass(frozen=True)
class Cell:
    text: str
    ids: tuple[str, ...] = ()
    detail: str = ""
    tone: str = ""


@dataclass(frozen=True)
class Row:
    key: str
    label: str
    unit: str
    cells: tuple[Cell, ...]


@dataclass(frozen=True)
class Advice:
    headline: str
    summary: Cell
    topic: str
    title: str
    why: Cell
    stay: Cell
    act: str
    body: Cell
    criteria: Cell


@dataclass(frozen=True)
class Workspace:
    curated: bool
    scope: str
    plans: tuple[str, ...]
    rows: tuple[Row, ...]
    advice: tuple[Advice, ...]
    headline: str
    summary: Cell


_UNVERIFIED = Cell("Unverified", tone="muted")
# The editorial comparison is specific to samples/asana.json, including the
# source excerpts, order, scope and news dates. A new edition needs review.
_ASANA_EDITION = "82edea45d9f3fc62ce8a48c7550d602272acc1896b02e2bdad938300bd95d9ee"


def _edition(brief: Briefing) -> str:
    return sha256(json.dumps(brief.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()


def _reported(view: BriefView) -> Workspace:
    brief = view.brief
    profiles = [p for _, p in view.products]

    def claim(item: Claim | None) -> Cell:
        if not item or not item.source_ids or set(item.source_ids).difference(view.sources):
            return _UNVERIFIED
        return Cell(item.text, tuple(item.source_ids))

    def price(profile: Profile | None) -> Cell:
        if not profile or not profile.pricing:
            return _UNVERIFIED
        if profile.candidate.name.casefold() in view.disputed:
            return _UNVERIFIED
        item = claim(profile.pricing)
        if any(not primary_price(profile.candidate, view.sources[ref]) for ref in item.ids):
            return _UNVERIFIED
        return item

    def comparison(profile: Profile | None, offer: Cell) -> Cell:
        if not profile:
            return _UNVERIFIED
        if profile.candidate.name.casefold() in view.disputed:
            ids = view.disputed[profile.candidate.name.casefold()]
            return Cell("Conflicting offers. Verify the price.", ids if len(ids) >= 2 else (), tone="muted")
        if offer == _UNVERIFIED:
            return Cell("Confirm the price and plan terms.", tone="muted")
        return Cell(profile.comparability or "Confirm comparable terms.", offer.ids)

    def advice(rival: Profile) -> Advice:
        candidate = rival.candidate
        name, target = candidate.name, brief.request.company
        ids = tuple(ref for ref in candidate.source_ids if ref in view.sources)
        reason = Cell(candidate.reason, ids) if ids else _UNVERIFIED
        # A briefing-wide recommendation can be about a different rival. Anchor
        # the proposed trial to this pair and the passages behind its advantage.
        supporting = rival.advantage.source_ids if rival.advantage else []

        def focus(profile: Profile | None, avoid: str | None = None) -> tuple[str, Claim | None]:
            if not profile:
                return "", None
            relevant = {s for feature in profile.features for s in feature.source_ids}
            preferred = next((ref for ref in supporting if ref in relevant), None)
            return buyer_task(profile, preferred, avoid)

        base_task, base_fact = focus(brief.baseline)
        task, fact = focus(rival, base_task)
        pair = tuple(refs(fact, base_fact))
        required = brief.request.capability
        if required and (not rival.requirement or rival.requirement.status != "supported"):
            status = rival.requirement.status if rival.requirement else "unverified"
            proof = tuple(requirement_refs(rival) or supporting) or ids
            title = f"Support for {required} is {status}."
            step = "Verify the requirement first"
            instruction = {
                "unsupported": f"Exclude {name} as a replacement for {target} while the requirement for {required} applies.",
                "conflicting": f"Resolve the conflicting {required} claims for {name} before comparing with {target}.",
                "unverified": f"Consider {name} alongside {target} only if the intended plan includes {required}.",
            }
            body = Cell(instruction[status], proof)
            criteria = Cell(
                f"Reconsider {name} once current documentation and a buyer demonstration confirm {required}.",
                proof,
            )
        elif (
            candidate.confidence == "weak"
            or not base_fact
            or not fact
            or not ids
            or set(pair).difference(view.sources)
        ):
            title = "Verify buyer overlap before responding."
            step = "Check the shortlist"
            body = Cell(
                f"Ask a buyer to demonstrate the same task in {target} and {name}. "
                "Request the missing product evidence and comparable terms from both vendors.",
                ids,
            )
            criteria = Cell(
                "Revisit the comparison when a buyer confirms both products are substitutes "
                "and their plan documents cover the required workflow.",
                ids,
            )
        else:
            title = f"Test whether {name} saves buyers a step."
            step = "Run a side-by-side trial"
            body = Cell(
                f"Have the same buyer try {task} in {target} and {name}. "
                "Measure completion time, errors and setup effort. Confirm comparable fees.",
                pair,
            )
            criteria = Cell(
                f"Prioritize a response if {name} is faster without more errors, "
                f"still supports {base_task} and justifies the cost of switching.",
                pair,
            )
        return Advice(
            headline=f"Why {candidate.name} made the shortlist",
            summary=reason,
            topic=f"{candidate.confidence.title()} evidence"
            if candidate.confidence != "unrated"
            else "Buyer fit",
            title=title,
            why=claim(rival.advantage),
            stay=claim(rival.limitation),
            act=step,
            body=body,
            criteria=criteria,
        )

    def required(profile: Profile | None) -> Cell:
        if not profile or not profile.requirement:
            return _UNVERIFIED
        status = profile.requirement.status
        return Cell(
            status.title(),
            tuple(requirement_refs(profile)),
            tone="good" if status == "supported" else "muted",
        )

    prices = tuple(price(p) for p in profiles)
    plans = tuple(
        p.terms.plan if p and offer != _UNVERIFIED else "" for p, offer in zip(profiles, prices, strict=True)
    )
    requirement_rows: tuple[Row, ...] = ()
    if any(p and p.requirement for p in profiles):
        requirement_rows = (
            Row("check", brief.request.capability, "required", tuple(required(p) for p in profiles)),
        )
    rows = (
        Row("pricing", "Pricing", "reported terms", prices),
        Row(
            "features",
            "Core feature",
            "example",
            tuple(claim(p.features[0] if p and p.features else None) for p in profiles),
        ),
        *requirement_rows,
        Row(
            "fit",
            "Positioning",
            "vendor claims",
            tuple(claim(p.positioning if p else None) for p in profiles),
        ),
        Row(
            "eye",
            "Check first",
            "",
            tuple(comparison(p, offer) for p, offer in zip(profiles, prices, strict=True)),
        ),
    )
    return Workspace(
        curated=False,
        scope=" · ".join(view.scope),
        plans=plans,
        rows=rows,
        advice=tuple(advice(rival) for rival in brief.profiles),
        headline=brief.headline,
        summary=Cell(brief.summary, tuple(brief.summary_ids)),
    )


def _usd(amount: Decimal) -> str:
    return f"${amount:,.2f}"


def _costs(view: BriefView, regular: bool) -> tuple[Row, Row] | None:
    # BriefView checks all rates, offer terms, seat counts and source IDs first.
    costs = {cost.name: cost for cost in view.costs()}
    if not costs:
        return None
    seat_months = 12 * view.brief.request.seats
    baseline = Decimal(str(costs["Asana"].usd))
    totals, rates = [], []
    for name, profile in view.products:
        if name not in costs:
            # This edition still has a published unit rate, but no eligible comparison.
            if not profile or not profile.pricing:
                return None
            rates.append(Cell(profile.terms.unit.split()[0], tuple(profile.pricing.source_ids)))
            totals.append(_UNVERIFIED)
            continue
        cost = costs[name]
        total = Decimal(str(cost.usd))
        if name == "ClickUp" and regular:
            # The reviewed excerpt explicitly lists $12 as the regular rate.
            # This is a what-if scenario, never a change to the stored report.
            total = Decimal(12) * seat_months
        delta = total - baseline
        detail, tone = "Reference", "muted"
        if delta:
            detail = _usd(abs(delta)) + (" less" if delta < 0 else " more")
            tone = "good" if delta < 0 else "bad"
        refs = ("asana-price", cost.source_id) if delta else (cost.source_id,)
        totals.append(Cell(_usd(total), refs, detail, tone))
        rates.append(Cell(_usd(total / seat_months), (cost.source_id,)))
    return (
        Row("cost", "Annual cost", "vs. Asana", tuple(totals)),
        Row("rate", "Per seat", "per month", tuple(rates)),
    )


def _experiments(regular: bool) -> tuple[Advice, ...]:
    return (
        Advice(
            headline="ClickUp costs $121.20 more at its regular rate."
            if regular
            else "ClickUp saves $238.80 a year at the offer price.",
            summary=Cell(
                "The $9 offer reverses the comparison. Confirm the rate for all 12 months."
                if regular
                else "At its listed $12 rate, ClickUp costs $121.20 more. Renewal terms are unconfirmed.",
                ("asana-price", "clickup-price"),
            ),
            topic="Chat to task",
            title="Test the handoff before offering a discount.",
            why=Cell(
                "ClickUp turns a chat message into a linked task. That could reduce missed handoffs.",
                ("clickup-price", "clickup-chat"),
            ),
            stay=Cell(
                "Asana lists unlimited automations. Core lists 1,000 per month. Check how each counts a run.",
                ("asana-price", "clickup-price"),
            ),
            act="Run a two-week trial",
            body=Cell(
                "Compare ClickUp chat with Asana’s Slack sync where early access is available. "
                "Track missed handoffs and setup hours.",
                ("asana-release", "clickup-chat"),
            ),
            criteria=Cell(
                "If Asana misses more handoffs, fix the workflow first. "
                "If the tools tie, consider a discount only when confirmed savings, "
                "including canceled subscriptions, exceed migration and training costs.",
                ("asana-price", "clickup-price", "asana-release", "clickup-chat"),
            ),
        ),
        Advice(
            headline="Confirm Gantt charts on Wrike Team.",
            summary=Cell(
                "Team mentions Gantt planning for 2 to 15 users. Verify chart access before comparing total costs.",
                ("asana-price", "wrike-price"),
            ),
            topic="Delivery schedules",
            title="Check team growth before matching the price.",
            why=Cell(
                "Moving a task in Wrike can shift dependent work automatically. "
                "That may help delivery leads.",
                ("wrike-price", "wrike-gantt"),
            ),
            stay=Cell(
                "Asana Starter has no seat cap and lets the team measure schedule drift against a baseline.",
                ("asana-price", "asana-gantt"),
            ),
            act="Reprice the next hire",
            body=Cell(
                "Confirm Gantt charts and review the team’s hiring plan. "
                "If headcount could exceed 15, request the cost of Wrike’s next plan.",
                ("asana-price", "wrike-price"),
            ),
            criteria=Cell(
                "Reconsider a retention offer only if the right-sized Wrike plan still "
                "saves money after migration and improves schedule changes.",
                ("asana-price", "wrike-price", "wrike-gantt"),
            ),
        ),
        Advice(
            headline="Confirm Gantt charts on monday.com Standard.",
            summary=Cell(
                "Standard mentions Gantt. Verify chart access and the duration of the AI credit discount.",
                ("asana-price", "monday-price"),
            ),
            topic="Board automation",
            title="Show how much automation the team needs.",
            why=Cell(
                "Workflows can create tasks and notify the next person when a task changes hands.",
                ("monday-price", "monday-work"),
            ),
            stay=Cell(
                "Starter lists unlimited automations. Standard lists 250 monthly "
                "automation actions and three workflows.",
                ("asana-price", "monday-price"),
            ),
            act="Test a workflow handoff",
            body=Cell(
                "Confirm Gantt charts first. Ask an operations lead to run a typical launch. "
                "Record automation actions and check the duration of the AI credit discount.",
                ("asana-price", "monday-price", "monday-work"),
            ),
            criteria=Cell(
                "If the team stays inside the limits and saves enough staff time "
                "to justify switching costs, prioritize the workflow gap.",
                ("asana-price", "monday-price", "monday-work"),
            ),
        ),
    )


def workspace(view: BriefView, regular: bool = False) -> Workspace:
    """Use report order, keeping the unranked target first even without a profile."""
    if view.brief.mode != "sample" or _edition(view.brief) != _ASANA_EDITION:
        return _reported(view)

    costs = _costs(view, regular)
    if not costs:
        return _reported(view)
    annual, rates = costs
    return Workspace(
        curated=True,
        scope="10 US seats · Annual billing · Gantt charts required",
        plans=tuple(p.terms.plan if p else "" for _, p in view.products),
        headline="ClickUp’s price edge depends on the offer.",
        summary=Cell(
            "At its listed $12 rate, ClickUp Core costs $121.20 more a year than Asana Starter. "
            "At $9 a seat, it saves the team $238.80. Confirm renewal terms."
            if regular
            else "At $9 a seat, ClickUp Core saves a team of ten $238.80 a year against Asana Starter. "
            "At its listed $12 rate, the team pays $121.20 more. Confirm renewal terms.",
            ("asana-price", "clickup-price"),
        ),
        rows=(
            annual,
            rates,
            Row(
                "gantt",
                "Gantt charts",
                "plan evidence",
                tuple(
                    Cell("Included", tuple(requirement_refs(p)))
                    if p and p.requirement and p.requirement.status == "supported"
                    else _UNVERIFIED
                    for _, p in view.products
                ),
            ),
            Row(
                "bolt",
                "Automations",
                "per month",
                (
                    Cell("Unlimited", ("asana-price",)),
                    Cell("1,000", ("clickup-price",)),
                    _UNVERIFIED,
                    Cell("250 actions", ("monday-price",)),
                ),
            ),
            Row(
                "fit",
                "Buyer fit",
                "analyst interpretation",
                (
                    Cell("Tracking schedule changes", ("asana-gantt",)),
                    Cell("Turning chats into tasks", ("clickup-chat",)),
                    Cell("Rescheduling linked tasks", ("wrike-gantt",)),
                    Cell("Automating handoffs", ("monday-work", "monday-price")),
                ),
            ),
            Row(
                "eye",
                "Check first",
                "",
                (
                    Cell("Slack sync is in early access", ("asana-release",)),
                    Cell(
                        "Regular price scenario" if regular else "Offer duration and eligibility",
                        ("clickup-price",),
                    ),
                    Cell("New purchases, 2–15 users", ("wrike-price",)),
                    Cell("AI credit discount term", ("monday-price",)),
                ),
            ),
        ),
        advice=_experiments(regular),
    )
