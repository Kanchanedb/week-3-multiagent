"""Exercise the pinned release's real form in isolation, stopping at the local Submission."""

from __future__ import annotations

from typing import Any

FORM = """
import streamlit as st
from marketlens.controls import research
submission = research()
if submission:
    st.session_state["captured_scope"] = submission.request.model_dump(mode="json")
"""


def scope_test(brief: Any, case_id: str) -> dict:
    from streamlit.testing.v1 import AppTest

    if not brief or case_id not in {"W4-04", "W4-18", "W4-28"}:
        return {}
    app = AppTest.from_string(FORM, default_timeout=15)
    app.session_state["briefing"] = brief
    app.run()

    def button(name):
        return next(b for b in app.button if b.label == name)

    def edit(name):
        return next(t for t in app.text_input if t.label == name)

    button("Use this scope").click().run()
    copied = edit("Company").value == brief.request.company
    industry = "industrial heat pumps" if case_id == "W4-18" else "commercial heat pumps"
    edit("Product category").set_value(industry)
    if case_id == "W4-18":
        edit("Market").set_value("")
    if case_id == "W4-04":
        edit("Target customers").set_value("commercial buildings")
    # This isolated harness has no dispatch code. Only the form's return value is collected.
    button("Run live research").click().run()
    if app.exception:
        raise RuntimeError(f"Scope check crashed for {case_id}")
    changed = app.session_state["captured_scope"]
    return {
        "copied_company": copied,
        "edited_industry": changed.get("industry"),
        "edited_audience": changed.get("audience"),
        "category_override": copied
        and changed.get("company") == brief.request.company
        and changed.get("industry") == industry,
        "audience_override": changed.get("audience") == "commercial buildings",
        "region_cleared": changed.get("region") == "",
    }
