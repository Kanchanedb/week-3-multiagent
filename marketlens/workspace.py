"""Accessible, local-only views over one saved or live briefing.

All reading controls are native HTML. Neither changing rivals nor testing a
price submits a Streamlit form. The document remains usable without scripts.
"""

import tomllib
from collections.abc import Iterable
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from .icons import TEAL, icon, logo
from .models import Candidate, Claim, Source
from .plan_details import plan_terms
from .report import BriefView, cited_reason
from .workspace_data import Cell, Row, workspace

with (Path(__file__).resolve().parents[1] / "pyproject.toml").open("rb") as _metadata:
    _VERSION = tomllib.load(_metadata)["project"]["version"]


def brand(view: BriefView | None, label: str) -> str:
    stamp = f' <span class="date-stamp">{view.brief.as_of:%d %b %Y}</span>' if view else ""
    return f"""<div class="ml-brand">
        <span class="ml-wordmark">{icon("brand")}MarketLens <span class="ml-version">v{escape(_VERSION)}</span></span>
        <span class="ml-date"><span>{escape(label)}</span>{stamp}</span>
        </div>"""


def _radio(group: str, value: int, body: str, default: bool = False) -> str:
    return (
        f'<label><input type="radio" name="ml-{group}" value="{value}"'
        f"{' checked' if default else ''}><span>{body}</span></label>"
    )


def _scenario(offer: str, regular: str) -> str:
    if offer == regular:
        return offer
    return f'<span class="offer">{offer}</span><span class="regular">{regular}</span>'


def _popup(key: str, name: str, content: str) -> str:
    return f"""<aside id="ml-{key}" class="sheet" popover="auto" aria-label="{escape(name)}">
        <div class="sheet-bar"><b>{escape(name)}</b>
        <button type="button" popovertarget="ml-{key}" popovertargetaction="hide"
        aria-label="Close">{icon("close")}</button></div>{content}</aside>"""


def _source_link(source: Source, text: str) -> str:
    return (
        f'<a href="{escape(source.url)}" target="_blank" rel="noopener noreferrer">'
        f"{escape(text)} {icon('go', TEAL)}</a>"
    )


def _excerpts(view: BriefView) -> str:
    notes = []
    for n, source in enumerate(view.brief.sources, 1):
        host = urlsplit(source.url).hostname or ""
        date = f" · {source.published}" if source.published else ""
        origin = " · Context.dev page" if getattr(source, "scraped", False) else ""
        meta = f"<small>{escape(host)} · {escape(source.kind)}{date}{origin}</small>"
        detail = f"<h3>{escape(source.title)}</h3>{meta}"
        if source.excerpt:
            detail += f"<p>{escape(source.excerpt)}</p>"
        notes.append(_popup(f"ref-{n}", f"Source {n}", detail + _source_link(source, "Open original source")))
    return "".join(notes)


def _controls(names: list[str]) -> str:
    if len(names) < 2:
        return ""
    check = '<label class="diff"><input type="checkbox">Differences only</label>'
    if len(names) == 2:
        return check
    rivals = list(enumerate(names[1:], 1))
    options = "".join(f'<option value="{i}">{escape(name)}</option>' for i, name in rivals)
    mobile = "".join(_radio("pair", i, escape(name), i == 1) for i, name in rivals)
    return f"""{check}<select aria-label="Compare rivals" class="picker">
        <option value="0">All {len(rivals)} rivals</option>{options}</select>
        <div class="segments mobile-pair" role="radiogroup" aria-label="Compare rivals">{mobile}</div>"""


def _same(cells: Iterable[Cell]) -> bool:
    """Only collapse confirmed matches. Two evidence gaps do not establish parity."""
    cells = tuple(cells)
    return all(c.ids and c.tone != "muted" for c in cells) and len({c.text.casefold() for c in cells}) == 1


def _matching(row: Row) -> str:
    if _same(row.cells):
        return "match"
    return " ".join(f"match-{i}" for i, c in enumerate(row.cells[1:], 1) if _same([row.cells[0], c]))


class Reader:
    """Keep the same evidence numbering as the unfiltered exports."""

    def __init__(self, view: BriefView):
        self.view = view
        self.edition = workspace(view)
        self.other = workspace(view, regular=True) if self.edition.curated else self.edition
        self.names = [name for name, _ in view.products]

    def refs(self, ids: Iterable[str]) -> str:
        links = []
        for ref in dict.fromkeys(ids):
            if ref in self.view.index:
                n = self.view.index[ref]
                title = escape(self.view.sources[ref].title)
                links.append(
                    f'<button type="button" class="cite" popovertarget="ml-ref-{n}" '
                    f'title="{title}" aria-label="Source {n}, {title}">{n}</button>'
                )
        return '<span class="refs">' + "".join(links) + "</span>" if links else ""

    def _text(self, cell: Cell) -> str:
        return escape(cell.text) + self.refs(cell.ids)

    def _question(self) -> str:
        brief = self.view.brief
        target = self.names[0]
        if not brief.profiles:
            return f"What do we still need to compare {target} with alternatives?"
        if self.edition.curated:
            return "Should Asana match ClickUp’s price?"
        if brief.request.objective == "landscape" and brief.headline.endswith("?"):
            return brief.headline
        return {
            "landscape": f"Which competitors should {target} watch?",
            "comparison": f"How does {target} compare on price and features?",
            "market_entry": f"Who would {target} compete with in this market?",
            "strategy": f"How should {target} respond to competitors?",
            "monitoring": f"Which recent developments matter to {target}?",
        }[brief.request.objective]

    def _heading(self) -> str:
        brief = self.view.brief
        title = escape(self._question())
        if self.edition.curated:
            scope = (
                "Compare three alternatives for a US team of 10 that needs Gantt charts and pays annually."
            )
        else:
            # The question already states the objective in routed briefings.
            context = self.view.scope[1:] if brief.routing else self.view.scope
            scope = escape(" · ".join(context)) + self.refs(brief.category_refs)
        if len(self.names) > 2:
            target = escape(self.names[0])
            state = "lead" if self.edition.curated else "overall"
            title = f'<span class="{state}">{title}</span>'
            for i, name in enumerate(self.names[1:], 1):
                if i == 1 and self.edition.curated:
                    continue
                title += f'<span class="focus-{i}">How does {target} compare with {escape(name)}?</span>'
        scope_line = f'<div class="scope">{scope}</div>' if scope else ""
        return f'<div class="workspace-heading"><h1>{title}</h1>{scope_line}</div>'

    @staticmethod
    def _verdict(title: str, rationale: str, action: str, criteria: str, step: str = "Next step") -> str:
        heading = '<h2 class="overline">Recommendation</h2>'
        if title:
            heading = f'<div class="overline">Recommendation</div><h2 class="finding-title">{title}</h2>'
        reconsider = ""
        if criteria:
            reconsider = f"<details><summary>What would change the decision?</summary>{criteria}</details>"
        return f"""<div class="executive">
            <div class="story">{heading}{rationale}</div>
            <div class="next-step"><div class="overline">{step}</div>
            {action}{reconsider}</div></div>"""

    def _criteria(self, trigger: str) -> str:
        brief = self.view.brief
        if brief.counterpoint and not set(brief.counterpoint_ids).difference(self.view.sources):
            trigger += (
                '<div class="counterpoint"><strong>Counterargument</strong> '
                f"{escape(brief.counterpoint)}{self.refs(brief.counterpoint_ids)}</div>"
            )
        return trigger

    def _price_decision(self) -> str:
        # Only the reviewed offline edition has a second rate and a two-week test.
        trial = self.edition.advice[0]
        offer = escape(self.edition.rows[0].cells[1].detail.removesuffix(" less"))
        regular = escape(self.other.rows[0].cells[1].detail)
        costs = _scenario(
            f"ClickUp saves <b>{offer} a year</b> if its $9 offer lasts 12 months. "
            f"At $12 per seat, it costs <b>{regular}</b> than Asana.",
            f"At $12 per seat, ClickUp costs <b>{regular} per year</b> than Asana. "
            f"The team saves <b>{offer}</b> only if the $9 offer lasts 12 months.",
        )
        return self._verdict(
            "Test how chats become tasks before offering a discount.",
            costs + self.refs(self.edition.summary.ids),
            "Compare ClickUp’s chat-to-task feature with Asana’s Slack sync, where available. "
            "Count missed tasks and track setup time." + self.refs(trial.body.ids),
            self._criteria(self._text(trial.criteria)),
            "Next step · Two-week test",
        )

    def executive(self) -> str:
        brief = self.view.brief
        if self.edition.curated:
            panels = [f'<div class="lead">{self._price_decision()}</div>']
        else:
            headline = "" if brief.headline == self._question() else escape(brief.headline)
            trigger = ""
            if brief.change_trigger and not set(brief.change_ids).difference(self.view.sources):
                trigger = escape(brief.change_trigger) + self.refs(brief.change_ids)
            main = self._verdict(
                headline,
                self._text(self.edition.summary),
                escape(brief.action) + self.refs(brief.action_ids)
                if brief.action
                else "Check the cited evidence before making a decision.",
                self._criteria(trigger),
            )
            panels = [f'<div class="overall">{main}</div>']
        # A single-rival view needs that rival’s evidence and next step. The full
        # report may recommend a different product, including on small screens.
        if len(self.names) > 2:
            for i, a in enumerate(self.edition.advice, 1):
                if i == 1 and self.edition.curated:
                    continue
                name = self.names[i]
                reason = (
                    self._text(a.summary)
                    if self.edition.curated
                    else self._reason(brief.profiles[i - 1].candidate)
                )
                if name in self.view.contextual:
                    panel = self._verdict(
                        f"Check where buyers consider {escape(name)}.",
                        reason,
                        "Ask buyers which tasks overlap and whether one product could cover the full workflow.",
                        "",
                    )
                else:
                    panel = self._verdict(
                        escape(a.title), reason, self._text(a.body), self._text(a.criteria), escape(a.act)
                    )
                panels.append(f'<div class="focus-{i}">{panel}</div>')
        return f'<section aria-label="Recommendation" aria-live="polite">{"".join(panels)}</section>'

    def _product(self, i: int, name: str, plan: str) -> str:
        badge = "<b>Baseline</b>" if i == 0 else ""
        detail = f"<small>{escape(plan)} {badge}</small>" if plan or badge else ""
        if relationship := self.view.relationships.get(name):
            detail += f"<small>{escape(relationship)}</small>"
        if i and self.view.brief.profiles[i - 1].candidate.confidence == "weak":
            detail += '<small class="caution">Confirm buyer overlap (weak evidence)</small>'
        return f"""<th scope="col" class="col-{i}">
            <button type="button" popovertarget="ml-product-{i}" aria-label="View {escape(name)} profile">
            {logo(name)}<span>{escape(name)}</span>{icon("next")}</button>{detail}</th>"""

    def _value(self, cell: Cell, key: str) -> str:
        if key == "cost" and cell.ids:
            return f'<b>{escape(cell.text)}</b><small class="{cell.tone}">{escape(cell.detail)}</small>'
        tick = icon("check", TEAL) if key == "gantt" and cell.text == "Included" else ""
        return f'<span class="{cell.tone}">{tick}{self._text(cell)}</span>'

    def matrix(self) -> str:
        w = self.edition
        headers = "".join(self._product(i, n, w.plans[i]) for i, n in enumerate(self.names))
        stub = "Plan<small>USD · 10 seats</small>" if w.curated else "Product"
        rows = []
        for row, alt in zip(w.rows, self.other.rows, strict=True):
            cells = []
            for i, (a, b) in enumerate(zip(row.cells, alt.cells, strict=True)):
                value = self._value(a, row.key)
                if a != b:
                    value = _scenario(value, self._value(b, row.key))
                cells.append(f'<td class="col-{i}">{value}</td>')
            unit = f"<small>{escape(row.unit)}</small>" if row.unit else ""
            pictogram = {"pricing": "rate", "features": "plan"}.get(row.key, row.key)
            rows.append(f"""<tr class="r-{row.key} {_matching(row)}">
                <th scope="row">{icon(pictogram)}{escape(row.label)}{unit}</th>{"".join(cells)}</tr>""")
        heading = "How the alternatives compare" if w.advice else "What we could verify"
        note = "Unverified means the available sources do not settle the question."
        switch = ""
        if w.curated:
            heading = "How the plans compare"
            switch = f"""<div class="rates"><small>ClickUp rate</small>
                <div class="segments" role="radiogroup" aria-label="ClickUp monthly price scenario">
                {_radio("price", 0, "$9 offer", True)}{_radio("price", 1, "$12 regular")}</div></div>"""
            note = "Annual totals require confirmed Gantt charts. Check access on Wrike Team and monday.com Standard."
        caveats = []
        if not self.view.brief.baseline:
            caveats.append("Target baseline unavailable. Direct comparisons remain unverified.")
        if self.view.brief.request.capability and not any(r.key in ("gantt", "check") for r in w.rows):
            caveats.append(f"Verify support for {escape(self.view.brief.request.capability)} on each plan.")
        if self.view.context_note:
            caveats.append(escape(self.view.context_note))
        context = f'<div class="signals">{" ".join(caveats)}</div>' if caveats else ""
        label = escape(self.names[0]) + (" vs. competitors" if w.advice else " profile")
        return f"""<section aria-label="{label}">
          <div class="comparison-heading"><h2>{heading}</h2>
          <div class="filters">{switch}{_controls(self.names)}</div></div>{context}
          <div class="matrix"><table aria-label="Side-by-side comparison">
          <thead><tr><th scope="col">{stub}</th>{headers}</tr></thead>
          <tbody>{"".join(rows)}</tbody></table>
          <div class="matrix-foot"><span>{note}</span>
          <span class="on-filter">Only verified matches are hidden. Evidence gaps stay visible.</span>
          <details class="coverage"><summary>Evidence coverage</summary>
          Across the full briefing · {escape(self.view.coverage)}</details></div></div></section>"""

    def _reason(self, candidate: Candidate) -> str:
        return cited_reason(
            candidate, self.view.brief.request.company, lambda text, ids: escape(text) + self.refs(ids)
        )

    def _profile(self, i: int, name: str) -> str:
        def cited(claim: Claim | None) -> str:
            if not claim or set(claim.source_ids).difference(self.view.sources):
                return "Unverified"
            return escape(claim.text) + self.refs(claim.source_ids)

        profile = self.view.products[i][1]
        parts = []
        if not i and self.view.brief.alias_refs:
            parts.append(f"<h3>Company alias evidence</h3>{self.refs(self.view.brief.alias_refs)}")
        if site := self.view.official_sites.get(name):
            domain, ids = site
            parts.append(f"<h3>Official site</h3>{escape(domain)}{self.refs(ids)}")
        if i and profile:
            c = profile.candidate
            heading = self.view.relationships.get(name, "Why it made the shortlist")
            parts.append(f"<h3>{escape(heading)}</h3>{self._reason(c)}")
        price = next(r for r in self.edition.rows if r.key in ("pricing", "rate")).cells[i]
        label = self.edition.plans[i] or "Pricing"
        parts.append(f"<h3>{escape(label)}</h3>")
        if profile and price.ids:
            parts.append(cited(profile.pricing))
            if profile.terms.promotion:
                parts.append(f"<p>{escape(profile.terms.promotion)}</p>")
        else:
            parts.append("Unverified")
        if profile:
            parts.append("<h3>Core features</h3>")
            parts.append("".join(f"<p>{cited(item)}</p>" for item in profile.features) or "Unverified")
            parts.append(f"<h3>Positioning</h3>{cited(profile.positioning)}")
            if profile.analyst_fit:
                parts.append(f"<h3>Analyst interpretation</h3>{cited(profile.analyst_fit)}")
            if profile.requirement:
                req = escape(self.view.brief.request.capability)
                parts.append(f"<h3>{req}</h3>{profile.requirement.status.title()}")
                parts.extend(f"<p>{cited(item)}</p>" for item in profile.requirement.evidence)
        parts.append("<h3>Recent developments</h3>")
        news = [
            f"<p><b>{when}</b> · {escape(text)}{self.refs(ids)}</p>"
            for when, text, ids in self.view.updates(profile)
        ]
        parts.append("".join(news) or "No verified update in this window.")
        return _popup(f"product-{i}", name + " · Original briefing", "".join(parts))

    def advisor(self) -> str:
        w = self.edition
        if not w.advice:
            return ""
        choices, panels = [], []
        for i, a in enumerate(w.advice, 1):
            name = self.names[i]
            rival = f"{logo(name)}{escape(name)}"
            option = f"<b>{rival}{icon('next', TEAL)}</b><small>{escape(a.topic)}</small>"
            choices.append(_radio("advice", i, option, i == 1))
            if name in self.view.contextual:
                candidate = self.view.brief.profiles[i - 1].candidate
                panels.append(f"""<article class="response show-{i}" aria-label="{escape(name)} market context">
                    <div class="trial"><h3>Check where buyers consider {escape(name)}.</h3>
                    {self._reason(candidate)}
                    <h4>What to verify</h4>Ask buyers which tasks overlap and whether one product
                    could cover the full workflow on its own.</div></article>""")
                continue
            # A focused pair already has its trial above the matrix. The reviewed
            # ClickUp trial also leads the unfiltered sample.
            trial = ""
            if not (w.curated and i == 1):
                trial = f"""<div class="trial overall">
                    <h4>{icon("plan", TEAL)}{escape(a.act)}</h4>{self._text(a.body)}
                    <details><summary>What would change the decision?</summary>
                    {self._text(a.criteria)}</details></div>"""
            panels.append(f"""<article class="response show-{i}" aria-label="{escape(name)} recommendation">
                <div class="argument"><div><h3>{icon("change", TEAL)}Why teams might switch</h3>
                {self._text(a.why)}</div><div><h3>{icon("check", TEAL)}Why they might stay</h3>
                {self._text(a.stay)}</div></div>{trial}</article>""")
        select = ""
        if len(choices) > 1:
            select = f'<div class="challengers" role="radiogroup" aria-label="Choose a challenger">{"".join(choices)}</div>'
        heading = "How buyers might choose" if self.view.contextual else "Reasons to switch or stay"
        return f"""<details class="advisor"><summary>{heading}</summary>
            <div class="advice-grid">{select}<div class="responses">{"".join(panels)}</div></div></details>"""

    def _comparison_notes(self) -> str:
        notes = self.view.brief.comparison_notes
        if not notes:
            return ""
        items = "".join(f"<li>{escape(note.text)}{self.refs(note.source_ids)}</li>" for note in notes)
        return f"<section><h2>What the evidence supports</h2><ul>{items}</ul></section>"

    def render(self, label: str) -> str:
        profiles = "".join(self._profile(i, name) for i, name in enumerate(self.names))
        return f"""<div class="workspace {"curated" if self.edition.curated else "reported"}">
            <div class="compact-date">{escape(label)} · {self.view.brief.as_of:%d %b %Y}</div>
            {self._heading()}{self.executive()}{self._comparison_notes()}{self.matrix()}{plan_terms(self.view, self.refs)}
            {self.advisor()}{profiles}{_excerpts(self.view)}</div>"""
