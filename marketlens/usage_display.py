"""Plain-text summaries for the running and completed research views."""

from decimal import Decimal
from math import ceil

from .models import Briefing, RunMetrics
from .runtime import RunControl, RunProgress


def _duration(seconds: int) -> str:
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes}m {seconds:02d}s" if minutes else f"{seconds}s"


def _amount(usd: Decimal) -> str:
    """Keep cents visible and avoid rounding a small nonzero cost down to zero."""
    if 0 < usd < Decimal("0.000001"):
        return "<0.000001"
    whole, fraction = f"{usd:,.6f}".split(".")
    return f"{whole}.{fraction.rstrip('0').ljust(2, '0')}"


def _cost(reading: RunProgress | RunMetrics) -> str:
    cap = reading.policy.limit_usd
    if reading.estimated_usd is not None:
        cost = f"Estimated cost USD {_amount(reading.estimated_usd)}"
        return f"{cost} of {_amount(cap)}" if cap is not None else cost

    # Unpriced searches or outstanding model calls leave the total unknown.
    parts = ["Estimate unavailable"]
    if reading.accounted_usd:
        parts.append(f"USD {_amount(reading.accounted_usd)} accounted for")
    if reading.held_usd:
        parts.append(f"USD {_amount(reading.held_usd)} reserved")
    if cap is not None:
        parts.append(f"Limit USD {_amount(cap)}")
    return " · ".join(parts)


def live_usage(control: RunControl, *, ai_limit: int | None = None) -> str:
    """Use the submitted AI ceiling, which depends on both the mode and maximum depth."""
    run = control.progress()
    label = "Context.dev requests" if run.policy.search_provider == "context" else "Searches"
    searches = f"{label} {run.searches}"
    if run.policy.search_limit is not None:
        searches += f"/{run.policy.search_limit}"
    calls = f"AI calls {run.model_calls}"
    if ai_limit is not None:
        calls += f"/{ai_limit}"
    time = run.stopped or f"{_duration(ceil(run.remaining))} remaining"
    return " · ".join([time, searches, calls, _cost(run)])


def final_usage(brief: Briefing) -> str:
    """Read the saved report's own metrics, never the settings of a new draft."""
    usage = brief.usage
    if not usage:
        return ""
    metrics = usage.metrics
    if metrics and metrics.policy.search_provider == "context":
        requests = f"{usage.searches} Context.dev request{'s' if usage.searches != 1 else ''}"
    else:
        requests = f"{usage.searches} search{'es' if usage.searches != 1 else ''}"
    calls = f"{usage.model_calls} AI call{'s' if usage.model_calls != 1 else ''}"
    if usage.simulated:
        return f"Simulated run · {requests} · {calls} · No provider requests"

    status = "Partial results" if usage.partial else "Completed"
    if metrics:
        elapsed = "<1s" if metrics.elapsed_ms < 1000 else _duration(round(metrics.elapsed_ms / 1000))
        status += f" in {elapsed}"
    return " · ".join([status, requests, calls, _cost(metrics) if metrics else "Estimate unavailable"])
