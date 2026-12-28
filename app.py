"""MarketLens workspace. Live work starts only through explicit actions."""

import re
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import streamlit as st

from marketlens import controls
from marketlens.billing import render_billing
from marketlens.comparison import current_comparison
from marketlens.eval_panel import developer_review, feedback
from marketlens.models import Briefing, Source
from marketlens.report import BriefView, cited_reason, render_markdown
from marketlens.search import company_label
from marketlens.usage_display import final_usage
from marketlens.workspace import Reader, brand

ASSETS = Path(__file__).resolve().parent / "marketlens"
LABELS = {
    "sample": "Offline sample · No API usage",
    "tavily": "{search} · Source excerpts",
    "openai": "{search} + {model} mode",
    "deepagents": "Deep Agents · {search} + {model}",
}


def link(source: Source, label: str) -> str:
    return (
        f'<a href="{escape(source.url)}" title="{escape(source.title)}" '
        f'target="_blank" rel="noopener noreferrer">{escape(label)}</a>'
    )


def cites(view: BriefView, ids: list[str]) -> str:
    links = [link(view.sources[i], f"[{view.index[i]}]") for i in dict.fromkeys(ids) if i in view.sources]
    return "<sup>" + " ".join(links) + "</sup>" if links else ""


def entry(name: str, detail: str, note: str = "") -> str:
    extra = f'<span class="meta">{escape(note)}</span>' if note else ""
    return f'<div class="entry"><div><strong>{escape(name)}</strong>{extra}</div><div>{detail}</div></div>'


def scope_evidence(view: BriefView) -> None:
    """Keep the cited basis for a category and company identity available to readers."""
    brief = view.brief
    if brief.category_refs:
        st.html(
            f'<div class="ml">Category evidence · {escape(brief.inferred_category)} '
            f"{cites(view, brief.category_refs)}</div>"
        )
    if brief.offering_refs:
        st.html(f'<div class="ml">Target offering evidence {cites(view, brief.offering_refs)}</div>')
    if brief.alias_refs:
        st.html(f'<div class="ml">Company alias evidence {cites(view, brief.alias_refs)}</div>')
    if view.official_sites:
        sites = "".join(
            entry(name, f"{escape(domain)} {cites(view, ids)}")
            for name, (domain, ids) in view.official_sites.items()
        )
        st.html(f'<div class="ml"><h3>Official sites</h3>{sites}</div>')


def diagnostics(view: BriefView) -> None:
    brief = view.brief
    st.html(f'<div class="workspace"><h2>{escape(brief.request.company)} · {brief.as_of:%d %b %Y}</h2></div>')
    if view.scope:
        st.text(" · ".join(view.scope))
    if view.simulated:
        st.html(f'<div class="ml">{escape(view.replay_note)}</div>')
    developer_review(view, st.session_state.get("displayed_trace"))

    route_rows = view.route_details()
    has_discovery = (
        brief.discovery_notes
        or view.official_sites
        or brief.category_refs
        or brief.offering_refs
        or brief.alias_refs
    )
    if route_rows or brief.usage or has_discovery or view.notes:
        st.subheader("Run details", anchor=False)
    if route_rows:
        with st.expander("Research decision and remaining gaps"):
            st.html(f'<div class="ml">{escape(view.depth_summary)}</div>')
            explanation = "".join(
                entry(label, f"{escape(value)} {cites(view, ids)}") for label, value, ids in route_rows
            )
            st.html(f'<div class="ml">{explanation}</div>')

    if brief.usage:
        usage = brief.usage
        reads = getattr(usage.metrics, "context_scrapes", 0)
        activity = f"{view.activity} · {usage.searches - reads} searches"
        if reads:
            activity += f" · {reads} page read{'s' if reads != 1 else ''}"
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

    if brief.comparison_notes:
        st.subheader("What the evidence supports", anchor=False)
        for finding in brief.comparison_notes:
            st.html(f'<div class="ml">{escape(finding.text)} {cites(view, finding.source_ids)}</div>')
    if has_discovery:
        with st.expander("Discovery notes", expanded=not brief.profiles):
            for note in brief.discovery_notes:
                st.text(note)
            scope_evidence(view)
    if view.notes:
        with st.expander("Evidence gaps and research notes"):
            for note in view.notes:
                st.text(note)


def shortlist_guidance(view: BriefView) -> None:
    if view.brief.profiles:
        return
    if view.brief.category_refs:
        hint = (
            "Check the inferred category against its sources in Methods and assumptions. "
            "If it misses your use case, enter a more specific category in New research."
        )
    elif view.brief.request.industry:
        hint = "In New research, narrow the product category to the task buyers need to complete."
    else:
        hint = "Check the company name and add a product category or market in New research."
    message = f"No candidates had enough evidence for a shortlist. {hint}"
    if view.brief.usage and view.brief.usage.partial:
        st.warning(f"Partial results. {message}")
    else:
        st.info(message)


def supporting_evidence(view: BriefView) -> None:
    """Explain the shortlist, date window, method and sources in reading order."""
    brief = view.brief
    req = brief.request
    st.html('<div class="workspace"><h2>Supporting evidence</h2></div>')
    with st.expander("Competitive landscape and ranking"):
        if brief.profiles:
            st.caption(
                "The target is the unranked baseline. Confidence describes the evidence for buyer overlap."
            )
        else:
            st.caption("No competitors met the evidence threshold for this scope.")
        landscape = []
        for rank, rival in enumerate(brief.profiles, start=1):
            c = rival.candidate
            confidence = (
                f"{c.confidence.title()} confidence" if c.confidence != "unrated" else "Confidence unrated"
            )
            relationship = view.relationships.get(c.name)
            landscape.append(
                entry(
                    f"{rank}. {c.name}",
                    cited_reason(c, req.company, lambda text, ids: escape(text) + cites(view, ids)),
                    f"{relationship} · {confidence}" if relationship else confidence,
                )
            )
        if landscape:
            st.html(f'<div class="ml">{"".join(landscape)}</div>')

    with st.expander(f"News from the last {req.news_days} days"):
        st.caption(
            f"Published through {brief.as_of:%d %b %Y}. A missing update means we could not verify one in this period."
        )
        news = []
        for name, profile in view.products:
            updates = "".join(
                f'<div class="finding"><time>{dates}</time> — {escape(text)} {cites(view, ids)}</div>'
                for dates, text, ids in view.updates(profile)
            )
            news.append(
                entry(name, updates or '<span class="meta">No verified update in this window.</span>')
            )
        st.html(f'<div class="ml">{"".join(news)}</div>')

    with st.expander("Methods and assumptions"):
        notes = "".join(f"<li>{escape(a)}</li>" for a in brief.assumptions)
        st.html(f'<div class="ml">{escape(view.method)}<ul>{notes}</ul></div>')
        scope_evidence(view)
        if brief.routing and brief.routing.gaps:
            st.markdown("**What still needs verification**")
            for gap in brief.routing.gaps:
                st.text(gap)
        for name, _ in view.products:
            ids = list(view.disputed.get(name.casefold(), ()))
            if len(ids) >= 2:
                st.html(
                    f'<div class="ml">{entry(f"Conflicting offers · {name}", "Price withheld pending verification." + cites(view, ids))}</div>'
                )

    with st.expander(f"Source register · {len(brief.sources)}"):
        if brief.sources:
            entries = []
            for s in brief.sources:
                host = escape(urlsplit(s.url).hostname or "")
                when = f" · {s.published}" if s.published else ""
                origin = " · Context.dev page" if getattr(s, "scraped", False) else ""
                excerpt = (
                    f"<details><summary>Saved excerpt</summary>{escape(s.excerpt)}</details>"
                    if s.excerpt
                    else ""
                )
                entries.append(
                    f'<li>{link(s, s.title)}<div class="meta">{host} · {s.kind}{when}{origin}</div>{excerpt}</li>'
                )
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
    if view.search_label in ("Exa", "Context.dev"):
        # The historical Quick Scan mode ID is "tavily" for all search providers.
        prefix = "exa" if view.search_label == "Exa" else "context"
        mode = {
            "tavily": prefix,
            "openai": f"{prefix}-{view.provider_label.lower()}",
            "deepagents": f"{prefix}-deepagents",
        }.get(mode, mode)
    if view.auto:
        mode = "auto-replay" if view.simulated else f"auto-{mode}"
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


def stopped(failure: controls.FailedResearch, *, developer: bool) -> None:
    title = f"No briefing for {failure.company}" if failure.company else "No briefing available"
    st.html(f'<div class="workspace"><h1>{escape(title)}</h1></div>')
    if choices := getattr(failure, "choices", ()):
        st.text(failure.reason)
        for domain, category in choices:
            st.button(
                f"Use {domain} · {category}",
                on_click=controls.select_company,
                args=(failure.company, category),
            )
        if st.session_state.get(controls.draft_key("industry")) in {category for _, category in choices}:
            st.info("Category selected. Review the editable scope in New research before running it.")
    else:
        st.error(failure.reason)
    if failure.attempts:
        st.caption(failure.attempts)
    st.markdown("Open **New research** to review your settings and try again.")
    if developer and (trace := getattr(failure, "trace", None)):
        developer_review(None, trace)
    st.button("Show previous briefing", on_click=controls.restore_briefing)


def switch_workspace() -> None:
    st.session_state.developer_workspace = not st.session_state.developer_workspace


def main() -> None:
    st.set_page_config(page_title="MarketLens · Competitive Workspace", layout="wide")
    st.html(ASSETS / "workspace.css")
    st.html(ASSETS / "briefing.css")
    controls.initialize()
    developer = st.session_state.setdefault("developer_workspace", False)
    with st.container(
        horizontal=True, horizontal_alignment="right", vertical_alignment="center", key="masthead"
    ):
        mast = st.empty()
        export_slot = st.empty()
        with st.container(
            horizontal=True, vertical_alignment="center", width="content", key="workspace_actions"
        ):
            st.button(
                "Back to briefing" if developer else "Developer workspace",
                icon=":material/arrow_back:" if developer else ":material/code:",
                key="switch_workspace",
                on_click=switch_workspace,
            )
            panel = st.popover(
                "New research",
                type="primary",
                icon=":material/add:",
                key=controls.panel_key("research"),
                on_change="rerun",
            )

    with panel:
        live = controls.research(opened=bool(panel.open), developer=developer)
        sample_slot = st.empty()
    example = None
    if developer:
        st.title("Developer workspace", anchor=False)
        example = controls.offline_runs()
        render_billing()

    # Replace the previous report and its downloads before waiting on the worker.
    activity = st.empty()
    output = st.empty()
    job = st.session_state.get("live_job")
    active = job.action if job else live
    if active:
        company = company_label(active.request.company)
        mast.html(brand(None, f"Researching {company}" if company else "Research in progress"))
    if active or example:
        with activity.container():
            controls.run(live or example, developer=developer)
    if not developer and (
        st.session_state.get("failed_research") or st.session_state.briefing.mode != "sample"
    ):
        with sample_slot.container():
            controls.sample_button()
    if failure := st.session_state.get("failed_research"):
        mast.html(brand(None, "Research stopped"))
        with output.container():
            stopped(failure, developer=developer)
        return
    brief: Briefing = current_comparison(st.session_state.briefing)
    view = BriefView(brief)
    label = (
        "Archive · Saved Tavily run · No API usage"
        if st.session_state.snapshot
        else LABELS[brief.mode].format(search=view.search_label, model=view.provider_label)
    )
    if view.simulated:
        label = "Simulated · " + view.replay_label
    mast.html(brand(view, label))
    with export_slot.popover("Export", icon=":material/download:", key="export_panel"):
        downloads(view)
    with output.container():
        show_report(view, label, developer=developer)


def show_report(view: BriefView, label: str, *, developer: bool) -> None:
    brief = view.brief
    if st.session_state.get("reused"):
        st.info("Reused the previous matching briefing. No new API calls.")
    if brief.usage and brief.usage.partial and (developer or brief.profiles):
        st.warning(
            "Partial results. Check unverified findings and review Methods and assumptions before deciding."
            if not developer
            else "Partial results. Check the run and evidence gaps below."
        )

    if developer:
        diagnostics(view)
        return
    shortlist_guidance(view)
    st.html(Reader(view).render(label))
    with st.container(key="evidence", gap="small"):
        supporting_evidence(view)
    if receipt := final_usage(brief):
        origin = "Original run · " if st.session_state.get("reused") else ""
        st.caption(origin + receipt)
    st.divider()
    feedback(view)


main()
