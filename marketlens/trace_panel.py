"""Local inspection of an observed research run. No research or model access."""

import json
from html import escape

import streamlit as st

_STATES = {"pass": "Passed", "skip": "Skipped", "fail": "Failed", "warn": "Review"}
_TABS = ["Trajectory checks", "Retrieval quality", "Event timeline"]


def _pct(number: float | None) -> str:
    return "—" if number is None else f"{number:g}%"


def _table(labels: list[str], rows: list[list[str]]) -> None:
    headers = "".join(f'<th scope="col">{escape(label)}</th>' for label in labels)
    body = []
    for row in rows:
        cells = "".join(
            f'<td data-label="{escape(label)}">{escape(value)}</td>'
            for label, value in zip(labels, row, strict=True)
        )
        body.append(f"<tr>{cells}</tr>")
    st.html(
        f'<div class="ml"><div class="compare"><table><thead><tr>{headers}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div></div>"
    )


def _quality(scores: dict) -> None:
    if rows := scores.get("workers"):
        _table(
            [
                "Actor",
                "Scope",
                "Model calls",
                "Tools",
                "Rejected",
                "Failed",
                "Lookups",
                "Subject match",
                "Retention",
                "Contributing attempts",
            ],
            [
                [
                    row["actor"],
                    row["subject"] or "Run",
                    str(row["model_calls"]),
                    str(row["tool_calls"]),
                    str(row["rejected_tools"]),
                    str(row["failed_tools"]),
                    str(row["queries"]),
                    _pct(row["subject_match_pct"]),
                    _pct(row["retention_pct"]),
                    _pct(row.get("contribution_pct")),
                ]
                for row in rows
            ],
        )
        merged = sum(row.get("coalesced", 0) for row in rows)
        if merged:
            st.caption(f"Combined {merged} redundant proposals before dispatch. Only executed tools count.")
        st.caption(
            "Rejected and failed counts refer to tools. Direct graph lookups appear separately. "
            "Workers without lookups have no retrieval percentages."
        )
    if not scores.get("queries"):
        st.caption("No lookups recorded for this run.")
        return
    st.caption(
        f"{scores['queries']} lookups · {scores['page_reads']} page reads included · "
        f"{scores['cache_hits']} cache hits · {scores['empty']} empty · "
        f"{scores['failed']} failed · {scores['blocked']} blocked"
    )
    st.markdown(
        "**Subject match** measures how often a result names the assigned company. "
        "**Retention** measures how many distinct passages reached the source register. "
        "**Contributing attempts** shows the share of provider attempts that first returned a "
        "retained passage for this company and topic. A dash means the score is unavailable."
    )
    st.caption("These measures help locate evidence gaps. Precision and recall require labeled sources.")
    for label, group in (("Agent", "by_agent"), ("Subject", "by_subject")):
        if group not in scores:
            continue
        entries = list(scores[group].items())
        if group == "by_subject":
            entries.append(("Overall", scores))
        _table(
            [label, "Lookups", "Results", "Subject match", "Retained / unique", "Retention"],
            [
                [
                    key or "Unassigned",
                    str(row["queries"]),
                    str(row["returned"]),
                    _pct(row["subject_match_pct"]),
                    f"{row['used']} / {row['unique']}" if row["used"] is not None else "—",
                    _pct(row["retention_pct"]),
                ]
                for key, row in entries
            ],
        )


def _timeline(snapshot: dict) -> None:
    events = snapshot["events"]
    index = {row["event_id"]: row for row in snapshot["retrieval"].get("by_query", [])}
    if not events:
        st.caption("The request stopped before the first recorded step.")
        return
    groups = list(dict.fromkeys(e["kind"] for e in events))
    choice = st.selectbox("Event type", ["All", *groups], key="events_" + snapshot["run_id"])
    selected = [e for e in events if choice == "All" or e["kind"] == choice]
    labels = {f"#{e['id']} · {e['name']} · {e['subject'] or 'Run'}": e for e in selected}
    pick = st.selectbox("Inspect step", list(labels), key="pick_" + snapshot["run_id"] + "_" + choice)
    inspected = labels[pick]
    if inspected["id"] in index:
        inspected = {**inspected, "quality": index[inspected["id"]]}
    if decisions := inspected["details"].get("candidate_decisions"):
        _table(
            ["Candidate", "Decision", "Reason", "Source IDs"],
            [
                [row["name"], row["decision"], row["reason"], ", ".join(row["source_ids"])]
                for row in decisions
            ],
        )
    st.json(inspected, expanded=2)
    rows = []
    for event in selected:
        info = event["details"]
        result = event["status"]
        if blocked := info.get("suspicious_source_ids"):
            result += f" · Suspicious results blocked ({len(blocked)})"
        if entry := index.get(event["id"]):
            result += f" · {entry['returned']} results · {_pct(entry['subject_match_pct'])} match · {_pct(entry['retention_pct'])} retained"
        summary = info.get("query") or info.get("reason") or info.get("args") or ""
        if isinstance(summary, dict):
            summary = " · ".join(f"{k} = {v}" for k, v in summary.items() if v is not None)
        label = f"{event['kind']} · {event['name']}"
        if summary:
            label += f" — {summary}"
        rows.append(
            [
                f"#{event['id']} · {event['start_ms']:,.1f} ms",
                event["subject"] or "Run",
                label,
                f"{event['duration_ms']:,.1f} ms",
                result,
            ]
        )
    _table(["Start", "Subject", "Step and arguments", "Duration", "Outcome"], rows)
    st.caption(
        "Steps start in the order shown. Parallel durations overlap. The JSON includes parent IDs, "
        "source IDs and handoff details."
    )


@st.fragment
def trajectory_panel(snapshot: dict | None) -> None:
    label = "**Agent evals** · " + " · ".join(_TABS)
    icon = ":material/timeline:"
    if not snapshot:
        with st.expander(f"{label} :gray-badge[No trace]", icon=icon):
            st.caption(
                "This briefing has no recorded trace. Choose **Offline runs · Asana → Replay Deep Agents** "
                "to inspect an example without using API credits."
            )
        return
    flagged = sum(c["status"] in ("fail", "warn") for c in snapshot["checks"])
    label += f" :blue-badge[{len(snapshot['events'])} events]"
    if flagged:
        label += f" :orange-badge[{flagged} to review]"
    panel = st.expander(label, icon=icon, key="trace_" + snapshot["run_id"], on_change="rerun")
    if not panel.open:
        return
    with panel:
        origin = "Offline replay" if snapshot["simulated"] else "Live research"
        st.caption(
            f"{origin} · {snapshot['status']} · {snapshot['elapsed_ms'] / 1000:.2f} s · "
            f"Run `{snapshot['run_id'][:12]}`"
        )
        checks, quality, timeline = st.tabs(_TABS)
        with checks:
            _table(
                ["Check", "Status", "Observation"],
                [[row["name"], _STATES[row["status"]], row["detail"]] for row in snapshot["checks"]],
            )
        with quality:
            _quality(snapshot["retrieval"])
        with timeline:
            _timeline(snapshot)
        st.caption(
            "Trace files include validated research inputs, query terms and evidence IDs. Review before sharing."
        )
        st.download_button(
            "Download trajectory",
            json.dumps(snapshot, indent=2, ensure_ascii=False),
            f"marketlens-trajectory-{snapshot['run_id'][:12]}.json",
            "application/json",
            on_click="ignore",
        )
