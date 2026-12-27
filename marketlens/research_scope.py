"""Question-led scope controls. The stored objective IDs and exported labels stay unchanged."""

import streamlit as st

from .models import OBJECTIVES, Objective, ResearchRequest

# The highlighted settings come first. All other criteria remain available and
# keep the same widget keys so that changing the question preserves the draft.
_QUESTIONS: dict[Objective, tuple[str, str, tuple[str, ...]]] = {
    "landscape": (
        "Who are my competitors?",
        "Find competitors and compare their products, prices and positioning.",
        ("capability", "multiple_markets"),
    ),
    "comparison": (
        "How do products and prices compare?",
        "Check features, billing terms and which plans meet your team’s needs.",
        ("seats", "capability", "complex_pricing"),
    ),
    "market_entry": (
        "Should we enter this market?",
        "Enter a market below to check local competitors and whether their offers apply there.",
        ("emerging_market", "multiple_markets"),
    ),
    "strategy": (
        "How should we respond to competitors?",
        "Weigh buyer trade-offs and identify a next step supported by the evidence.",
        ("detailed_recommendations",),
    ),
    "monitoring": (
        "What has changed recently?",
        "Review verified news in your chosen period. This is a one-time search.",
        ("news_days",),
    ),
}
_FLAGS = {
    "emerging_market": ("Unfamiliar or emerging market", "Emerging market"),
    "complex_pricing": ("Complex pricing or business model", "Complex pricing"),
    "multiple_markets": ("Multiple buyer segments or markets", "Multiple segments"),
    "detailed_recommendations": ("Detailed recommendations", "Detailed recommendations"),
}


def draft_key(field: str) -> str:
    return f"scope_{st.session_state.get('draft_number', 0)}_{field}"


def _window(days: int) -> str:
    return f"Past {days} days" if days > 1 else "Past day"


def _setting(name: str, defaults: ResearchRequest) -> object:
    key = draft_key(name)
    if name == "news_days":
        windows = sorted({7, 30, 90, 180, 365, defaults.news_days})
        return st.selectbox(
            "News window", windows, index=windows.index(defaults.news_days), key=key, format_func=_window
        )
    if name == "seats":
        # Keep a copied team size clearable, just like a manually entered one.
        st.session_state.setdefault(key, defaults.seats or None)
        return st.number_input(
            "Team size (optional)",
            min_value=1,
            max_value=100000,
            value=None,
            step=1,
            key=key,
            placeholder="Number of people",
            help="Used to compare annual costs when seat prices and plan eligibility are verified.",
        )
    if name == "capability":
        return st.text_input(
            "Required capability",
            defaults.capability,
            key=key,
            placeholder="Optional feature or task",
            max_chars=100,
        )
    return st.checkbox(_FLAGS[name][0], value=getattr(defaults, name), key=key)


def _refinements(defaults: ResearchRequest, primary: tuple[str, ...]) -> dict[str, object]:
    with st.expander("Refine your research (optional)", key="refine_research"):
        values = {name: _setting(name, defaults) for name in primary}
        with st.expander("Advanced settings", type="compact", key="other_criteria"):
            for name in ("news_days", "seats", "capability", *_FLAGS):
                if name not in values:
                    values[name] = _setting(name, defaults)
    days = values["news_days"]
    assert isinstance(days, int)
    summary = [_window(days)]
    if values["seats"]:
        summary.append(f"Team of {values['seats']}")
    feature = str(values["capability"]).strip().replace("`", "′")
    summary.append(f"Requires `{feature}`" if feature else "No required capability")
    summary.extend(short for key, (_, short) in _FLAGS.items() if values[key])
    st.caption(" · ".join(summary))
    # A blank team size uses the existing unspecified value in requests and exports.
    values["seats"] = values["seats"] or 0
    return values


def scope_inputs(template: ResearchRequest | None) -> dict[str, object]:
    defaults = template or ResearchRequest()
    objective = st.selectbox(
        "What would you like to understand?",
        list(OBJECTIVES),
        index=list(OBJECTIVES).index(defaults.objective),
        key=draft_key("objective"),
        format_func=lambda value: _QUESTIONS[value][0],
    )
    _, guidance, primary = _QUESTIONS[objective]
    st.caption(guidance)
    first, second = st.columns(2, wrap=False)
    company = first.text_input(
        "Company",
        template.company if template else "",
        key=draft_key("company"),
        placeholder="Company name",
        max_chars=100,
        required=True,
        validate=(r"\S", "Enter a company name."),
        help="Add a product category or market to distinguish similar names.",
    )
    industry = second.text_input(
        "Product category",
        template.industry if template else "",
        key=draft_key("industry"),
        placeholder="Optional category",
        max_chars=120,
    )
    first, second = st.columns(2, wrap=False)
    audience = first.text_input(
        "Target customers",
        template.audience if template else "",
        key=draft_key("audience"),
        placeholder="Optional buyer group",
        max_chars=100,
    )
    region = second.text_input(
        "Market",
        template.region if template else "",
        key=draft_key("region"),
        placeholder="Country or region to assess"
        if objective == "market_entry"
        else "Optional country or region",
        max_chars=80,
    )
    values = _refinements(defaults, primary)
    if template:
        st.toggle("Keep copied settings if I change companies", key=draft_key("keep_copy"))
        st.caption("Leave this off to carry over only your edits when you enter a new company.")
    return dict(
        values, company=company, industry=industry, audience=audience, region=region, objective=objective
    )
