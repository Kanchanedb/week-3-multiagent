"""MarketLens workspace. Only an explicit form submission can start live work."""

import re
from collections.abc import Callable
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import streamlit as st

from marketlens import controls
from marketlens.models import QUESTIONS, Briefing
from marketlens.report import PARTIAL_NOTE, BriefView, price_terms, render_markdown
from marketlens.workspace import Reader, brand

ASSETS = Path(__file__).resolve().parent / "marketlens"
LABELS = {
    "sample": "Curated · Offline sample · No API usage",
    "tavily": "Tavily · Source excerpts",
    "openai": "Tavily + OpenAI mode",
    "deepagents": "Deep Agents · Tavily + OpenAI",
}


def cost_chart(view: BriefView, cites: Callable[[list[str]], str]) -> None:
    """Compare cited annual totals only when they appear in the briefing."""
    brief = view.brief
    seats = brief.request.seats
    unit = f"{seats:,} seats" if seats else "the team"
    costs = view.costs()
    base = next((cost for cost in costs if cost.name == brief.request.company), None)
    maximum = max((c.usd for c in costs), default=0)
    if not base or not maximum:
        return
    marker = base.usd / maximum * 100
    rows = []
    for cost in costs:
        diff = round(cost.usd - base.usd, 2)
        delta = ("−" if diff < 0 else "+") + f"${abs(diff):,.2f}"
        rows.append(f"""
          <div class="cost{" base" if cost is base else ""}">
            <span>{escape(cost.name)} {cites([cost.source_id])}</span>
            <div class="track" aria-hidden="true">
              <div class="bar" style="width:{cost.usd / maximum * 100:.3f}%"></div>
              <div class="mark" style="left:{marker:.3f}%"></div>
            </div>
            <span class="amount">${cost.usd:,.2f}</span>
            <span class="delta">{"Baseline" if cost is base else delta}</span>
          </div>""")
    st.html(f"""
      <div class="ml"><figure>
        <figcaption><span class="tag">Annual cost for {unit} · USD · Derived</span>
        <span class="meta">Difference from {escape(base.name)}</span></figcaption>
        {"".join(rows)}
      </figure></div>""")


def details(view: BriefView) -> None:
    """Keep the original report, its assumptions and provenance together."""
    brief = view.brief
    req = brief.request

    def link(source, label):
        return (
            f'<a href="{escape(source.url)}" title="{escape(source.title)}" '
            f'target="_blank" rel="noopener noreferrer">{escape(label)}</a>'
        )

    def cites(ids):
        links = [link(view.sources[i], f"[{view.index[i]}]") for i in dict.fromkeys(ids) if i in view.sources]
        return "<sup>" + " ".join(links) + "</sup>" if links else ""

    missing = '<span class="meta">Unverified</span>'

    def finding(item):
        if not item or not (refs := cites(item.source_ids)):
            return missing
        return f'<div class="finding">{escape(item.text)} {refs}</div>'

    def section(number, label):
        return (
            f'<div class="section"><span class="tag">0{number} · {label}</span>'
            f"<h2>{QUESTIONS[number - 1]}</h2></div>"
        )

    def entry(name, detail, note=""):
        note = f'<span class="meta">{escape(note)}</span>' if note else ""
        return f'<div class="entry"><div><strong>{escape(name)}</strong>{note}</div><div>{detail}</div></div>'

    st.html('<div class="workspace"><h2>Research details</h2></div>')
    if route_rows := view.route_details():
        with st.expander("Research decision and remaining gaps"):
            explanation = "".join(
                entry(label, f"{escape(value)} {cites(ids)}") for label, value, ids in route_rows
            )
            st.html(f'<div class="ml">{explanation}</div>')

    if brief.usage:
        usage = brief.usage
        activity = f"{view.activity} · {usage.searches} searches"
        if usage.model_limit or view.auto:
            activity += f" · {usage.model_calls} model calls"
        with st.expander(activity):
            counts = "".join(
                f'<tr><th scope="row">{name}</th><td>{used}</td><td>{limit}</td></tr>'
                for name, used, limit in view.usage_rows()
            )
            metrics = "".join(entry(label, escape(text)) for label, text in view.metrics_rows())
            assignments = ""
            if roles := view.assignments():
                assignments = (
                    f"<h3>Specialist assignments</h3>{escape(roles)}"
                    f'<div class="meta">Research notes recorded — {usage.notes}.</div>'
                )
            st.html(f"""
              <div class="ml">
                <table aria-label="{view.activity}" style="table-layout:auto">
                  <thead><tr><th style="width:60%">Request type</th><th>{view.count_label}</th><th>{view.limit_label}</th></tr></thead>
                  <tbody>{counts}</tbody>
                </table>
                {metrics}
                {assignments}
              </div>""")

    if view.notes:
        with st.expander("Evidence gaps and research notes"):
            for note in view.notes:
                st.text(note)

    landscape = []
    switches = []
    for rank, rival in enumerate(brief.profiles, start=1):
        c = rival.candidate
        landscape.append(
            entry(
                f"{rank}. {c.name}",
                f"{escape(c.reason)} {cites(c.source_ids)}",
                f"{c.confidence.title()} confidence" if c.confidence != "unrated" else "Confidence unrated",
            )
        )
        switches.append(
            f'<tr><th scope="row">{escape(c.name)}</th>'
            f'<td data-label="Potential advantage">{finding(rival.advantage)}</td>'
            f'<td data-label="Limitation">{finding(rival.limitation)}</td></tr>'
        )
    with st.expander("Competitive landscape and ranking"):
        st.html(f"""<div class="ml">{section(1, "Competitive landscape")}
            <p><b>{escape(brief.headline)}</b> {escape(brief.summary)} {cites(brief.summary_ids)}</p>
            {"".join(landscape)}</div>""")
    if not landscape:
        st.info("No candidates had enough evidence. Try a more specific company or category.")

    rows, terms, news = [], [], []
    for name, p in view.products:
        baseline = name == req.company
        badge = '<span class="meta primary">Unranked baseline</span>' if baseline else ""
        features = "".join(finding(c) for c in p.features) if p else ""
        positioning = finding(p and p.positioning)
        if p and p.analyst_fit:
            positioning += "<strong>Analyst interpretation</strong>" + finding(p.analyst_fit)
        rows.append(
            f'<tr><th scope="row">{escape(name)}{badge}</th>'
            f'<td data-label="Pricing">{finding(p and p.pricing)}</td>'
            f'<td data-label="Features">{features or missing}</td>'
            f'<td data-label="Positioning">{positioning}</td></tr>'
        )
        fields = price_terms(p)
        details = " · ".join(f"<b>{k}</b> {escape(v or 'Unverified')}" for k, v in fields)
        refs = cites(p.pricing.source_ids) if fields and p and p.pricing else ""
        parity = escape(p.comparability) if p and p.comparability else "Parity unverified."
        terms.append(
            entry(
                name, f'<div class="terms">{details or missing} {refs}</div><div class="meta">{parity}</div>'
            )
        )
        updates = "".join(
            f'<div class="finding"><time>{dates}</time> — {escape(text)} {cites(ids)}</div>'
            for dates, text, ids in view.updates(p)
        )
        news.append(entry(name, updates or '<span class="meta">No verified update in this window.</span>'))

    with st.expander("Original comparison, plan terms and switching considerations"):
        st.html(
            f'<div class="ml">{section(2, "Product comparison")}<div class="meta">Reported facts and vendor positioning · Missing terms are marked unverified.</div></div>'
        )
        cost_chart(view, cites)
        st.html(f"""
          <div class="ml">
            <div class="compare"><table aria-label="Competitor comparison">
              <thead><tr><th>Product</th><th>Pricing</th><th>Core features</th>
              <th>Positioning</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
            <h3>Terms and comparability</h3>{"".join(terms)}
          </div>""")
        if switches:
            st.html(f"""
              <div class="ml">
                <h3>Switching from {escape(req.company)} · Inferences</h3>
                <div class="compare"><table aria-label="Reasons to switch">
                  <thead><tr><th>Competitor</th><th>Potential advantage</th>
                  <th>Limitation</th></tr></thead><tbody>{"".join(switches)}</tbody></table></div>
              </div>""")

    with st.expander(f"News from the last {req.news_days} days and strategic implications"):
        decisions = []
        for label, text, ids in view.decisions:
            style = "next" if label == "Recommended action" else ""
            decisions.append(
                f'<h3>{label}</h3><div class="{style}">{escape(text) or missing} {cites(ids)}</div>'
            )
        st.html(f"""
          <div class="ml">
            {section(3, "Market signals and next steps")}
            <h3>News · {req.news_days} days through {brief.as_of}</h3>{"".join(news)}
            {"".join(decisions)}
          </div>""")
    with st.expander("Methods and assumptions"):
        notes = "".join(f"<li>{escape(a)}</li>" for a in brief.assumptions)
        st.html(f'<div class="ml">{escape(view.method)}<ul>{notes}</ul></div>')
    if brief.sources:
        with st.expander(f"Source register · {len(brief.sources)}"):
            entries = []
            for s in brief.sources:
                host = escape(urlsplit(s.url).hostname or "")
                when = f" · {s.published}" if s.published else ""
                entries.append(f'<li>{link(s, s.title)}<div class="meta">{host} · {s.kind}{when}</div></li>')
            st.html('<div class="ml"><ol>' + "".join(entries) + "</ol></div>")

    else:
        st.caption("No sources were verified.")


def downloads(view: BriefView) -> None:
    brief = view.brief
    req = brief.request
    st.markdown("**Export original briefing**")
    st.caption(
        "Includes every rival and the original pricing. Display filters and scenarios stay in the workspace."
    )
    stem = re.sub(r"[^a-z0-9]+", "-", req.company.lower()).strip("-") or "research"
    mode: str = brief.mode
    if view.auto:
        mode = "auto-replay" if view.simulated else f"auto-{brief.mode}"
    elif view.simulated:
        mode = "deepagents-replay"
    filename = f"marketlens-{stem}-{mode}-{brief.as_of}"
    with st.container(width=230):
        st.download_button(
            "Download briefing",
            render_markdown(brief),
            f"{filename}.md",
            "text/markdown",
            on_click="ignore",
            width="stretch",
        )
        st.download_button(
            "Download data",
            brief.model_dump_json(indent=2),
            f"{filename}.json",
            "application/json",
            on_click="ignore",
            width="stretch",
        )


def main() -> None:
    st.set_page_config(page_title="MarketLens · Competitive Workspace", layout="wide")
    st.html(ASSETS / "workspace.css")
    st.html(ASSETS / "briefing.css")
    controls.initialize()
    with st.container(horizontal=True, vertical_alignment="center", wrap=False, key="masthead"):
        mast = st.empty()
        with st.popover("Examples", key=controls.panel_key("examples")):
            example = controls.examples()
        export_panel = st.popover("Export", icon=":material/download:", key="export_panel")
        with st.popover(
            "New research", type="primary", icon=":material/add:", key=controls.panel_key("research")
        ):
            live = controls.research()

    controls.run(live or example)
    brief: Briefing = st.session_state.briefing
    view = BriefView(brief)
    label = "Archive · Saved Tavily run · No API usage" if st.session_state.snapshot else LABELS[brief.mode]
    if view.simulated:
        label = "Simulated · " + view.replay_label
    mast.html(brand(view, label))
    with export_panel:
        downloads(view)
    if st.session_state.get("reused"):
        st.info(
            "Reused the previous matching briefing. No new API calls. Activity reflects the original run."
        )
    if brief.usage and brief.usage.partial:
        st.warning(PARTIAL_NOTE)

    st.html(Reader(view).render(label))
    with st.container(key="evidence", gap="small"):
        details(view)


main()
