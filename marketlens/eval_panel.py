"""Two optional reviews of the original briefing, separate from research and exports."""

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

# A second tab may submit the same request before the first tab has saved its result.
_JUDGE_LOCK = Lock()
_DECISIONS: tuple[Literal["Yes", "Partly", "No"], ...] = ("Yes", "Partly", "No")


def evaluations(view: BriefView) -> None:
    identity = briefing_id(view.brief)
    st.html('<div class="workspace"><h2>Evaluate this briefing</h2></div>')
    st.caption(
        f"Briefing `{identity[:12]}` · Both reviews use the original comparison, including hidden rivals. "
        "Try rating it before looking at the model’s assessment."
    )
    _feedback_panel(view, identity)
    _judge_panel(view, identity)


@st.fragment
def _feedback_panel(view: BriefView, identity: str) -> None:
    panel = st.expander("Rate this briefing", key=f"rate_{identity}", on_change="rerun")
    if not panel.open:
        return
    with panel:
        if "evaluation_reviewer" not in st.session_state:
            st.session_state.evaluation_reviewer = uuid4().hex
        try:
            _feedback_form(view, identity, EvalStore(), st.session_state.evaluation_reviewer)
        except StoreError:
            st.error("Could not access local feedback. Check write access to the .marketlens folder.")


def _feedback_form(view: BriefView, identity: str, store: EvalStore, reviewer: str) -> None:
    previous = store.get_feedback(view.brief, reviewer)
    st.caption(
        "Feedback stays on this machine. Saving again in this session replaces your previous rating. "
        "Leave out names, contact details and confidential information."
    )
    with st.form(f"feedback_{identity}", border=False, enter_to_submit=False):
        left, right = st.columns(2)
        rating = left.radio(
            "How useful was this briefing?",
            [1, 2, 3, 4, 5],
            key=f"usefulness_{identity}",
            index=previous.usefulness - 1 if previous else None,
            horizontal=True,
        )
        left.caption("1 = Not useful · 5 = Very useful")
        decision = right.radio(
            "Did it help you decide what to do next?",
            _DECISIONS,
            key=f"decision_{identity}",
            index=_DECISIONS.index(previous.decision) if previous else None,
            horizontal=True,
        )
        issues = st.multiselect(
            "What needs improvement? (optional)",
            ISSUE_TYPES,
            key=f"issues_{identity}",
            default=previous.issues if previous else [],
            placeholder="Select any issues you noticed",
        )
        comment = st.text_area(
            "What would make this briefing more useful? (optional)",
            key=f"comment_{identity}",
            value=previous.comment if previous else "",
            max_chars=1000,
        )
        save = st.form_submit_button("Save feedback", key=f"save_{identity}")
    if save:
        if rating is None or decision is None:
            st.warning("Choose a usefulness rating and tell us whether the briefing helped your decision.")
            return
        try:
            feedback = Feedback(usefulness=rating, decision=decision, issues=issues, comment=comment)
        except ValidationError:
            st.warning("Check the selections and remove any contact details or credentials from the comment.")
            return
        store.save_feedback(view.brief, reviewer, feedback)
        previous = feedback
    if previous:
        st.success(
            f"Feedback saved locally · {previous.usefulness}/5 for usefulness · Decision help — {previous.decision}"
        )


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
    panel = st.expander("LLM judge", key=f"judge_{identity}", on_change="rerun")
    if not panel.open:
        return
    with panel:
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
