"""Shared reading rules and a portable Markdown edition of the three-question brief."""

import html
import re
from urllib.parse import quote

from .comparison import product_claims
from .models import DEPTHS, OBJECTIVES, QUESTIONS, AnnualCost, Briefing, Profile, RequestedMode
from .pricing import check_annual_costs, primary_price

MODES: dict[RequestedMode, str] = {"auto": "Auto"}
MODES.update(DEPTHS.items())
AUTO_REPLAY_NOTE = (
    "This replay uses archived Asana evidence. Search activity is simulated. No model was called."
)
REPLAY_NOTE = "The local replay uses scripted model responses and archived Asana evidence."
PARTIAL_NOTE = "Partial results. Review the research notes for missing evidence and provider issues."


def _text(value: str) -> str:
    """Keep untrusted snippets in one Markdown block, without embedded links."""
    plain = html.escape(" ".join(value.split()), quote=False)
    plain = re.sub(r"([\\|\[\]*_`~])", r"\\\1", plain)
    plain = re.sub(r"^([#+-])", r"\\\1", plain)
    plain = re.sub(r"^(\d+)([.)])(?=\s)", r"\1\\\2", plain)
    # Suppress automatic link creation in GFM. Only the separate, validated
    # citation URL should navigate away from the briefing.
    plain = re.sub(r"\b(https?|ftp)://", r"\1&#58;//", plain, flags=re.I)
    return re.sub(r"\b(www)\.", r"\1&#46;", plain, flags=re.I)


def price_terms(profile: Profile | None) -> list[tuple[str, str]]:
    """Group related fields without imputing missing terms or converting prices."""
    if not profile or not profile.pricing:
        return []
    terms = profile.terms
    if not any(terms.model_dump().values()):
        return []
    return [
        ("Plan", terms.plan),
        ("Currency", terms.currency),
        ("Market", terms.region),
        ("Unit", terms.unit),
        ("Quantity", terms.quantity),
        ("Billing", terms.cadence),
        ("Promotion", terms.promotion),
        ("Capability", terms.capability),
    ]


class BriefView:
    """Use one ordering, citation key and evidence policy for both output formats."""

    def __init__(self, brief: Briefing):
        self.brief = brief
        self.simulated = bool(brief.usage and brief.usage.simulated)
        self.auto = bool(brief.routing and brief.routing.requested == "auto")
        self.replay_label = ("Auto" if self.auto else "Deep Agents") + " replay · No API usage"
        self.replay_note = (
            AUTO_REPLAY_NOTE if self.auto and brief.usage and not brief.usage.model_calls else REPLAY_NOTE
        )
        self.limit_label = "Active path limit" if brief.routing else "Limit"
        self.activity = "Simulated activity" if self.simulated else "Run activity"
        self.count_label = "Simulated" if self.simulated else "Used"
        req = brief.request
        self.sources = {s.id: s for s in brief.sources}
        self.index = {s.id: n for n, s in enumerate(brief.sources, 1)}
        disputes = brief.routing.conflict_ids if brief.routing else {}
        self.disputed = {
            name.casefold(): tuple(
                ref
                for ref in dict.fromkeys(refs)
                if ref in self.sources and self.sources[ref].kind == "pricing"
            )
            for name, refs in disputes.items()
        }
        self.scope = [req.region, req.industry, req.audience]
        if brief.routing:
            self.scope.insert(0, OBJECTIVES[req.objective])
        if req.seats:
            self.scope.append(f"{req.seats:,} seats")
        if req.capability:
            self.scope.append("Requires " + req.capability)
        self.products = [(req.company, brief.baseline)]
        self.products.extend((p.candidate.name, p) for p in brief.profiles)
        self.notes = list(brief.warnings)
        if not brief.baseline:
            self.notes.append("Target baseline unavailable. Direct comparisons remain unverified.")
        for profile in brief.profiles:
            c = profile.candidate
            if c.confidence == "weak":
                self.notes.append(f"{c.name} has weak evidence of direct competition. Confirm buyer overlap.")
        self.method = brief.methodology or (
            "This saved briefing has no detailed method record. Use the links to check each finding."
        )
        self.decisions = [
            ("Counterargument", brief.counterpoint, brief.counterpoint_ids),
            ("Recommended action", brief.action, brief.action_ids),
            ("What would change the decision", brief.change_trigger, brief.change_ids),
        ]

    @property
    def coverage(self) -> str:
        """Count products with a cited field. An uncovered slot is never a negative finding."""
        total = len(self.products)
        profiles = [p for _, p in self.products if p]
        prices = sum(
            bool(
                p.pricing
                and p.candidate.name.casefold() not in self.disputed
                and all(
                    ref in self.sources and primary_price(p.candidate, self.sources[ref])
                    for ref in p.pricing.source_ids
                )
            )
            for p in profiles
        )
        counts = [
            ("Pricing", prices),
            ("Features", sum(bool(product_claims(p)) for p in profiles)),
            ("Positioning", sum(bool(p.positioning) for p in profiles)),
            ("Dated news", sum(any(self.updates(p)) for p in profiles)),
        ]
        if any(p.requirement for p in profiles):
            counts.append(
                (
                    "Required feature supported",
                    sum(bool(p.requirement and p.requirement.status == "supported") for p in profiles),
                )
            )
        return " · ".join(f"{field} {count}/{total}" for field, count in counts)

    @property
    def depth_summary(self) -> str:
        """Avoid retroactively assigning a research objective or route to legacy reports."""
        route = self.brief.routing
        if not route:
            return ""
        return (
            f"Requested {MODES[route.requested]} · Maximum {DEPTHS[route.ceiling]} · "
            f"Executed {DEPTHS[route.executed]}"
        )

    def route_details(self) -> list[tuple[str, str, list[str]]]:
        route = self.brief.routing
        if not route:
            return []
        score = f"{route.score}/14 · Suggested {DEPTHS[route.suggested]}"
        rows: list[tuple[str, str, list[str]]] = [
            ("Decision", " ".join(route.reasons), []),
            ("Provisional score", score, []),
            ("Signals", " · ".join(route.signals) or "No complexity signals recorded.", []),
            ("Remaining gaps", " · ".join(route.gaps) or "No material gaps flagged for this objective.", []),
        ]
        for company, _ in self.products:
            ids = list(self.disputed.get(company.casefold(), ()))
            if len(ids) >= 2:
                rows.append((f"Conflicting offers · {company}", "Price withheld pending verification.", ids))
        return rows

    def usage_rows(self) -> list[tuple[str, int, int]]:
        """Provider and tool counters are activity, separate from market evidence."""
        usage = self.brief.usage
        if not usage:
            return []
        rows = [("Tavily searches", usage.searches, usage.search_limit)]
        if usage.model_limit or self.auto:
            rows.append(("OpenAI model calls", usage.model_calls, usage.model_limit))
        if usage.tool_limit:
            rows.append(("Tool calls", usage.tool_calls, usage.tool_limit))
        return rows

    def metrics_rows(self) -> list[tuple[str, str]]:
        usage = self.brief.usage
        if not usage or not usage.metrics or usage.simulated:
            return []
        m = usage.metrics
        cap = m.policy.limit_usd
        money = (
            f"${m.estimated_usd:,.6f}"
            if m.estimated_usd is not None
            else "Unavailable — missing rates or provider usage"
        )
        if m.estimated_usd is None and m.accounted_usd:
            money += f" · ${m.accounted_usd:f} accounted for"
        if cap is not None:
            money += f" · Limit ${cap:f}"
        if m.held_usd:
            money += f" · ${m.held_usd:f} held for unconfirmed calls"
        tokens = (
            (
                f"{m.input_tokens:,} input · {m.output_tokens:,} output · "
                f"Usage reported for {m.reported_calls}/{usage.model_calls} calls"
            )
            if usage.model_calls
            else "No model calls"
        )
        if usage.model_calls and not m.reported_calls:
            tokens = f"Usage unavailable for {usage.model_calls} model calls"
        cache = f"{m.cache_hits} searches reused"
        if m.cache_hits:
            cache += f" · Oldest result {m.oldest_hit_seconds} seconds old"
        stages = " · ".join(f"{name} {ms / 1000:.2f}s" for name, ms in m.stage_ms.items())
        rows = [
            ("Elapsed", f"{m.elapsed_ms / 1000:.2f}s · Deadline {m.policy.deadline_seconds}s"),
            ("Stage times", stages),
            ("Search reuse", cache),
            ("Reported tokens", tokens),
            ("Estimated cost (USD)", money),
            (
                "Evidence after initial verification",
                f"{m.before_fields} → {m.after_fields} covered fields · {m.added_fields} added · {m.lost_fields} withdrawn · "
                f"{m.extra_searches} further searches · {m.extra_model_calls} further model calls",
            ),
        ]
        if usage.searches:
            label = "Public keyless" if m.keyless_searches == usage.searches else "Account"
            credits = (
                f"{m.search_credits} credits reported" if m.search_receipts else "Credit usage unavailable"
            )
            rows.insert(
                2, ("Search usage", f"{label} · {credits} · {m.search_receipts}/{usage.searches} receipts")
            )
        if m.stopped:
            rows.insert(0, ("Run limit", m.stopped))
        return rows

    def assignments(self) -> str:
        usage = self.brief.usage
        if not usage or (self.brief.mode != "deepagents" and not usage.delegations):
            return ""
        roles = {
            "competitor-discovery": "Competitor discovery",
            "company-research": "Company research",
            "comparative-analysis": "Comparative analysis",
        }
        counts = [f"{label} × {usage.delegations.get(key, 0)}" for key, label in roles.items()]
        return " · ".join(counts)

    def updates(self, profile):
        """Cite only dated news inside the actual window of this report."""
        if profile:
            for item in profile.news:
                refs = [self.sources[i] for i in item.source_ids if i in self.sources]
                refs = [
                    s
                    for s in refs
                    if s.kind == "news"
                    and s.published
                    and 0 <= (self.brief.as_of - s.published).days < self.brief.request.news_days
                ]
                if refs:
                    dates = sorted({str(s.published) for s in refs})
                    yield ", ".join(dates), item.text, [s.id for s in refs]

    def costs(self) -> list[AnnualCost]:
        """No price parsing or extrapolation. Plot only documented annual totals."""
        if len(self.brief.annual_costs) < 2:
            return []
        try:
            check_annual_costs(self.brief)
        except (KeyError, ValueError):
            return []
        return sorted(self.brief.annual_costs, key=lambda c: (c.name != self.brief.request.company, c.usd))


def render_markdown(report: Briefing) -> str:
    view = BriefView(report)
    req = report.request
    labels = {
        "sample": "Curated offline example",
        "tavily": "Tavily · source excerpts",
        "openai": "Tavily + OpenAI · see research notes for any fallback",
        "deepagents": "Deep Agents · Tavily + OpenAI",
    }

    def url(ref):
        return quote(view.sources[ref].url, safe=":/?&=%+_.-#~")

    def cited(text, ids):
        if not text:
            return "Unverified"
        refs = " ".join(f"[{view.index[i]}]({url(i)})" for i in dict.fromkeys(ids) if i in view.sources)
        return f"{_text(text)} {refs}".strip()

    def claim(item):
        if not item or not any(i in view.sources for i in item.source_ids):
            return "Unverified"
        return cited(item.text, item.source_ids)

    rows = [
        f"# {_text(report.headline)}",
        "",
        f"**{view.replay_label if view.simulated else labels[report.mode]}** · {report.as_of} · "
        + " · ".join(map(_text, view.scope)),
        *(["", _text(view.depth_summary)] if view.depth_summary else []),
        *(["", view.replay_note] if view.simulated else []),
        *(["", PARTIAL_NOTE] if report.usage and report.usage.partial else []),
        "",
        "**Executive summary**",
        "",
        cited(report.summary, report.summary_ids),
        "",
        "**Evidence coverage** · " + view.coverage,
        "",
        f"## {QUESTIONS[0]}",
        "",
    ]
    if report.profiles:
        rows += ["| Rank | Competitor | Confidence | Why it belongs on the shortlist |", "|---|---|---|---|"]
    else:
        rows += ["No candidates had enough evidence for a shortlist."]
    for rank, profile in enumerate(report.profiles, start=1):
        c = profile.candidate
        rows.append(
            f"| {rank} | {_text(c.name)} | {c.confidence.title()} | {cited(c.reason, c.source_ids)} |"
        )
    if view.notes:
        rows += ["", "### Evidence gaps and research notes", ""] + ["- " + _text(w) for w in view.notes]
    rows += [
        "",
        f"## {QUESTIONS[1]}",
        "",
        "Reported facts and vendor positioning. Missing terms are marked unverified.",
        "",
        "| Product | Pricing | Core features | Positioning |",
        "|---|---|---|---|",
    ]
    for name, p in view.products:
        label = _text(name) + (" (unranked baseline)" if name == req.company else "")
        features = "<br>".join(claim(c) for c in p.features) if p else ""
        positioning = claim(p and p.positioning)
        if p and p.analyst_fit:
            positioning += "<br>**Analyst interpretation** " + claim(p.analyst_fit)
        rows.append(f"| {label} | {claim(p and p.pricing)} | {features or 'Unverified'} | {positioning} |")
    if any(p and p.requirement for _, p in view.products):
        rows += [
            "",
            "### Required capability · " + _text(req.capability),
            "",
            "Check inclusion and eligibility on the intended plan separately.",
            "",
        ]
        for name, p in view.products:
            check = p.requirement if p else None
            status = check.status.title() if check else "Unverified"
            proof = " ".join(claim(c) for c in check.evidence) if check else ""
            rows.append(f"- **{_text(name)}** — {status} {proof}".rstrip())
    rows += ["", "### Terms and comparability", ""]
    for name, p in view.products:
        terms = price_terms(p)
        details = " · ".join(f"{k} — {v or 'Unverified'}" for k, v in terms)
        terms_text = cited(details, p.pricing.source_ids) if terms and p and p.pricing else "Unverified"
        parity = _text(p.comparability) if p and p.comparability else "Parity unverified."
        rows.append(f"- **{_text(name)}** — {terms_text}  \n  {parity}")
    costs = view.costs()
    if costs:
        rows += [
            "",
            "### Annual cost for the team · Derived",
            "",
            "| Product | Annual cost (USD) |",
            "|---|---:|",
        ]
        for cost in costs:
            amount = cited(f"${cost.usd:,.2f}", [cost.source_id])
            rows.append(f"| {_text(cost.name)} | {amount} |")
    if report.profiles:
        rows += [
            "",
            f"### Switching from {_text(req.company)} · Inferences",
            "",
            "| Competitor | Potential advantage | Limitation |",
            "|---|---|---|",
        ]
    for profile in report.profiles:
        rows.append(
            f"| {_text(profile.candidate.name)} | {claim(profile.advantage)} | {claim(profile.limitation)} |"
        )
    rows += ["", f"## {QUESTIONS[2]}", "", f"### News · {req.news_days} days through {report.as_of}", ""]
    for name, p in view.products:
        updates = list(view.updates(p))
        if not updates:
            rows.append(f"- **{_text(name)}** — No verified update in this window.")
        for dates, text, refs in updates:
            rows.append(f"- **{_text(name)}** · {dates} — {cited(text, refs)}")
    for label, text, ids in view.decisions:
        rows += ["", f"### {label}", "", cited(text, ids)]
    rows += ["", "### Methods and assumptions", "", _text(view.method)]
    if report.assumptions:
        rows += [""] + ["- " + _text(a) for a in report.assumptions]
    if route_rows := view.route_details():
        rows += ["", "### Research decision", ""]
        rows += [f"- **{_text(label)}** — {cited(value, ids)}" for label, value, ids in route_rows]
    if report.usage:
        rows += [
            "",
            f"### {view.activity}",
            "",
            f"| Request type | {view.count_label} | {view.limit_label} |",
            "|---|---:|---:|",
        ]
        rows += [f"| {name} | {used} | {limit} |" for name, used, limit in view.usage_rows()]
        if metrics := view.metrics_rows():
            rows += [""] + [f"- **{_text(k)}** — {_text(v)}" for k, v in metrics]
        if assignments := view.assignments():
            rows += [
                "",
                "**Specialist assignments**",
                "",
                assignments,
                "",
                f"Research notes recorded — {report.usage.notes}. "
                "Activity counts describe execution. The linked sources support the findings.",
            ]
    rows += ["", "### Source register", ""]
    if not report.sources:
        rows.append("No sources were verified.")
    for s in report.sources:
        date_label = f" · {s.published}" if s.published else ""
        rows.append(f"{view.index[s.id]}. [{_text(s.title)}]({url(s.id)}) · {s.kind}{date_label}")
    return "\n".join(rows) + "\n"
