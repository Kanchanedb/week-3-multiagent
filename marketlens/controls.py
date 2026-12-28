"""Research inputs and explicit run actions for the MarketLens workspace."""

from collections.abc import Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from queue import SimpleQueue
from time import monotonic, sleep
from typing import Literal

import streamlit as st
from pydantic import ValidationError

from . import workflow
from .billing import build_policy, missing_rates
from .comparison import current_comparison
from .eval_store import briefing_id
from .models import (
    CONTEXT_SCRAPE_LIMIT,
    DEEP_TOOL_LIMIT,
    DEEP_TURN_LIMIT,
    DEPTHS,
    SEARCH_LIMITS,
    Briefing,
    Depth,
    RequestedMode,
    ResearchRequest,
    RunPolicy,
    model_limit,
)
from .providers import (
    DEFAULT_ROUTER,
    ROUTER_RATES,
    SEARCH_LABELS,
    ModelRoute,
    SearchProvider,
    configured,
    configured_search,
)
from .report import AUTO_REPLAY_NOTE, MODES, REPLAY_NOTE
from .research_scope import draft_key, scope_inputs
from .runtime import EvidenceCache, RunControl
from .search import company_label
from .trajectory import Trajectory
from .usage_display import live_usage

REUSE_MINUTES = 10
Replay = Literal["auto", "deepagents"]


@dataclass(frozen=True)
class Submission:
    """Only a deliberate form submission creates a live request."""

    request: ResearchRequest
    mode: RequestedMode
    refresh: bool
    news_only: bool = False
    policy: RunPolicy = field(default_factory=RunPolicy)
    archive_trace: bool = False


@dataclass(frozen=True)
class FailedResearch:
    """Keep a safe explanation visible across reruns without retaining an exception or retrying."""

    company: str
    reason: str
    attempts: str
    trace: dict | None = field(default=None, repr=False)
    choices: tuple[tuple[str, str], ...] = ()


def select_company(company: str, category: str) -> None:
    """Prepare the editable draft without submitting it or changing any permissions."""
    failure = st.session_state.get("failed_research")
    if not failure or failure.company != company or st.session_state.get("live_job"):
        return
    if category not in {topic for _, topic in failure.choices}:
        return
    st.session_state[draft_key("company")] = company
    st.session_state[draft_key("industry")] = category


def initialize() -> None:
    if "briefing" not in st.session_state:
        _show(workflow.load_sample())
    elif not hasattr(st.session_state.briefing, "comparison_notes") or any(
        not hasattr(p.candidate, "semantic_evidence")
        for p in [st.session_state.briefing.baseline, *st.session_state.briefing.profiles]
        if p
    ):
        # Streamlit can preserve a report object across a code reload.
        # Preserve the displayed snapshot but rerun discovery on the next submission.
        st.session_state.briefing = Briefing.model_validate(st.session_state.briefing.model_dump())
        st.session_state.pop("recent_live", None)


def _scope(request: ResearchRequest) -> dict[str, object]:
    """Keep all research settings in the key, ignoring case and extra spaces."""
    return {
        field: " ".join(value.casefold().split()) if isinstance(value, str) else value
        for field, value in request.model_dump().items()
    }


def _recent_live() -> Briefing | None:
    """One completed live report per session. Hits never extend its lifetime."""
    cached = st.session_state.get("recent_live")
    if cached is None:
        return None
    expires, brief = cached
    # A rerun can inherit a baseline-only result from an earlier app version.
    if (
        monotonic() >= expires
        or brief.as_of != date.today()
        or not brief.profiles
        or any(not hasattr(p.candidate, "semantic_evidence") for p in brief.profiles)
        or not brief.usage
        or brief.usage.partial
        or brief.usage.simulated
    ):
        del st.session_state.recent_live
        return None
    return brief


def restore_briefing() -> None:
    st.session_state.pop("failed_research", None)


def _show(
    brief: Briefing, *, snapshot: bool = False, reused: bool = False, trace: dict | None = None
) -> None:
    restore_briefing()
    st.session_state.briefing = brief
    st.session_state.displayed_trace = trace
    st.session_state.snapshot = snapshot
    st.session_state.reused = reused


def _matches(brief: Briefing, request: ResearchRequest, mode: RequestedMode) -> bool:
    """An Auto result may have executed at the same depth as a different manual request."""
    requested = brief.routing.requested if brief.routing else brief.mode
    return requested == mode and _scope(brief.request) == _scope(request)


def _maximum_depth(mode: RequestedMode) -> Depth:
    if mode != "auto":
        return mode
    # Keep a zero-model preference when switching through manual modes.
    previous = st.session_state.get("last_auto_depth", ResearchRequest().max_depth)
    maximum = st.selectbox(
        "Maximum allowed depth",
        list(DEPTHS),
        format_func=DEPTHS.__getitem__,
        index=list(DEPTHS).index(previous),
        key="auto_depth",
        help="Auto may finish at a lower depth. To start with Deep Research, select it under Research depth. "
        "Quick Scan keeps Auto at zero model calls. Higher levels permit paid model requests. "
        "Choosing the depth itself uses no model calls.",
    )
    st.session_state.last_auto_depth = maximum
    return maximum


def _model_controls(ceiling: Depth, settings: Mapping[str, str | None] | None) -> ModelRoute | None:
    if ceiling == "tavily":
        return None
    if settings is not None:
        try:
            default = configured(settings)
            direct = default if not default.router else None
            st.session_state.model_defaults = (default, direct)
        except ValueError:
            st.session_state.model_defaults = (None, None)
    default, direct = st.session_state.get("model_defaults", (ModelRoute(), ModelRoute()))
    if not default:
        st.error("Check LLM_PROVIDER and model names in .env, or choose Quick Scan.")
        return None
    first, second = st.columns(2, wrap=False)
    labels = {"openrouter": "OpenRouter", "openai": "OpenAI"}
    provider = first.selectbox(
        "AI provider",
        list(labels),
        format_func=labels.__getitem__,
        index=list(labels).index(default.provider),
        key="provider_" + default.provider,
        help="Choose the account that receives model requests. Search is billed separately.",
    )
    if provider == "openrouter":
        model = second.selectbox(
            "AI model",
            list(ROUTER_RATES),
            index=list(ROUTER_RATES).index(default.model if default.router else DEFAULT_ROUTER),
            format_func=lambda m: "GPT-4.1 Mini" if m == DEFAULT_ROUTER else "GPT-4.1 Nano",
            key="router_model_" + default.provider,
        )
        return ModelRoute(provider="openrouter", model=model)
    if direct is None and settings is not None:
        try:
            direct = configured(settings, "openai")
            st.session_state.model_defaults = (default, direct)
        except ValueError:
            st.error("Check OPENAI_MODEL or select OpenRouter.")
            return None
    if direct:
        second.text(direct.model)
    return direct


def _search_provider(settings: Mapping[str, str | None] | None) -> SearchProvider | None:
    """Keep the selected provider independent of research depth and model choice."""
    if settings is not None:
        try:
            st.session_state.search_default = configured_search(settings)
        except ValueError:
            st.session_state.search_default = None
    default = st.session_state.get("search_default", "tavily")
    if not default:
        st.error("Set SEARCH_PROVIDER to context, exa or tavily in .env.")
        return None
    return st.selectbox(
        "Search provider",
        list(SEARCH_LABELS),
        format_func=SEARCH_LABELS.__getitem__,
        index=list(SEARCH_LABELS).index(default),
        key="search_provider_" + default,
        help="All agents use this provider for web searches. Set CONTEXT_DEV_API_KEY, EXA_API_KEY "
        "or TAVILY_API_KEY in .env for the selected provider.",
    )


def _search_limit(ceiling: Depth, provider: SearchProvider) -> int:
    """Preserve each depth's cap across mode changes, independently of the draft."""
    maximum = SEARCH_LIMITS[ceiling]
    limits = st.session_state.setdefault("search_limits", {})
    unit = "requests" if provider == "context" else "searches"
    limit = st.slider(
        f"Maximum {SEARCH_LABELS[provider]} {unit}",
        min_value=3,
        max_value=maximum,
        value=limits.get(ceiling, maximum),
        key=f"search_limit_{ceiling}",
        help=(
            "Searches, follow-up and any page scrapes share this request limit."
            if provider == "context"
            else "This total includes discovery, product research and any follow-up. "
            "Lower limits can leave gaps in the comparison."
        ),
    )
    limits[ceiling] = limit
    return limit


def _budget_notice(
    mode: RequestedMode,
    ceiling: Depth,
    search_limit: int,
    provider: SearchProvider,
    route: ModelRoute | None,
    *,
    context_scrape: bool = False,
) -> str:
    notice = "Live runs may incur charges. "
    if provider == "context":
        if context_scrape:
            notice += (
                "Context.dev receives only search terms and approved public result URLs. "
                f"Searches, follow-up and up to {CONTEXT_SCRAPE_LIMIT} page scrapes share a limit of "
                f"{search_limit} requests"
            )
        else:
            notice += (
                f"Page scraping is off. Context.dev receives only search terms for up to {search_limit} "
                "searches including optional follow-up"
            )
    else:
        searches = "basic searches" if provider == "tavily" else "searches"
        notice += (
            f"{SEARCH_LABELS[provider]} receives search terms for up to {search_limit} {searches} "
            "including optional follow-up"
        )
    notice += f" ({DEPTHS[ceiling]} maximum {SEARCH_LIMITS[ceiling]}). "
    limit = model_limit(mode, ceiling)
    if not limit:
        return notice + (
            "Quick Scan prioritizes product evidence over pricing and news when searches are limited. "
            "0 model calls. No data goes to OpenAI or OpenRouter."
        )
    recipient = "OpenRouter and its upstream model provider" if route and route.router else "OpenAI"
    if mode == "auto":
        notice += f"Auto can escalate to {DEPTHS[ceiling]}. "
        if ceiling == "deepagents":
            notice += (
                "If no competitors are verified and enough budget remains, Auto can use Deep Research "
                "to retry discovery even when “Search once more for gaps” is off. "
            )
    notice += (
        f"{recipient} may receive your buyer scope and short source excerpts. "
        "Weak search results may trigger model-assisted discovery. "
        f"Up to {limit} model calls total"
    )
    if ceiling == "deepagents":
        notice += f", {DEEP_TOOL_LIMIT} tool calls and {DEEP_TURN_LIMIT} turns per agent loop"
    notice += ". After planning, at most one call within this limit may verify unresolved competitors."
    if mode == "auto" and ceiling == "openai":
        notice += " Verification may leave no model call for comparison."
    return notice


def _copy_scope() -> None:
    """Start a fresh draft. Never copy an archived run's authorization to spend."""
    if st.session_state.get("failed_research") or st.session_state.get("live_job"):
        return
    st.session_state.scope_template = st.session_state.briefing.request.model_copy(
        update={"max_depth": ResearchRequest().max_depth, "follow_up": False}
    )
    st.session_state.draft_number = st.session_state.get("draft_number", 0) + 1


def panel_key(name: str) -> str:
    """Open locally and keep the form open through scope or budget changes."""
    return f"{name}_{st.session_state.get('panel_revision', 0)}"


def _close_panel() -> None:
    # Keep the popover mounted while editing. A new key closes it after an explicit action.
    st.session_state.panel_revision = st.session_state.get("panel_revision", 0) + 1


def _submit_scope() -> None:
    """Only carry untouched copied criteria to another company by explicit choice."""
    if not st.session_state.get(draft_key("company"), "").strip():
        return
    _close_panel()
    template: ResearchRequest | None = st.session_state.get("scope_template")
    if not template or st.session_state.get(draft_key("keep_copy")):
        return
    company = " ".join(st.session_state[draft_key("company")].casefold().split())
    if not company or company == " ".join(template.company.casefold().split()):
        return

    # A submit callback sees the just-submitted values before Streamlit redraws
    # the form. Keep edits and run permissions, and show the cleaned draft on retry.
    defaults = ResearchRequest(company=template.company).model_dump()
    for name, copied in template.model_dump(exclude={"company", "max_depth", "follow_up"}).items():
        key = draft_key(name)
        if copied != defaults[name] and st.session_state.get(key) == copied:
            st.session_state[key] = None if name == "seats" else defaults[name]
    st.session_state.pop("scope_template")


def _open_billing() -> None:
    _close_panel()
    st.session_state.developer_workspace = True
    st.session_state.billing_settings = True


def _limits(
    mode: RequestedMode,
    ceiling: Depth,
    provider: SearchProvider,
    route: ModelRoute | None,
    *,
    context_scrape: bool,
) -> tuple[RunPolicy | None, bool, int]:
    """Render the current limits immediately before the paid actions."""
    with st.container(border=True, gap="xxsmall", key="research_limits"):
        overview = st.empty()
        with st.expander("Edit limits", type="compact", key="edit_limits"):
            left, right = st.columns(2, wrap=False)
            seconds = left.number_input(
                "Deadline in seconds", min_value=1, max_value=900, value=120, step=5, key="deadline_seconds"
            )
            cap = right.number_input(
                "Maximum estimated spend (USD)",
                min_value=0.0,
                max_value=10000.0,
                value=None,
                placeholder="No spending cap",
                step=0.1,
                format="%.6f",
                key="limit_usd",
            )
            st.caption(
                "Leave blank to use only the request limits. Enter 0 for cached results only. "
                "Estimates depend on account rates. Requests already sent may still be billed after stopping."
            )
            search_limit = _search_limit(ceiling, provider)
            follow_up = st.toggle(
                "Search once more for gaps",
                value=False,
                key=draft_key("follow_up"),
                help="Allow one more search per company with a material gap, within the total search limit.",
            )
            if mode == "auto" and ceiling == "deepagents":
                st.caption(
                    "Auto may retry an empty shortlist with Deep Research within these limits, even when additional product searches are off."
                )
        ai_limit = model_limit(mode, ceiling)
        unit = "requests" if provider == "context" else "searches"
        duration = f"{seconds // 60} min" if seconds % 60 == 0 else f"{seconds} sec"
        limits = f"{duration} · Up to {search_limit} {unit} · {ai_limit} AI calls"
        if follow_up and cap != 0:
            limits += " · Gap searches on"
        if cap is None:
            budget = ":orange[**No spending cap**] · Live runs may incur charges."
        elif cap == 0:
            limits = f"{duration} · 0 paid requests"
            budget = "**USD 0 · Cached results only**"
        else:
            amount = f"{cap:,.6f}".rstrip("0").rstrip(".")
            budget = f"**Estimated spending cap · USD {amount}**"
        overview.markdown(f"**Research limits** · {limits}  \n{budget}")
        try:
            policy = build_policy(
                ceiling,
                search_limit,
                provider,
                route,
                context_scrape=context_scrape,
                seconds=seconds,
                cap=cap,
            )
        except ValidationError:
            st.error("Check the deadline and spending cap. Use at most six decimal places.")
            return None, follow_up, search_limit
        if issue := missing_rates(policy, route):
            st.error(issue)
            st.button("Open billing settings", key="open_billing", on_click=_open_billing)
            return None, follow_up, search_limit
    return policy, follow_up, search_limit


def research(*, opened: bool = False, developer: bool = False) -> Submission | None:
    """Update the draft on each edit. Only a deliberate action can dispatch research."""
    with st.container(key="research_form", width=492, gap=6):
        with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
            st.markdown("**New research**", width="content")
            st.button(
                "Use this scope",
                type="tertiary",
                size="small",
                icon=":material/content_copy:",
                on_click=_copy_scope,
                disabled=bool(st.session_state.get("failed_research") or st.session_state.get("live_job")),
                help="Copy the displayed briefing’s scope. Keep your research depth and limits. "
                "“Search once more for gaps” switches off.",
            )
        scope = scope_inputs(st.session_state.get("scope_template"))
        mode = st.selectbox(
            "Research depth",
            list(MODES),
            format_func=MODES.__getitem__,
            key="research_depth",
            help="Auto chooses a depth based on the available evidence. "
            "Quick Scan uses search only. Standard Research adds model analysis. "
            "Deep Research can delegate to specialists. Choosing a depth starts no requests.",
        )
        depth_note = st.empty()
        # Read account defaults only when the live panel is opened.
        settings = workflow.dotenv_values(workflow.ROOT / ".env", interpolate=False) if opened else None
        with st.expander("Advanced research settings", key="advanced_research"):
            ceiling = _maximum_depth(mode)
            route = _model_controls(ceiling, settings)
            provider = _search_provider(settings)
            context_scrape = provider == "context" and st.checkbox(
                f"Scrape up to {CONTEXT_SCRAPE_LIMIT} relevant public pages",
                value=False,
                key=draft_key("context_scrape"),
                help="Context.dev can read approved public result URLs within the same request limit as searches.",
            )
            archive_trace = developer and st.toggle(
                "Save new traces on this computer",
                value=False,
                help="Also save a private JSON file with validated inputs, query terms and source IDs in .marketlens/traces.",
            )
            notice = st.empty()
        if provider is None:
            st.error("Check the search provider configuration in Advanced research settings.")
            return None
        account = SEARCH_LABELS[provider]
        if route:
            name = (
                ("GPT-4.1 Mini" if route.model == DEFAULT_ROUTER else "GPT-4.1 Nano")
                if route.router
                else route.model
            )
            account += f" · {route.label} · {name}"
        if mode == "auto":
            depth_note.caption(f"Up to {DEPTHS[ceiling]} based on evidence · {account}")
        else:
            depth_note.caption(
                {
                    "tavily": "Search public sources without an AI model",
                    "openai": "Interpret verified evidence with AI",
                    "deepagents": "Delegate the comparison to specialists",
                }[mode]
                + f" · {account}"
            )
        if ceiling != "tavily" and route is None:
            st.error("Check the AI provider in Advanced research settings or choose Quick Scan.")
        with st.container(key="research_footer", gap="xsmall"):
            policy, follow_up, search_limit = _limits(
                mode, ceiling, provider, route, context_scrape=context_scrape
            )
            notice.caption(
                _budget_notice(mode, ceiling, search_limit, provider, route, context_scrape=context_scrape)
            )
            blocked = policy is None or (ceiling != "tavily" and route is None)
            with st.container(horizontal=True, vertical_alignment="center", gap="small"):
                submitted = st.button(
                    "Run live research",
                    type="primary",
                    width="stretch",
                    key="run_research",
                    on_click=_submit_scope,
                    disabled=blocked,
                    help=f"Reuse matching results from the last {REUSE_MINUTES} minutes or run new research.",
                )
                news_only = st.button(
                    "Update news",
                    key="update_news",
                    type="tertiary",
                    disabled=blocked,
                    on_click=_submit_scope,
                    help="Fetch news again and reuse fresh matching searches. Model calls may still apply.",
                )
                refresh = st.button(
                    "Refresh",
                    key="refresh_research",
                    type="tertiary",
                    disabled=blocked,
                    on_click=_submit_scope,
                    help="Run the current settings again with fresh provider requests. Charges may apply.",
                )
        if not (submitted or news_only or refresh) or blocked or policy is None:
            return None
        try:
            request = ResearchRequest.model_validate({**scope, "max_depth": ceiling, "follow_up": follow_up})
        except ValidationError:
            st.error("Enter a company name to run research.")
            return None
        return Submission(request, mode, refresh, news_only, policy, archive_trace)


def _open_saved_briefing(*, snapshot: bool = False) -> None:
    """Select the report and reader before the workspace header is rendered."""
    brief = workflow.load_snapshot() if snapshot else workflow.load_sample()
    _close_panel()
    _show(brief, snapshot=snapshot)
    st.session_state.developer_workspace = False


def sample_button() -> None:
    """A deliberate way back to the starting report, independent of form submission."""
    st.button(
        "View offline sample",
        key="offline_sample",
        type="tertiary",
        on_click=_open_saved_briefing,
        help="Open the saved Asana comparison without using search or model credits.",
        disabled=bool(st.session_state.get("live_job")),
    )


def offline_runs() -> Replay | None:
    """Open saved briefings in the reader and keep replay diagnostics here."""
    with st.expander("Offline runs · Asana"):
        st.caption(
            "Saved reports open directly in the briefing. Replays show the steps here. "
            "After a replay, choose Back to briefing to read the report. No API calls."
        )
        with st.container(horizontal=True, vertical_alignment="center"):
            sample_button()
            st.button(
                "View saved Tavily run",
                key="saved_tavily",
                on_click=_open_saved_briefing,
                kwargs={"snapshot": True},
                help="Open the archived Asana briefing and its sources without running a new search.",
                disabled=bool(st.session_state.get("live_job")),
            )
            auto = st.button("Replay Auto", help=AUTO_REPLAY_NOTE)
            deep = st.button("Replay Deep Agents", help=REPLAY_NOTE)
    if auto:
        return "auto"
    if deep:
        return "deepagents"
    return None


@dataclass
class LiveJob:
    action: Submission
    control: RunControl
    future: Future[Briefing]
    updates: SimpleQueue[str]
    history: list[str] = field(default_factory=list)


def _start(action: Submission) -> LiveJob:
    if "evidence_cache" not in st.session_state:
        st.session_state.evidence_cache = EvidenceCache()
    control = RunControl(
        action.policy,
        cache=st.session_state.evidence_cache,
        refresh="all" if action.refresh else "news" if action.news_only else "expired",
    )
    messages: SimpleQueue[str] = SimpleQueue()
    worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="marketlens-live")
    try:
        future = worker.submit(
            workflow.run_research, action.request, mode=action.mode, progress=messages.put, control=control
        )
    finally:
        worker.shutdown(wait=False)
    return LiveJob(action, control, future, messages)


def _finish(job: LiveJob, status, *, developer: bool) -> Briefing:
    # Only the script thread can touch Streamlit. A rerun rejoins the same
    # Future, so pressing Stop cannot inadvertently start a second paid run.
    # Readers need the current stage and a way to stop. Only the developer
    # workspace keeps the complete step history and tool counters on screen.
    stage = status if developer else status.empty()
    for message in job.history if developer else job.history[-1:]:
        stage.text(message)
    ai_limit = model_limit(job.action.mode, job.action.request.max_depth)
    ticker = st.empty()
    stop = st.empty()
    steps = status.empty()
    if not job.future.done():
        stop.button("Stop research", key="stop_research", on_click=job.control.cancel)
    while True:
        done = job.future.done()
        while not job.updates.empty():
            message = job.updates.get_nowait()
            job.history.append(message)
            stage.text(message)
        if done:
            break
        # The bar tracks the remaining time budget. Search duration is unpredictable.
        remaining = job.control.remaining / job.control.policy.deadline_seconds
        ticker.progress(
            min(1.0, remaining), text="Time budget · " + live_usage(job.control, ai_limit=ai_limit)
        )
        if developer and (progress := job.control.trajectory.progress()):
            steps.caption(progress)
        sleep(0.15)
    stop.empty()
    ticker.empty()
    steps.empty()
    st.session_state.pop("live_job", None)
    return job.future.result()


def _completed_trace(trace: Trajectory | None, brief: Briefing | None, archive: bool) -> dict | None:
    if trace is None:
        return None
    snapshot = trace.snapshot()
    if snapshot["status"] == "running":
        return None
    if brief:
        snapshot["briefing_id"] = briefing_id(current_comparison(brief))
    if archive:
        from .trace_store import TraceStoreError, save_trace

        try:
            save_trace(snapshot)
        except TraceStoreError:
            st.warning(
                "Could not save the local trajectory. "
                "Download it from Developer workspace → Evaluations → Agent evals."
            )
    return snapshot


def run(action: Submission | Replay | None, *, developer: bool = False) -> None:
    """Render progress in the main workspace after the initiating popover closes."""
    job: LiveJob | None = st.session_state.get("live_job")
    if job is not None:
        if isinstance(action, Submission):
            st.warning(
                "Your new search did not start because another search was running. "
                "Your draft is saved. Open New research and submit it once the current search ends."
            )
        action = job.action
    if action is None:
        return
    st.session_state.reused = False
    if isinstance(action, Submission):
        recent = _recent_live()
        if (
            recent
            and not action.refresh
            and not action.news_only
            and action.policy == st.session_state.get("recent_policy")
            and _matches(recent, action.request, action.mode)
        ):
            _show(recent, reused=True, trace=st.session_state.get("recent_trace"))
            return
        # A failed refresh must not silently restore the report it tried to replace.
        st.session_state.pop("recent_live", None)
        task = "Research"
    else:
        task = "Auto replay" if action == "auto" else "Deep Agents replay"
    progress_slot = st.empty()
    status = progress_slot.status(f"{task} in progress", expanded=True)
    trace = None
    try:
        if isinstance(action, Submission):
            if job is None:
                job = _start(action)
                st.session_state.live_job = job
            trace = job.control.trajectory
            result = _finish(job, status, developer=developer)
            if _scope(result.request) != _scope(action.request):
                raise workflow.ResearchError("The returned briefing did not match the submitted research.")
        else:
            if action == "auto":
                from .replay import run_auto_demo as runner
            else:
                from .replay import run_demo as runner
            with Trajectory() as trace:
                result = runner(progress=status.text)
            if not result.usage or not result.usage.simulated:
                raise workflow.ResearchError("The replay is missing its simulation label.")
    except Exception as exc:
        if developer:
            status.update(label=f"{task} stopped", state="error")
        else:
            progress_slot.empty()
        if isinstance(action, Submission):
            st.session_state.failed_research = FailedResearch(
                company=company_label(action.request.company),
                trace=_completed_trace(trace, None, action.archive_trace),
                reason=str(exc)
                if isinstance(exc, workflow.ResearchError)
                else "Check the local API configuration and provider availability.",
                attempts=job.control.attempted() if job else "",
                choices=exc.choices if isinstance(exc, workflow.ResearchError) else (),
            )
        else:
            st.error("Replay failed. Check the local example files and Deep Agents installation.")
        return
    snapshot = _completed_trace(trace, result, isinstance(action, Submission) and action.archive_trace)
    _show(result, trace=snapshot)
    usage = result.usage
    decision = ""
    if isinstance(action, Submission) and action.mode == "auto" and result.routing:
        decision = f" · Auto chose {DEPTHS[result.routing.executed]} · {result.routing.reasons[0]}"
    if isinstance(action, Submission) and not result.profiles:
        # Keep the baseline and actual activity, but let the next submission retry discovery.
        if not developer:
            progress_slot.empty()
            return
        tip = "Refine the product category" if action.request.industry else "Add a product category"
        outcome = "No competitors verified."
        if decision and result.mode == "deepagents":
            decision = " · Auto chose Deep Research"
            outcome = "No competitors verified after two discovery passes."
        status.update(
            label=f"Partial results{decision} · {outcome} {tip} in New research.",
            state="error",
            expanded=False,
        )
        return
    partial = usage and usage.partial
    if (
        isinstance(action, Submission)
        and usage
        and not usage.simulated
        and not partial
        and _matches(result, action.request, action.mode)
    ):
        st.session_state.recent_policy = action.policy
        st.session_state.recent_trace = snapshot
        ttl = REUSE_MINUTES * 60
        if usage.metrics:
            ttl = min(ttl, usage.metrics.reuse_seconds)
        st.session_state.recent_live = (monotonic() + ttl, result)
    if developer:
        outcome = "partial results" if partial else "complete"
        status.update(label=f"{task} {outcome}{decision} · View steps", state="complete", expanded=False)
    else:
        progress_slot.empty()
