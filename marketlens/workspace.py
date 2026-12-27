"""Accessible, local-only views over one saved or live briefing.

All reading controls are native HTML. Neither changing rivals nor testing a
price submits a Streamlit form. The document remains usable without scripts.
"""

import re
from collections.abc import Iterable
from html import escape
from urllib.parse import urlsplit

from .icons import MINT, TEAL, WARNING, icon, logo
from .models import Candidate, Claim, Source
from .report import BriefView, cited_reason
from .workspace_data import Advice, Cell, Row, Workspace, workspace


def brand(view: BriefView | None, label: str) -> str:
    stamp = f' <span class="date-stamp">{view.brief.as_of:%d %b %Y}</span>' if view else ""
    return f"""<div class="ml-brand">{icon("brand")}MarketLens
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


def _register(view: BriefView) -> str:
    entries, notes = [], []
    for n, source in enumerate(view.brief.sources, 1):
        host = urlsplit(source.url).hostname or ""
        date = f" · {source.published}" if source.published else ""
        origin = " · Context.dev page" if getattr(source, "scraped", False) else ""
        meta = f"<small>{escape(host)} · {escape(source.kind)}{date}{origin}</small>"
        entries.append(f"<li>{_source_link(source, source.title)}{meta}</li>")
        detail = f"<h3>{escape(source.title)}</h3>{meta}"
        if source.excerpt:
            detail += f"<p>{escape(source.excerpt)}</p>"
        notes.append(_popup(f"ref-{n}", f"Source {n}", detail + _source_link(source, "Open original source")))
    if not entries:
        return ""
    index = _popup("sources", "Source register", f"<ol>{''.join(entries)}</ol>")
    return index + "".join(notes)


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

    def _summary(self, data: Workspace | Advice) -> str:
        heading = escape(data.headline)
        if self.edition.curated:
            heading = heading.replace("depends on the offer.", "<em>depends on the offer.</em>")
        text = escape(data.summary.text)
        if self.edition.curated:
            text = re.sub(r"(\$\d+\.\d\d(?: more)?)", r"<b>\1</b>", text)
        return f'<strong class="finding-title">{heading}</strong>{text}{self.refs(data.summary.ids)}'

    def executive(self) -> str:
        w, alt = self.edition, self.other
        summaries = [f'<div class="overall">{_scenario(self._summary(w), self._summary(alt))}</div>']
        for i, (a, b) in enumerate(zip(w.advice, alt.advice, strict=True), 1):
            candidate = self.view.brief.profiles[i - 1].candidate
            if candidate.semantic_evidence:
                summary = (
                    f'<strong class="finding-title">{escape(a.headline)}</strong>{self._reason(candidate)}'
                )
            else:
                summary = _scenario(self._summary(a), self._summary(b))
            summaries.append(f'<div class="focus-{i}">{summary}</div>')
        switch = ""
        if w.curated:
            switch = f"""<div class="rates"><small>ClickUp · monthly rate</small>
                <div class="segments" role="radiogroup" aria-label="ClickUp price scenario">
                {_radio("price", 0, "Offer $9", True)}{_radio("price", 1, "Regular $12")}</div></div>"""
        return f"""<section class="executive" aria-label="Executive summary">
            <div class="story"><div class="overline">{icon("change", MINT)}Executive summary</div>
            <div aria-live="polite">{"".join(summaries)}</div></div>{switch}</section>"""

    def _product(self, i: int, name: str, plan: str) -> str:
        badge = "<b>Baseline</b>" if i == 0 else ""
        detail = f"<small>{escape(plan)} {badge}</small>" if plan or badge else ""
        if relationship := self.view.relationships.get(name):
            detail += f"<small>{escape(relationship)}</small>"
        return f"""<th scope="col" class="col-{i}">
            <button type="button" popovertarget="ml-product-{i}" aria-label="View {escape(name)} profile">
            {logo(name)}<span>{escape(name)}</span>{icon("next")}</button>{detail}</th>"""

    def _value(self, cell: Cell, key: str) -> str:
        if key == "cost":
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
        note = (
            "Annual estimates assume 12 months at the quoted US rates. Plans without explicit Gantt chart evidence are excluded."
            if w.curated
            else "Unverified fields lack comparable evidence."
        )
        return f"""<div class="matrix"><table aria-label="Side-by-side comparison">
          <thead><tr><th scope="col">{stub}</th>{headers}</tr></thead>
          <tbody>{"".join(rows)}</tbody></table></div>
          <div class="matrix-foot"><span>{note}</span>
          <span class="on-filter">Only verified matches are hidden. Evidence gaps stay visible.</span></div>"""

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
            if not self.view.brief.action:
                return ""
            action = self.view.brief
            return (
                f'<section class="advisor"><h2>Next step</h2>{escape(action.action)}'
                f"{self.refs(action.action_ids)}</section>"
            )
        choices, panels = [], []
        for i, a in enumerate(w.advice, 1):
            name = self.names[i]
            rival = f"{logo(name)}{escape(name)}"
            delta = ""
            if w.curated:
                delta = _scenario(w.rows[0].cells[i].detail, self.other.rows[0].cells[i].detail)
                delta = f"<small>{delta} a year</small>"
            option = f"<b>{rival}{icon('next', TEAL)}</b><small>{escape(a.topic)}</small>{delta}"
            choices.append(_radio("advice", i, option, i == 1))
            if name in self.view.contextual:
                candidate = self.view.brief.profiles[i - 1].candidate
                panels.append(f"""<article class="response show-{i}" aria-label="{escape(name)} market context">
                    <div class="decision">
                    <div class="overline">{icon("flag", MINT)}{escape(self.view.relationships[name])}</div>
                    <h3>Check where buyers consider {escape(name)}.</h3></div>
                    <div class="trial">{self._reason(candidate)}
                    <h4>What to verify</h4>Ask buyers which tasks overlap and whether one product
                    could cover the full workflow on its own.</div></article>""")
                continue
            panels.append(f"""<article class="response show-{i}" aria-label="{escape(name)} recommendation">
                <div class="decision">
                <div class="overline">{icon("flag", MINT)}Recommended response &nbsp; / &nbsp; {escape(name)}</div>
                <h3>{escape(a.title)}</h3></div>
                <div class="argument"><div><h4>{icon("change", TEAL)}Why teams might switch</h4>
                {self._text(a.why)}</div><div><h4>{icon("check", TEAL)}Why they might stay</h4>
                {self._text(a.stay)}</div></div>
                <div class="trial"><h4>{icon("plan", TEAL)}{escape(a.act)}</h4>{self._text(a.body)}
                <details><summary>What would change the decision?</summary>
                {self._text(a.criteria)}</details></div></article>""")
        select = ""
        if len(choices) > 1:
            select = f'<div class="challengers" role="radiogroup" aria-label="Choose a challenger">{"".join(choices)}</div>'
        return f"""<section class="advisor"><h2>How should {escape(self.names[0])} respond?</h2>
            <div class="advice-grid">{select}<div class="responses">{"".join(panels)}</div></div></section>"""

    def render(self, label: str) -> str:
        view = self.view
        count = len(view.brief.sources)
        sources = ""
        if count:
            noun = "source" if count == 1 else "sources"
            sources = f'<button type="button" class="book" popovertarget="ml-sources">{icon("book", TEAL)}{count} {noun}</button>'
        signals = " · ".join(
            escape(v) for v in (view.depth_summary, view.replay_note if view.simulated else "") if v
        )
        notes = ""
        if view.brief.discovery_notes:
            items = "".join(f"<li>{escape(note)}</li>" for note in view.brief.discovery_notes)
            if view.brief.category_refs:
                items += f"<li>Category evidence {self.refs(view.brief.category_refs)}</li>"
            if view.brief.offering_refs:
                items += f"<li>Target offering evidence {self.refs(view.brief.offering_refs)}</li>"
            if view.brief.alias_refs:
                items += f"<li>Company alias evidence {self.refs(view.brief.alias_refs)}</li>"
            notes = _popup("discovery", "Discovery notes", f"<ul>{items}</ul>")
            signals += (
                '<button type="button" class="book" popovertarget="ml-discovery">Discovery notes</button>'
            )
        if view.notes:
            items = "".join(f"<li>{escape(note)}</li>" for note in view.notes)
            notes += _popup("notes", "Evidence gaps and research notes", f"<ul>{items}</ul>")
            count_label = "research note" if len(view.notes) == 1 else "research notes"
            signals += (
                f'<button type="button" class="note-link" popovertarget="ml-notes">'
                f"{icon('alert', WARNING)}{len(view.notes)} {count_label}</button>"
            )
        status = f'<div class="signals">{signals}</div>' if signals else ""
        context = f'<div class="signals">{escape(view.context_note)}</div>' if view.context_note else ""
        title = escape(self.names[0]) + (" vs. competitors" if view.brief.profiles else " research")
        scope = " ".join(filter(None, (escape(self.edition.scope), sources)))
        scope_line = f'<div class="scope">{scope}</div>' if scope else ""
        profiles = "".join(self._profile(i, name) for i, name in enumerate(self.names))
        return f"""<div class="workspace {"curated" if self.edition.curated else "reported"}">
            <div class="compact-date">{escape(label)} · {view.brief.as_of:%d %b %Y}</div>
            <div class="workspace-heading"><div><h1>{title}</h1>{scope_line}</div>
            <div class="filters">{sources}{_controls(self.names)}</div></div>{status}
            {self.executive()}<div class="signals" aria-label="Evidence coverage">
            <strong>Evidence coverage</strong> · {escape(view.coverage)}</div>
            {context}{self.matrix()}{self.advisor()}{profiles}{notes}{_register(view)}</div>"""
