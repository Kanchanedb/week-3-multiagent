"""Repeatable no-network comparison. Run from the project root with python -m benchmarks.offline."""

import argparse
import json
from datetime import date
from statistics import median
from threading import Lock
from time import perf_counter, sleep
from unittest.mock import patch

from marketlens.models import ResearchRequest
from marketlens.replay import ScriptedModel
from marketlens.runtime import EvidenceCache, RunControl
from marketlens.search import TavilyResearch, domain_for
from marketlens.workflow import run_research


def measure(mode: str, delay: float) -> dict:
    """Apply the same delay to every simulated provider attempt, including each model turn."""
    counts = {"searches": 0, "models": 0, "message_chars": 0}
    lock = Lock()
    incremental = mode in ("auto-news", "auto-reuse")
    cache = EvidenceCache()

    class MeasuredModel(ScriptedModel):
        def next_calls(self, messages, names):
            with lock:
                counts["models"] += 1
                counts["message_chars"] += sum(len(str(m.content)) for m in messages)
            sleep(delay)
            return super().next_calls(messages, names)

    def search(query, topic, **kwargs):
        with lock:
            counts["searches"] += 1
        sleep(delay)
        if "alternatives" in query or "vs competitors" in query:
            site = (
                "guide" if query.endswith("direct alternatives") or "alternatives to" in query else "review"
            )
            return {
                "results": [
                    {
                        "url": f"https://{site}.test/{name}",
                        "title": f"Asana vs {name}",
                        "content": (
                            f"{name} supports project management for small teams in the United States."
                            if site == "guide"
                            else f"Small teams in the US use {name} for task management."
                        ),
                    }
                    for name in ("ClickUp", "Trello", "Wrike")
                ]
            }
        name = query.split('"')[1]
        if targeted and name == "Asana" and "official" in query and "renewal rate schedule" not in query:
            return {"results": []}
        if topic == "news":
            return {
                "results": [
                    {
                        "url": f"https://{domain_for(name)}/news",
                        "title": f"{name} launches task boards",
                        "published_date": date.today().isoformat(),
                        "content": f"{name} updates task boards.",
                    }
                ]
            }
        price = "official" in query
        return {
            "results": [
                {
                    "url": "https://" + domain_for(name) + ("/pricing" if price else "/product"),
                    "title": name + (" pricing" if price else " product"),
                    "content": (
                        "Basic USD 5 per user per month billed annually."
                        if price
                        else f"{name} supports task scheduling with Gantt charts.\n"
                        f"{name} is a platform designed for small teams in the United States."
                    ),
                }
            ]
        }

    # The Auto gap case omits one offer from the first pass, then returns it to the scoped worker.
    targeted = mode == "auto-gap"
    req = (
        ResearchRequest(
            objective="strategy", detailed_recommendations=True, follow_up=True, max_depth="deepagents"
        )
        if targeted
        else ResearchRequest()
    )
    provider = TavilyResearch("offline-test", follow_up=targeted)
    with (
        patch("marketlens.search.TavilyClient.search", side_effect=search),
        patch("requests.Session.send", side_effect=AssertionError("Unexpected network request")),
        patch("httpx.Client.send", side_effect=AssertionError("Unexpected network request")),
    ):
        if incremental:
            warm = TavilyResearch("offline-test")
            try:
                run_research(req, "auto", research=warm, control=RunControl(cache=cache))
            finally:
                warm.close()
            counts.update(searches=0, models=0, message_chars=0)
        start = perf_counter()
        try:
            result = run_research(
                req,
                "auto" if targeted or incremental else mode,
                research=provider,
                deep_model=MeasuredModel(),
                control=RunControl(cache=cache, refresh="news" if mode == "auto-news" else "expired"),
            )
        finally:
            if hasattr(provider, "close"):
                provider.close()
        elapsed = perf_counter() - start
    usage = result.usage
    if not usage or not usage.metrics:
        raise RuntimeError("Missing stage measurements")
    if usage.searches != counts["searches"] or usage.model_calls != counts["models"]:
        raise RuntimeError("Recorded activity differs from simulated provider attempts")
    if not result.baseline or len(result.profiles) != 3:
        raise RuntimeError("Incomplete benchmark comparison")
    profiles = [result.baseline, *result.profiles]
    priced = [p.candidate.name for p in profiles if p.pricing]
    coverage = {
        "features": sum(bool(p.features) for p in profiles),
        "positioning": sum(bool(p.positioning) for p in profiles),
        "prices": len(priced),
        "news": sum(bool(p.news) for p in profiles),
    }
    # Pinned Quick Scan spends two searches on discovery, four on features and
    # two on pricing. Auto can execute a Quick path with the larger Standard budget.
    quick = mode == "tavily"
    if quick and (
        result.mode != "tavily"
        or usage.search_limit != 8
        or usage.searches != 8
        or usage.model_calls
        or usage.tool_calls
        or priced != ["Asana", "ClickUp"]
    ):
        raise RuntimeError("Unexpected Quick Scan allocation")
    expected = {"features": 4, "positioning": 4, "prices": 2 if quick else 4, "news": 0 if quick else 4}
    if coverage != expected or usage.metrics.after_fields != sum(expected.values()) or usage.partial:
        raise RuntimeError("Incomplete benchmark evidence")
    if mode == "auto" and (counts["models"] or result.mode != "tavily"):
        raise RuntimeError("Unexpected Auto escalation")
    if targeted and (
        counts["searches"] != 15 or usage.delegations != {"company-research": 1, "comparative-analysis": 1}
    ):
        raise RuntimeError("Auto did not isolate the one missing offer")
    if mode in ("deepagents", "auto-gap") and (
        usage.delegations.get("comparative-analysis") != 1
        or "comparison specialist selected" not in result.methodology
    ):
        raise RuntimeError("Comparison specialist did not finish")
    m = usage.metrics
    if incremental and (
        m.cache_hits != (10 if mode == "auto-news" else 14) or counts["searches"] != 14 - m.cache_hits
    ):
        raise RuntimeError("Unexpected cache or refresh boundary")
    return {
        **counts,
        **coverage,
        "cache_hits": m.cache_hits,
        "added_fields": m.added_fields,
        "covered_fields": m.after_fields,
        "elapsed_ms": round(1000 * elapsed),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay-ms", type=int, default=75)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    if not 0 <= args.delay_ms <= 5000 or not 1 <= args.runs <= 100:
        parser.error("Use 0–5000 ms and 1–100 runs.")
    for mode in ("auto", "tavily", "auto-news", "auto-reuse", "auto-gap", "deepagents"):
        measure(mode, 0)  # Warm up imports and runtime caches.
        series = [measure(mode, args.delay_ms / 1000) for _ in range(args.runs)]
        print(
            json.dumps(
                {
                    "mode": mode,
                    "simulated_delay_ms": args.delay_ms,
                    "runs": args.runs,
                    "medians": {k: median(row[k] for row in series) for k in series[0]},
                }
            )
        )


if __name__ == "__main__":
    main()
