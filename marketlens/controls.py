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
from .comparison import current_comparison
from .eval_store import briefing_id
from .models import (
    CONTEXT_SCRAPE_LIMIT,
    DEEP_OUTPUT_TOKENS,
    DEEP_TOOL_LIMIT,
    DEEP_TURN_LIMIT,
    DEPTHS,
    OBJECTIVES,
    SEARCH_LIMITS,
    STANDARD_OUTPUT_TOKENS,
    Briefing,
    Depth,
    RequestedMode,
    ResearchRequest,
    RunPolicy,
    model_limit,
)
from .providers import (
    DEFAULT_ROUTER,
    ROUTER_CONTEXT,
    ROUTER_RATES,
    SEARCH_LABELS,
    ModelRoute,
    SearchProvider,
    configured,
    configured_search,
)
from .report import AUTO_REPLAY_NOTE, MODES, REPLAY_NOTE
from .runtime import EvidenceCache, RunControl, missing_search_rate
from .search import company_label
from .trajectory import Trajectory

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
    archive_trace: bool = False


@dataclass(frozen=True)
class FailedResearch:
    """Keep a safe explanation visible across reruns without retaining an exception or retrying."""

    company: str
    reason: str
    attempts: str
    trace: dict | None = field(default=None, repr=False)


def initialize() -> None:
    if "briefing" not in st.session_state:
        _show(workflow.load_sample())
    elif not hasattr(st.session_state.briefing, "alias_refs") or any(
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


def _depth_controls() -> tuple[RequestedMode, Depth]:
    """Keep spending controls outside the form so the disclosure updates before submission."""
    first, second = st.columns(2, wrap=False)
    mode = first.selectbox(
        "Research mode",
        list(MODES),
        format_func=MODES.__getitem__,
        help="Auto chooses a depth from the objective and verified evidence. Manual modes pin one path. "
        "Quick Scan selects sources locally. Standard Research uses your selected model for interpretation. "
        "Deep Research uses Deep Agents to delegate discovery, research and comparison, with "
        f"up to {DEEP_TURN_LIMIT} model turns per agent loop. Every path checks citations and dates.",
    )
    if mode != "auto":
        second.caption("Manual mode stays at the selected depth.")
        return mode, mode
    # Keep a zero-model preference when switching through manual modes.
    previous = st.session_state.get("last_auto_depth", ResearchRequest().max_depth)
    maximum = second.selectbox(
        "Maximum allowed depth",
        list(DEPTHS),
        format_func=DEPTHS.__getitem__,
        index=list(DEPTHS).index(previous),
        key="auto_depth",
        help="Auto may finish at a lower depth. To start with Deep Research, select it under Research mode. "
        "Quick Scan keeps Auto at zero model calls. Higher levels permit paid model requests. "
        "Choosing the depth itself uses no model calls.",
    )
    st.session_state.last_auto_depth = maximum
    return mode, maximum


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
    # Remount the popover only after an explicit selection. This avoids a
    # server rerun (and a race with the next click) on opening and dismissal.
    st.session_state.panel_revision = st.session_state.get("panel_revision", 0) + 1


def _draft_key(field: str) -> str:
    return f"scope_{st.session_state.get('draft_number', 0)}_{field}"


def _submit_scope() -> None:
    """Only carry untouched copied criteria to another company by explicit choice."""
    _close_panel()
    template: ResearchRequest | None = st.session_state.get("scope_template")
    if not template or st.session_state.get(_draft_key("keep_copy")):
        return
    company = " ".join(st.session_state[_draft_key("company")].casefold().split())
    if not company or company == " ".join(template.company.casefold().split()):
        return

    # A submit callback sees the just-submitted values before Streamlit redraws
    # the form. Keep edits and run permissions, and show the cleaned draft on retry.
    defaults = ResearchRequest(company=template.company).model_dump()
    for name, copied in template.model_dump(exclude={"company", "max_depth", "follow_up"}).items():
        key = _draft_key(name)
        if copied != defaults[name] and st.session_state.get(key) == copied:
            st.session_state[key] = defaults[name]
    st.session_state.pop("scope_template")


def _run_policy(
    ceiling: Depth,
    search_limit: int,
    provider: SearchProvider,
    route: ModelRoute | None,
    *,
    context_scrape: bool = False,
) -> RunPolicy:
    label = SEARCH_LABELS[provider]
    failure: FailedResearch | None = st.session_state.get("failed_research")
    missing_rate = failure is not None and missing_search_rate(provider) in failure.reason
    with st.expander("Time and spending limits", expanded=missing_rate):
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
            f"A positive spending limit requires the {label} rate below for new searches. "
            "Zero allows cached searches only. A blank limit keeps the request caps."
        )
        rate = {
            "context": "USD per Context.dev credit",
            "exa": "USD per Exa search",
            "tavily": "USD per basic search",
        }[provider]
        search = st.number_input(
            rate,
            key="search_rate_" + provider,
            min_value=0.000001,
            max_value=100.0,
            value=None,
            placeholder=f"{label} rate for capped searches",
            step=0.001,
            format="%.6f",
        )
        if provider == "context":
            st.caption(
                "A search with highlights may use 2 credits. A basic page scrape uses 1 credit. "
                "Burst pricing can double charges. For a spending limit, enter your highest "
                "applicable rate per credit, including burst pricing."
            )
        elif provider == "exa":
            st.caption(
                "Enter your highest Exa rate for one auto search with up to 10 results and highlights."
            )
        else:
            st.caption(
                "A basic search uses one credit. Enter your highest applicable "
                "[Tavily rate](https://www.tavily.com/pricing) per credit."
            )
        inputs = outputs = context = None
        if route and route.router:
            rates = ROUTER_RATES[route.model]
            output_limit = DEEP_OUTPUT_TOKENS if ceiling == "deepagents" else STANDARD_OUTPUT_TOKENS
            reserve = (rates.prompt * ROUTER_CONTEXT + rates.completion * output_limit) / 1_000_000
            st.caption(
                f"OpenRouter · {route.model} · USD {rates.prompt} input and {rates.completion} output per million tokens. "
                f"With a spend limit, each model request needs USD {reserve:.6f} of headroom for the full context. "
                "This is a temporary reservation. Reported usage releases the unused balance. Search is separate."
            )
        elif ceiling != "tavily":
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
    policy = RunPolicy.model_validate(
        {
            "deadline_seconds": seconds,
            "search_provider": provider,
            "context_scrape": context_scrape,
            "search_limit": search_limit,
            "limit_usd": cap,
            "search_usd": search,
            "input_per_million": inputs,
            "output_per_million": outputs,
            "context_tokens": context,
        }
    )

    return policy.for_model(route) if route else policy


def research(*, opened: bool = False) -> Submission | None:
    """Show the live research form. Opening or prefilling it never submits it."""
    with st.container(key="research_form", width=438):
        with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
            st.markdown("**New research**", width="content")
            st.button(
                "Use this scope",
                type="tertiary",
                icon=":material/content_copy:",
                on_click=_copy_scope,
                disabled=bool(st.session_state.get("failed_research") or st.session_state.get("live_job")),
                help="Copy the displayed briefing's scope. Keep your mode and maximum allowed depth. "
                "“Search once more for gaps” switches off.",
            )
        mode, ceiling = _depth_controls()
        # Read provider settings only while the live research panel is open.
        settings = workflow.dotenv_values(workflow.ROOT / ".env", interpolate=False) if opened else None
        route = _model_controls(ceiling, settings)
        first, second = st.columns(2, wrap=False)
        with first:
            provider = _search_provider(settings)
            if provider is None:
                return None
        with second:
            search_limit = _search_limit(ceiling, provider)
        draft = st.session_state.get("draft_number", 0)
        context_scrape = provider == "context" and st.checkbox(
            f"Scrape up to {CONTEXT_SCRAPE_LIMIT} relevant public pages",
            value=False,
            key=f"context_scrape_{draft}",
            help="Context.dev can read approved public result URLs within the same request limit as searches.",
        )
        template: ResearchRequest | None = st.session_state.get("scope_template")
        defaults = template or ResearchRequest()
        with st.form(f"research_{draft}", border=False, enter_to_submit=False):
            st.caption(
                "Start with a company name. Add a product category or market to distinguish similar names."
            )
            first, second = st.columns(2, wrap=False)
            company = first.text_input(
                "Company",
                template.company if template else "",
                key=_draft_key("company"),
                placeholder="Company name",
                max_chars=100,
                required=True,
                validate=_NON_BLANK,
            )
            industry = second.text_input(
                "Product category",
                template.industry if template else "",
                key=_draft_key("industry"),
                placeholder="Optional category",
                max_chars=120,
            )
            first, second = st.columns(2, wrap=False)
            audience = first.text_input(
                "Target customers",
                template.audience if template else "",
                key=_draft_key("audience"),
                placeholder="Optional buyer group",
                max_chars=100,
            )
            region = second.text_input(
                "Market",
                template.region if template else "",
                key=_draft_key("region"),
                placeholder="Optional country or region",
                max_chars=80,
            )
            objective = st.selectbox(
                "Research objective",
                list(OBJECTIVES),
                index=list(OBJECTIVES).index(defaults.objective),
                key=_draft_key("objective"),
                format_func=OBJECTIVES.__getitem__,
            )
            with st.expander("Comparison settings"):
                windows = sorted({7, 30, 90, 180, 365, defaults.news_days})
                first, second = st.columns(2, wrap=False)
                days = first.selectbox(
                    "News window",
                    windows,
                    index=windows.index(defaults.news_days),
                    key=_draft_key("news_days"),
                    format_func=lambda n: f"Past {n} days" if n > 1 else "Past day",
                )
                seats = second.number_input(
                    "Seats (0 if unspecified)",
                    min_value=0,
                    max_value=100000,
                    value=defaults.seats,
                    step=1,
                    key=_draft_key("seats"),
                )
                capability = st.text_input(
                    "Required capability",
                    defaults.capability,
                    key=_draft_key("capability"),
                    placeholder="Optional feature or task",
                    max_chars=100,
                )
                st.caption("Select any that apply to this decision.")
                emerging = st.checkbox(
                    "Unfamiliar or emerging market",
                    defaults.emerging_market,
                    key=_draft_key("emerging_market"),
                )
                complex_pricing = st.checkbox(
                    "Complex pricing or business model",
                    defaults.complex_pricing,
                    key=_draft_key("complex_pricing"),
                )
                multiple_markets = st.checkbox(
                    "Multiple buyer segments or markets",
                    defaults.multiple_markets,
                    key=_draft_key("multiple_markets"),
                )
                recommendations = st.checkbox(
                    "Detailed recommendations",
                    defaults.detailed_recommendations,
                    key=_draft_key("detailed_recommendations"),
                )
                follow_up = st.toggle(
                    "Search once more for gaps",
                    value=False,
                    help="Allow one more search per company with a material gap, within the total search limit.",
                )
            if template:
                st.toggle("Keep copied settings if I change companies", key=_draft_key("keep_copy"))
                st.caption("Leave this off to carry over only your edits when you enter a new company.")
            try:
                policy = _run_policy(ceiling, search_limit, provider, route, context_scrape=context_scrape)
            except ValidationError:
                policy = None
                st.error(
                    "Enter valid billing rates and a deadline. Monetary inputs accept six decimal places."
                )
            archive_trace = st.toggle(
                "Save new traces on this computer",
                value=False,
                help="Every run shows a trajectory in this session. Also save a private JSON file with validated inputs, query terms and source IDs in .marketlens/traces.",
            )
            st.caption(
                _budget_notice(mode, ceiling, search_limit, provider, route, context_scrape=context_scrape)
            )
            with st.container(horizontal=True, gap="small"):
                submitted = st.form_submit_button("Run live research", type="primary", on_click=_submit_scope)
                news_only = st.form_submit_button(
                    "Update news",
                    on_click=_submit_scope,
                    help="Fetch news again and reuse fresh matching searches. Model calls may still apply.",
                )
                refresh = st.form_submit_button(
                    "Refresh",
                    on_click=_submit_scope,
                    help="Run the current settings again with fresh provider requests. Charges may apply.",
                )
            st.caption(
                "Submitting hides the current briefing. "
                f"Reuse a matching result for {REUSE_MINUTES} minutes in this session. "
                "Update news rechecks news. Refresh bypasses all saved results. Both may incur charges."
            )
    if not (submitted or news_only or refresh) or policy is None or (ceiling != "tavily" and route is None):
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
            industry=industry.strip(),
            audience=audience.strip(),
            region=region.strip(),
            news_days=days,
            seats=seats,
            capability=capability,
            follow_up=follow_up,
        )
    except ValidationError:
        st.error("Enter a company name to run research.")
        return None
    return Submission(request, mode, refresh, news_only, policy, archive_trace)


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
    steps = status.empty()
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
        if progress := job.control.trajectory.progress():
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
            st.warning("Could not save the local trajectory. Download it from Agent trajectory.")
    return snapshot


def run(action: Submission | Replay | None) -> None:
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
    status = st.status(f"{task} in progress", expanded=True)
    trace = None
    try:
        if isinstance(action, Submission):
            if job is None:
                job = _start(action)
                st.session_state.live_job = job
            trace = job.control.trajectory
            result = _finish(job, status)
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
        status.update(label=f"{task} stopped", state="error")
        if isinstance(action, Submission):
            st.session_state.failed_research = FailedResearch(
                company=company_label(action.request.company),
                trace=_completed_trace(trace, None, action.archive_trace),
                reason=str(exc)
                if isinstance(exc, workflow.ResearchError)
                else "Check the local API configuration and provider availability.",
                attempts=job.control.attempted() if job else "",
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
    outcome = "partial results" if partial else "complete"
    status.update(label=f"{task} {outcome}{decision} · View steps", state="complete", expanded=False)
