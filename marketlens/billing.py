"""Session-only provider rates for research estimates and spending limits."""

from decimal import Decimal

import streamlit as st
from pydantic import ValidationError

from . import workflow
from .models import DEEP_OUTPUT_TOKENS, STANDARD_OUTPUT_TOKENS, Depth, RunPolicy
from .providers import ROUTER_CONTEXT, ROUTER_RATES, SEARCH_LABELS, ModelRoute, SearchProvider, configured
from .runtime import missing_search_rate

_SEARCH_FIELDS: dict[SearchProvider, str] = {
    "exa": "USD per Exa search",
    "tavily": "USD per basic search",
    "context": "USD per Context.dev credit",
}
_MODEL_FIELDS = {
    "input_per_million": "Input rate",
    "output_per_million": "Output rate",
    "context_tokens": "Model context window (tokens)",
}


def _direct_rates(model: str) -> RunPolicy:
    return st.session_state.get("billing_models", {}).get(model, RunPolicy())


def build_policy(
    ceiling: Depth,
    search_limit: int,
    provider: SearchProvider,
    route: ModelRoute | None,
    *,
    context_scrape: bool = False,
    seconds: int = 120,
    cap: float | Decimal | None = None,
) -> RunPolicy:
    """Apply only saved rates for the selected provider and model to a new run."""
    if ceiling == "tavily":
        route = None
    direct = _direct_rates(route.model) if route and not route.router else RunPolicy()
    policy = RunPolicy.model_validate(
        {
            "deadline_seconds": seconds,
            "search_provider": provider,
            "context_scrape": context_scrape,
            "search_limit": search_limit,
            "limit_usd": cap,
            "search_usd": st.session_state.get("billing_search", {}).get(provider),
            "input_per_million": direct.input_per_million,
            "output_per_million": direct.output_per_million,
            "context_tokens": direct.context_tokens,
        }
    )
    return policy.for_model(route) if route else policy


def missing_rates(policy: RunPolicy, route: ModelRoute | None) -> str:
    """Check a positive cap before starting searches, including the selected model path."""
    if not policy.limit_usd:
        return ""
    issues = []
    if policy.search_usd is None:
        issues.append(missing_search_rate(policy.search_provider or "tavily"))
    if route and not route.router:
        missing = [label for field, label in _MODEL_FIELDS.items() if getattr(policy, field) is None]
        if missing:
            destination = "Also enter" if issues else "In Developer workspace → Billing settings, enter"
            issues.append(f"{destination} {', '.join(missing)} for OpenAI ({route.model}).")
    return " ".join(issues)


def _save(model: str | None) -> None:
    # The submit callback runs before New research checks its limits on this rerun.
    try:
        search = {
            provider: RunPolicy.model_validate(
                {"search_usd": st.session_state[f"search_rate_{provider}"]}
            ).search_usd
            for provider in _SEARCH_FIELDS
        }
        if model:
            direct = RunPolicy.model_validate(
                {field: st.session_state[f"billing_{model}_{field}"] for field in _MODEL_FIELDS}
            )
    except ValidationError:
        st.session_state.billing_error = "Rates must be positive with at most six decimal places."
        return
    st.session_state.billing_search = search
    if model:
        st.session_state.setdefault("billing_models", {})[model] = direct


def _rate(label: str, key: str, value: Decimal | None, *, search: bool = False) -> None:
    # Streamlit requires value=None for a prefilled number to remain clearable.
    if value is not None:
        st.session_state.setdefault(key, float(value))
    st.number_input(
        label,
        min_value=0.000001,
        max_value=100.0 if search else 10000.0,
        value=None,
        placeholder="Account rate",
        step=0.001 if search else 0.01,
        format="%.6f",
        key=key,
    )


def _router_rates() -> None:
    st.markdown("**OpenRouter · Built-in rate ceilings**")
    st.caption(
        f"With a spending cap, each request reserves the full {ROUTER_CONTEXT:,}-token context plus "
        f"up to {STANDARD_OUTPUT_TOKENS:,} output tokens for Standard or {DEEP_OUTPUT_TOKENS:,} for Deep. "
        "Reported usage releases the unused balance. Search charges are separate."
    )
    for model, rates in ROUTER_RATES.items():
        full_context = rates.prompt * ROUTER_CONTEXT
        standard = (full_context + rates.completion * STANDARD_OUTPUT_TOKENS) / 1_000_000
        deep = (full_context + rates.completion * DEEP_OUTPUT_TOKENS) / 1_000_000
        st.caption(
            f"**{model}** · USD {rates.prompt} input and {rates.completion} output per million tokens. "
            f"Temporary reservation per call · Standard USD {standard:.6f} · Deep USD {deep:.6f}"
        )


def render_billing() -> None:
    """Show account settings only when the developer explicitly opens this panel."""
    panel = st.expander(
        "Billing settings", icon=":material/payments:", key="billing_settings", on_change="rerun"
    )
    if not panel.open:
        return
    with panel:
        st.caption(
            "Use the highest applicable USD rates for your account. Save changes for future runs in "
            "this session. Clear a field and save to remove its rate. JSON exports include applied rates."
        )
        try:
            settings = workflow.dotenv_values(workflow.ROOT / ".env", interpolate=False)
            model = configured(settings, "openai").model
        except (OSError, ValueError):
            model = None
            st.warning("Check OPENAI_MODEL in .env to edit direct OpenAI rates.")
        with st.form("billing_form", border=False, enter_to_submit=False):
            st.markdown("**Search providers**")
            columns = st.columns(len(_SEARCH_FIELDS))
            for column, (provider, label) in zip(columns, _SEARCH_FIELDS.items(), strict=True):
                with column:
                    st.caption(SEARCH_LABELS[provider])
                    saved = st.session_state.get("billing_search", {}).get(provider)
                    _rate(label, f"search_rate_{provider}", saved, search=True)
            st.caption(
                "For Exa, include highlights and up to 10 results per auto search. "
                "A basic Tavily search uses 1 credit. A Context.dev search with highlights may use "
                "2 credits. A basic page scrape uses 1 credit. Burst pricing can double charges."
            )
            if model:
                st.markdown(f"**Direct OpenAI** · `{model}`")
                st.caption(
                    "Enter USD per million tokens and the full model context window. Understating "
                    "either can cause actual charges to exceed the estimate."
                )
                rates = _direct_rates(model)
                left, middle, right = st.columns(3)
                with left:
                    _rate(
                        _MODEL_FIELDS["input_per_million"],
                        f"billing_{model}_input_per_million",
                        rates.input_per_million,
                    )
                with middle:
                    _rate(
                        _MODEL_FIELDS["output_per_million"],
                        f"billing_{model}_output_per_million",
                        rates.output_per_million,
                    )
                context_key = f"billing_{model}_context_tokens"
                if rates.context_tokens is not None:
                    st.session_state.setdefault(context_key, rates.context_tokens)
                right.number_input(
                    _MODEL_FIELDS["context_tokens"],
                    min_value=1,
                    max_value=10000000,
                    value=None,
                    placeholder="Full model limit",
                    step=1000,
                    key=context_key,
                )
            saved_rates = st.form_submit_button(
                "Save billing settings", key="save_billing", on_click=_save, args=(model,)
            )
        if error := st.session_state.pop("billing_error", None):
            st.error(error)
        elif saved_rates:
            st.success("Billing settings saved for this session.")
        _router_rates()
