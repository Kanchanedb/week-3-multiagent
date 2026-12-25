"""Research inputs and explicit run actions for the MarketLens workspace."""

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from queue import SimpleQueue
from time import monotonic, sleep
from typing import Literal

import streamlit as st
from pydantic import ValidationError

from . import workflow
from .models import (
    DEEP_TOOL_LIMIT,
    DEEP_TURN_LIMIT,
    DEPTHS,
    OBJECTIVES,
    Briefing,
    Depth,
    RequestedMode,
    ResearchRequest,
    RunPolicy,
    model_limit,
)
from .report import AUTO_REPLAY_NOTE, MODES, REPLAY_NOTE
from .runtime import EvidenceCache, RunControl

REUSE_MINUTES = 10
Replay = Literal["auto", "deepagents"]
_NON_BLANK = (r"\S", "Enter a value other than spaces.")


@dataclass(frozen=True)
class Submission:
    """Only a deliberate form submission creates a live request."""

    request: ResearchRequest
    mode: RequestedMode
    refresh: bool
    news_only: bool = False
    policy: RunPolicy = field(default_factory=RunPolicy)


def initialize() -> None:
    if "briefing" not in st.session_state:
        _show(workflow.load_sample())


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
    if monotonic() >= expires or brief.as_of != date.today():
        del st.session_state.recent_live
        return None
    return brief


def _show(brief: Briefing, *, snapshot: bool = False, reused: bool = False) -> None:
    st.session_state.briefing = brief
    st.session_state.snapshot = snapshot
    st.session_state.reused = reused


def _matches(brief: Briefing, request: ResearchRequest, mode: RequestedMode) -> bool:
    """An Auto result may have executed at the same depth as a different manual request."""
    requested = brief.routing.requested if brief.routing else brief.mode
    return requested == mode and _scope(brief.request) == _scope(request)


def _depth_controls() -> tuple[RequestedMode, Depth]:
    """Keep spending controls outside the form so the disclosure updates before submission."""
    first, second = st.columns(2, wrap=False)
    mode = first.selectbox(
        "Research mode",
        list(MODES),
        format_func=MODES.__getitem__,
        help="Auto chooses a depth from the objective and verified evidence. Manual modes pin one path. "
        "Quick Scan selects sources locally. Standard Research uses OpenAI for interpretation. "
        "Deep Research uses Deep Agents to delegate discovery, research and comparison, with "
        f"up to {DEEP_TURN_LIMIT} model turns per agent loop. Every path checks citations and dates.",
    )
    if mode != "auto":
        second.caption("Manual mode stays at the selected depth.")
        return mode, mode
    # Keep a zero-model preference when switching through manual modes.
    previous = st.session_state.get("last_auto_depth", ResearchRequest().max_depth)
    maximum = second.selectbox(
        "Maximum depth",
        list(DEPTHS),
        format_func=DEPTHS.__getitem__,
        index=list(DEPTHS).index(previous),
        key="auto_depth",
        help="Quick Scan keeps Auto at zero model calls. Higher levels permit paid OpenAI requests "
        "only when they could improve the brief. Routing itself uses no model calls.",
    )
    st.session_state.last_auto_depth = maximum
    return mode, maximum


def _budget_notice(mode: RequestedMode, ceiling: Depth) -> str:
    notice = (
        "Live runs use credits. Tavily receives search terms for up to "
        "14 basic searches, or 18 with follow-up. "
    )
    limit = model_limit(mode, ceiling)
    if not limit:
        return notice + "0 model calls. No data goes to OpenAI."
    if mode == "auto":
        notice += f"Auto can escalate to {DEPTHS[ceiling]} and share scope and excerpts with OpenAI. "
    else:
        notice += "This mode shares scope and excerpts with OpenAI. "
    notice += f"Up to {limit} model {'call' if limit == 1 else 'calls'}"
    if ceiling == "deepagents":
        notice += f", {DEEP_TOOL_LIMIT} tool calls and {DEEP_TURN_LIMIT} turns per agent loop"
    return notice + "."


def _copy_scope() -> None:
    """Start a fresh draft. Never copy an archived run's authorization to spend."""
    st.session_state.scope_template = st.session_state.briefing.request.model_copy(
        update={"max_depth": ResearchRequest().max_depth, "follow_up": False}
    )
    st.session_state.draft_number = st.session_state.get("draft_number", 0) + 1


def panel_key(name: str) -> str:
    """Open locally and keep the form open through scope or budget changes."""
    return f"{name}_{st.session_state.get('panel_revision', 0)}"


def _close_panel() -> None:
    # Remount the popover only after an explicit selection. This avoids a
    # server rerun (and a race with the next click) on opening and dismissal.
    st.session_state.panel_revision = st.session_state.get("panel_revision", 0) + 1


def _run_policy(ceiling: Depth) -> RunPolicy:
    with st.expander("Time and spending limits"):
        seconds = st.number_input("Deadline in seconds", min_value=1, max_value=900, value=120, step=5)
        cap = st.number_input(
            "Maximum estimated spend (USD)",
            min_value=0.0,
            max_value=10000.0,
            value=None,
            placeholder="Optional",
            step=0.1,
            format="%.6f",
        )
        st.caption(
            "Leave the limit empty for request caps only. Zero allows cached searches only. "
            "A spending limit blocks calls with missing rates. Use your account's highest applicable rates."
        )
        search = st.number_input(
            "USD per basic search",
            min_value=0.000001,
            max_value=100.0,
            value=None,
            placeholder="Account rate",
            step=0.001,
            format="%.6f",
        )
        inputs = outputs = context = None
        if ceiling != "tavily":
            st.caption("OpenAI rates in USD per million tokens")
            left, right = st.columns(2)
            inputs = left.number_input(
                "Input rate",
                min_value=0.000001,
                max_value=10000.0,
                value=None,
                placeholder="Account rate",
                step=0.01,
                format="%.6f",
            )
            outputs = right.number_input(
                "Output rate",
                min_value=0.000001,
                max_value=10000.0,
                value=None,
                placeholder="Account rate",
                step=0.01,
                format="%.6f",
            )
            context = st.number_input(
                "Model context window (tokens)",
                min_value=1,
                max_value=10000000,
                value=None,
                placeholder="Full model limit",
                step=1000,
            )
            st.caption(
                "Capped model calls reserve the full context plus the output limit. "
                "Confirmed usage releases the balance. Incorrect rates or context size can understate charges."
            )
        st.caption(
            "Limits apply to this run. Sent requests may still incur charges after stopping. JSON exports include entered rates."
        )
    return RunPolicy.model_validate(
        {
            "deadline_seconds": seconds,
            "limit_usd": cap,
            "search_usd": search,
            "input_per_million": inputs,
            "output_per_million": outputs,
            "context_tokens": context,
        }
    )


def research() -> Submission | None:
    """Show the live research form. Opening or prefilling it never submits it."""
    with st.container(key="research_form", width=438):
        with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
            st.markdown("**New research**", width="content")
            st.button(
                "Use this scope",
                type="tertiary",
                icon=":material/content_copy:",
                on_click=_copy_scope,
                help="Copy the displayed briefing's scope. Keep your mode and maximum depth. "
                "Extra searches switch off.",
            )
        mode, ceiling = _depth_controls()
        draft = st.session_state.get("draft_number", 0)
        defaults: ResearchRequest = st.session_state.get("scope_template", ResearchRequest())
        with st.form(f"research_{draft}", border=False, enter_to_submit=False):
            first, second = st.columns(2, wrap=False)
            company = first.text_input(
                "Company", defaults.company, max_chars=100, required=True, validate=_NON_BLANK
            )
            industry = second.text_input(
                "Product category", defaults.industry, max_chars=120, required=True, validate=_NON_BLANK
            )
            first, second = st.columns(2, wrap=False)
            audience = first.text_input(
                "Target customers", defaults.audience, max_chars=100, required=True, validate=_NON_BLANK
            )
            region = second.text_input(
                "Market", defaults.region, max_chars=80, required=True, validate=_NON_BLANK
            )
            objective = st.selectbox(
                "Research objective",
                list(OBJECTIVES),
                index=list(OBJECTIVES).index(defaults.objective),
                format_func=OBJECTIVES.__getitem__,
            )
            with st.expander("Comparison settings"):
                windows = sorted({7, 30, 90, 180, 365, defaults.news_days})
                first, second = st.columns(2, wrap=False)
                days = first.selectbox(
                    "News window",
                    windows,
                    index=windows.index(defaults.news_days),
                    format_func=lambda n: f"Past {n} days" if n > 1 else "Past day",
                )
                seats = second.number_input(
                    "Seats (0 if unspecified)", min_value=0, max_value=100000, value=defaults.seats, step=1
                )
                capability = st.text_input(
                    "Required capability", defaults.capability, placeholder="e.g. Gantt charts", max_chars=100
                )
                st.caption("Select any that apply to this decision.")
                emerging = st.checkbox("Unfamiliar or emerging market", defaults.emerging_market)
                complex_pricing = st.checkbox("Complex pricing or business model", defaults.complex_pricing)
                multiple_markets = st.checkbox(
                    "Multiple buyer segments or markets", defaults.multiple_markets
                )
                recommendations = st.checkbox("Detailed recommendations", defaults.detailed_recommendations)
                follow_up = st.toggle(
                    "Search once more for gaps",
                    value=False,
                    help="Allow up to one additional search per company with a material evidence gap.",
                )
            try:
                policy = _run_policy(ceiling)
            except ValidationError:
                policy = None
                st.error(
                    "Enter valid billing rates and a deadline. Monetary inputs accept six decimal places."
                )
            st.caption(_budget_notice(mode, ceiling))
            with st.container(horizontal=True, gap="small"):
                submitted = st.form_submit_button("Run live research", type="primary", on_click=_close_panel)
                news_only = st.form_submit_button(
                    "Update news",
                    on_click=_close_panel,
                    help="Fetch news again and reuse fresh matching searches. Model calls may still apply.",
                )
                refresh = st.form_submit_button(
                    "Refresh",
                    on_click=_close_panel,
                    help="Run the current settings again with fresh provider requests. API credits apply.",
                )
            st.caption(
                f"Reuse a matching result for {REUSE_MINUTES} minutes in this session. "
                "Update news rechecks news. Refresh bypasses all saved results. Both may use credits."
            )
    if not (submitted or news_only or refresh) or policy is None:
        return None
    try:
        request = ResearchRequest(
            objective=objective,
            max_depth=ceiling,
            emerging_market=emerging,
            complex_pricing=complex_pricing,
            multiple_markets=multiple_markets,
            detailed_recommendations=recommendations,
            company=company,
            industry=industry,
            audience=audience,
            region=region,
            news_days=days,
            seats=seats,
            capability=capability,
            follow_up=follow_up,
        )
    except ValidationError:
        st.error("Fill in the company, product category, target customers and market to run research.")
        return None
    return Submission(request, mode, refresh, news_only, policy)


def examples() -> Replay | None:
    """Select an archive or run a fully offline replay, independent of the live form."""
    with st.container(key="example_choices", width=254):
        st.markdown("**Asana examples**")
        st.caption("Offline · No API calls")
        if st.button("View offline sample", width="stretch", on_click=_close_panel):
            _show(workflow.load_sample())
        if st.button("View saved Tavily run", width="stretch", on_click=_close_panel):
            _show(workflow.load_snapshot(), snapshot=True)
        auto = st.button("Replay Auto", width="stretch", help=AUTO_REPLAY_NOTE, on_click=_close_panel)
        deep = st.button("Replay Deep Agents", width="stretch", help=REPLAY_NOTE, on_click=_close_panel)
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


def _finish(job: LiveJob, status) -> Briefing:
    # Only the script thread can touch Streamlit. A rerun rejoins the same
    # Future, so pressing Stop cannot inadvertently start a second paid run.
    for message in job.history:
        status.text(message)
    stop = st.empty()
    ticker = st.empty()
    if not job.future.done():
        stop.button("Stop research", key="stop_research", on_click=job.control.cancel)
    while True:
        done = job.future.done()
        while not job.updates.empty():
            message = job.updates.get_nowait()
            job.history.append(message)
            status.text(message)
        if done:
            break
        ticker.caption(
            job.control.reason if job.control.stopped else f"{job.control.remaining:.0f}s remaining"
        )
        sleep(0.15)
    stop.empty()
    ticker.empty()
    st.session_state.pop("live_job", None)
    return job.future.result()


def run(action: Submission | Replay | None) -> None:
    """Render progress in the main workspace after the initiating popover closes."""
    job: LiveJob | None = st.session_state.get("live_job")
    if job is not None:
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
            _show(recent, reused=True)
            return
        # A failed refresh must not silently restore the report it tried to replace.
        st.session_state.pop("recent_live", None)
        task = "Research"
    else:
        task = "Auto replay" if action == "auto" else "Deep Agents replay"
    status = st.status(f"{task} in progress", expanded=True)
    try:
        if isinstance(action, Submission):
            if job is None:
                job = _start(action)
                st.session_state.live_job = job
            result = _finish(job, status)
        else:
            if action == "auto":
                from .replay import run_auto_demo as runner
            else:
                from .replay import run_demo as runner
            result = runner(progress=status.text)
            if not result.usage or not result.usage.simulated:
                raise workflow.ResearchError("The replay is missing its simulation label.")
    except Exception as exc:
        status.update(label=f"{task} stopped", state="error")
        if isinstance(exc, workflow.ResearchError):
            status.text(str(exc))
        elif isinstance(action, Submission):
            status.text("Check the local API configuration and provider availability.")
        else:
            status.text("Check that the local example files and Deep Agents installation are available.")
        if job:
            status.text(job.control.attempted())
        st.error("The previous briefing is still on display.")
        return
    _show(result)
    usage = result.usage
    partial = usage and usage.partial
    if (
        isinstance(action, Submission)
        and usage
        and not usage.simulated
        and not partial
        and _matches(result, action.request, action.mode)
    ):
        st.session_state.recent_policy = action.policy
        ttl = REUSE_MINUTES * 60
        if usage.metrics:
            ttl = min(ttl, usage.metrics.reuse_seconds)
        st.session_state.recent_live = (monotonic() + ttl, result)
    outcome = "partial results" if partial else "complete"
    status.update(label=f"{task} {outcome} · View steps", state="complete", expanded=False)
