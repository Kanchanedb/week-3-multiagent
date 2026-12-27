"""Local reader feedback, agent diagnostics and optional model review."""

import json
from html import escape
from threading import Lock
from typing import Literal
from uuid import uuid4

import streamlit as st
from pydantic import ValidationError

from . import judge, workflow
from .eval_store import ISSUE_TYPES, EvalStore, Feedback, StoreError, briefing_id
from .providers import ROUTER_RATES, ModelRoute, configured
from .report import BriefView
from .trace_panel import trajectory_panel

# A second tab may submit the same request before the first tab has saved its result.
_JUDGE_LOCK = Lock()
_DECISIONS: tuple[Literal["Yes", "Partly", "No"], ...] = ("Yes", "Partly", "No")


def developer_review(view: BriefView | None, snapshot: dict | None) -> None:
    """A stopped run can have a trace without a briefing to judge."""
    with st.container(key="evaluations", gap="small"):
        st.subheader("Evaluations", anchor=False, divider="blue")
        trajectory_panel(snapshot)
        if view is not None:
            _judge_panel(view, briefing_id(view.brief))


@st.fragment
def feedback(view: BriefView) -> None:
    """Keep feedback independent of the report's local comparison controls."""
    try:
        _feedback_form(view, briefing_id(view.brief), EvalStore())
    except StoreError:
        st.error("Could not access local feedback. Check access to the .marketlens folder.")


def _feedback_form(view: BriefView, identity: str, store: EvalStore) -> None:
    reviewer = st.session_state.get("evaluation_reviewer")
    previous = store.get_feedback(view.brief, reviewer) if reviewer else None
    decision = st.segmented_control(
        "Did this help you decide what to do next?",
        _DECISIONS,
        key=f"decision_{identity}",
        default=previous.decision if previous else None,
    )
    st.caption(
        "Help improve future briefings. Optional feedback covers the full original briefing, "
        "including hidden rivals. It stays on the computer running MarketLens."
    )
    if decision is None:
        return
    prompt = "Add details" if decision == "Yes" else "What was missing?"
    with st.form(f"feedback_{identity}", border=False, enter_to_submit=False):
        with st.expander(f"{prompt} (optional)"):
            issues = st.multiselect(
                "What needs improvement?",
                ISSUE_TYPES,
                key=f"issues_{identity}",
                default=previous.issues if previous else [],
                placeholder="Select any issues you noticed",
            )
            st.caption("Leave out names, contact details and confidential information.")
            comment = st.text_area(
                "What would make this briefing more useful?",
                key=f"comment_{identity}",
                value=previous.comment if previous else "",
                max_chars=1000,
            )
            rating = st.segmented_control(
                "How useful was this briefing? (1 = Not useful, 5 = Very useful)",
                [1, 2, 3, 4, 5],
                key=f"usefulness_{identity}",
                default=previous.usefulness if previous else None,
            )
        if previous:
            st.caption("Saving again replaces your previous response for this briefing in this session.")
        save = st.form_submit_button("Save feedback", key=f"save_{identity}")
    if save:
        try:
            response = Feedback(usefulness=rating, decision=decision, issues=issues, comment=comment)
        except ValidationError:
            st.warning("Check the selections and remove any contact details or credentials from the comment.")
            return
        if not reviewer:
            reviewer = st.session_state.evaluation_reviewer = uuid4().hex
        store.save_feedback(view.brief, reviewer, response)
        st.success("Thanks. Your feedback was saved locally.")


def _choose_route(identity: str) -> ModelRoute | None:
    try:
        settings = workflow.dotenv_values(workflow.ROOT / ".env", interpolate=False)
        default = configured(settings)
        routes = [default]
        if default.router:
            try:
                routes.append(configured(settings, "openai"))
            except ValueError:
                st.caption("Check OPENAI_MODEL to enable direct OpenAI judging.")
        routes.extend(ModelRoute(provider="openrouter", model=model) for model in ROUTER_RATES)
    except (OSError, ValueError):
        st.error("Check LLM_PROVIDER and the model names in .env to enable the judge.")
        return None
    choices = {f"{route.label} · {route.model}": route for route in routes}
    name = st.selectbox("Judge model", list(choices), key=f"judge_model_{identity}")
    return choices[name]


@st.fragment
def _judge_panel(view: BriefView, identity: str) -> None:
    panel = st.expander(
        "**LLM as judge** · Briefing quality and source support :gray-badge[Paid per new review]",
        icon=":material/fact_check:",
        key=f"judge_{identity}",
        on_change="rerun",
    )
    if not panel.open:
        return
    with panel:
        st.caption(
            f"Briefing `{identity[:12]}` · The model reviews the full original comparison, including hidden rivals."
        )
        st.caption(
            "The model rates seven criteria from 1 to 5 using the saved excerpts. It can miss errors. "
            "Use the cited passages to check its reasoning."
        )
        if reason := judge.judge_unavailable(view.brief):
            st.info(reason)
            return
        route = _choose_route(identity)
        if not route:
            return
        usage = view.brief.usage
        if usage and usage.model_calls and usage.metrics and usage.metrics.policy.model_route == route:
            st.caption("Research used this same model. You can choose a different one for a second opinion.")
        try:
            _judge_review(view, identity, route, EvalStore())
        except StoreError:
            st.error("Could not access saved evaluations. Check the .marketlens folder before judging.")
        except ValidationError:
            st.error("The saved judgment did not pass validation. No new call will run automatically.")
        except judge.JudgeError as exc:
            st.error(str(exc))


def _judge_review(view: BriefView, identity: str, route: ModelRoute, store: EvalStore) -> None:
    brief = view.brief
    version = judge.RUBRIC_VERSION
    key = f"{identity}_{route.provider}_{route.model}_{version}"
    pending = f"unsaved_{key}"
    data = st.session_state.get(pending) or store.get_judge(brief, route, version)
    if data is None:
        recipient = "OpenRouter and its upstream provider" if route.router else "OpenAI"
        notice = st.empty()
        notice.caption(
            f"One paid request sends the buyer scope, findings and source excerpts to {recipient}. "
            f"Up to {judge.MAX_OUTPUT_TOKENS:,} output tokens. This is separate from the research budget, "
            "even on examples. No new search. Your feedback stays local."
        )
        action = st.empty()
        if not action.button("Run LLM judge", key=f"run_{key}"):
            return
        if not _JUDGE_LOCK.acquire(blocking=False):
            st.info("A judgment is already running. Reopen this panel when it finishes.")
            return
        try:
            # Recheck under the lock so overlapping sessions can reuse a completed judgment.
            data = store.get_judge(brief, route, version)
            if data is None:
                store.prepare()
                with st.spinner("Checking the briefing against its evidence…"):
                    result = judge.judge_briefing(brief, route)
                    data = result.model_dump(mode="json")
                    try:
                        data = store.save_judge(brief, route, version, data)
                    except StoreError:
                        st.session_state[pending] = data
        finally:
            _JUDGE_LOCK.release()
        notice.empty()
        action.empty()
    if pending in st.session_state:
        retry = st.empty()
        with retry.container():
            st.warning("The result is only in this session. Download it before closing this page.")
            if st.button("Retry saving locally", key=f"retry_{key}"):
                try:
                    data = store.save_judge(brief, route, version, data)
                except StoreError:
                    st.error("Could not save. Check write access to the .marketlens folder.")
                else:
                    del st.session_state[pending]
                    retry.empty()
    result = judge.JudgeResult.model_validate(data)
    if result.route != route or result.rubric_version != version or not result.has_valid_citations(brief):
        st.error("The saved evaluation does not match this briefing or judge.")
        return
    _scorecard(view, result)
    st.download_button(
        "Download judgment",
        json.dumps({"briefing_id": identity, "judgment": data}, ensure_ascii=False, indent=2),
        f"marketlens-judge-{identity[:12]}.json",
        "application/json",
        on_click="ignore",
    )


def _scorecard(view: BriefView, result: judge.JudgeResult) -> None:
    usage = ""
    if result.input_tokens is not None and result.output_tokens is not None:
        usage = f" · {result.input_tokens:,} input and {result.output_tokens:,} output tokens"
    st.caption(f"Rubric {result.rubric_version}{usage} · Reopening uses this result")
    rows = [f"<h3>{result.overall_pct}% weighted score</h3><p>{escape(result.summary)}</p>"]
    if result.critical_issues:
        items = "".join(f"<li>{escape(issue)}</li>" for issue in result.critical_issues)
        rows.append(f"<h3>Critical issues to review</h3><ul>{items}</ul>")
    for name, weight in judge.WEIGHTS.items():
        item = result.scores[name]
        refs = " ".join(
            f'<a href="{escape(view.sources[ref].url)}" target="_blank" rel="noopener noreferrer" '
            f'title="{escape(view.sources[ref].title)}">[{view.index[ref]}]</a>'
            for ref in item.source_ids
        )
        rows.append(
            f'<div class="entry"><div><strong>{escape(name)}</strong>'
            f'<span class="meta">{item.score}/5 · {weight}% weight</span></div>'
            f"<div>{escape(item.reason)} <sup>{refs}</sup></div></div>"
        )
    st.html('<div class="ml">' + "".join(rows) + "</div>")
