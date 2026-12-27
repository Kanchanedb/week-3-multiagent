"""Run-local I/O controls. No client, credential, prompt or raw response enters a report."""

import json
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextvars import copy_context
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from threading import Event, Lock, Thread
from time import monotonic
from typing import Literal, TypeVar

import httpx

from .models import CONTEXT_SCRAPE_LIMIT, RunMetrics, RunPolicy, Source, SourceKind
from .providers import SEARCH_LABELS, SearchProvider
from .trajectory import Trajectory

T = TypeVar("T")
Refresh = Literal["expired", "news", "all"]
TTL = {"discovery": 1800, "features": 7200, "pricing": 1800, "news": 600}
ZERO = Decimal(0)
MISSING_SEARCH_RATE = (
    "Your spending limit requires a Tavily rate. In Developer workspace → Billing settings, "
    "enter your account rate in “USD per basic search”."
)


def missing_search_rate(provider: SearchProvider) -> str:
    if provider == "context":
        return (
            "Your spending limit requires a Context.dev rate. In Developer workspace → Billing settings, "
            "enter your highest applicable rate in “USD per Context.dev credit”, including any burst premium."
        )
    if provider == "exa":
        return (
            "Your spending limit requires an Exa rate. In Developer workspace → Billing settings, "
            "enter your account rate in “USD per Exa search”."
        )
    return MISSING_SEARCH_RATE


def _context_credits(scrape: bool) -> int:
    """One page read, or a web search plus highlights."""
    return 1 if scrape else 2


class InterruptedRun(RuntimeError):
    """A controlled stop. Safe to show without exposing provider diagnostics."""


@dataclass(frozen=True)
class Entry:
    created: float
    day: date
    sources: tuple[Source, ...]


class EvidenceCache:
    """A bounded, in-memory cache owned by one Streamlit session."""

    def __init__(self, *, clock: Callable[[], float] = monotonic):
        self._clock = clock
        self._lock = Lock()
        self._entries: OrderedDict[str, Entry] = OrderedDict()

    def invalidate(self, prefix: str, refresh: Refresh) -> None:
        """Invalidate the whole target even if fresh discovery later fails."""
        if refresh == "expired":
            return
        with self._lock:
            for key, entry in list(self._entries.items()):
                if key.startswith(prefix) and refresh in ("all", entry.sources[0].kind):
                    del self._entries[key]

    def entry(self, sources: list[Source]) -> Entry:
        return Entry(self._clock(), date.today(), tuple(s.model_copy() for s in sources))

    def get(self, key: str, kind: SourceKind, refresh: Refresh) -> tuple[list[Source], int] | None:
        with self._lock:
            entry = self._entries.get(key)
            if not entry:
                return None
            age = self._clock() - entry.created
            if refresh in ("all", kind) or entry.day != date.today() or not 0 <= age < TTL[kind]:
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return [s.model_copy() for s in entry.sources], int(age)

    def put(self, key: str, entry: Entry) -> None:
        with self._lock:
            self._entries[key] = entry
            self._entries.move_to_end(key)
            while len(self._entries) > 96:
                self._entries.popitem(last=False)


@dataclass(frozen=True)
class RunProgress:
    """A single read of the shared budget, with pending reservations kept separate."""

    policy: RunPolicy
    remaining: float
    stopped: str
    searches: int
    model_calls: int
    estimated_usd: Decimal | None
    accounted_usd: Decimal
    held_usd: Decimal


class RunControl:
    """One shared ledger, cancellation signal and monotonic deadline for a single graph."""

    def __init__(
        self,
        policy: RunPolicy | None = None,
        *,
        cache: EvidenceCache | None = None,
        refresh: Refresh = "expired",
        clock: Callable[[], float] = monotonic,
    ):
        self.trajectory = Trajectory()
        self.policy = policy or RunPolicy()
        self.cache = cache
        self.refresh = refresh
        self.clock = clock
        self.started = self._last = clock()
        self._cancel = Event()
        self._overrun = False
        self._lock = Lock()
        self._closed = False
        self._reason = ""
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="marketlens-model")
        self._stages: dict[str, int] = {}
        self._spent = self._held = ZERO
        self._exa_total = ZERO
        self._router_total = ZERO
        self._router_receipts = 0
        self._priced = True
        self._searches = 0
        self._context_scrapes = 0
        self._context_pending = {False: 0, True: 0}
        self._keyless = self._credits = self._receipts = 0
        self._hits = self._oldest = 0
        self._reuse_until = self.started + min(TTL.values())
        self._input = self._output = self._reported = 0
        self.http_calls = 0
        self.tracks_http = False
        self._before: set[tuple[str, str]] = set()
        self._base_searches = self._base_models = 0
        self._pending: dict[str, Entry] = {}
        self._origins: list[tuple[Source, Source]] = []

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def remaining(self) -> float:
        return max(0.0, self.policy.deadline_seconds - (self.clock() - self.started))

    def _stop(self) -> str:
        if self._overrun:
            return (
                self._reason or "Reported usage exceeded the configured token bound. Further calls stopped."
            )
        if self._cancel.is_set():
            return "Research cancelled."
        if not self.remaining:
            return "Research deadline reached."
        if self._closed:
            return "Research has ended."
        return ""

    @property
    def stopped(self) -> bool:
        return bool(self._stop())

    @property
    def reason(self) -> str:
        return self._stop() or self._reason

    def check(self) -> None:
        if reason := self._stop():
            raise InterruptedRun(reason)

    def mark(self, stage: str) -> None:
        now = self.clock()
        self._stages[stage] = round((now - self._last) * 1000)
        self._last = now

    def hit(self, age: int, kind: SourceKind) -> None:
        with self._lock:
            self._hits += 1
            self._oldest = max(self._oldest, age)
            # Round down so whole-report reuse cannot extend a source lifetime.
            self._reuse_until = min(self._reuse_until, self.clock() + TTL[kind] - age - 1)

    def stage(self, key: str, pages: list[Source]) -> None:
        with self._lock:
            if pages and self.cache and not self.stopped:
                self._pending[key] = self.cache.entry(pages)

    def link_read(self, snippet: Source, page: Source) -> None:
        """A cited page also needs its originating search to be independently reusable."""
        if self.cache:
            with self._lock:
                self._origins.append((snippet, page))

    def publish(self, cited: list[Source]) -> None:
        """Retain only searches that contributed evidence. Preserve context for re-verification."""
        if not self.cache:
            return

        def identity(page: Source):
            return (page.kind, page.url, page.title, page.excerpt, page.published, page.scraped)

        used = {identity(page) for page in cited}
        with self._lock:
            used.update(identity(snippet) for snippet, page in self._origins if identity(page) in used)
            self._origins.clear()
            for key, entry in self._pending.items():
                if any(identity(page) in used for page in entry.sources):
                    self.cache.put(key, entry)
            self._pending.clear()

    def _reserve(self, amount: Decimal | None, provider: str) -> None:
        self.check()
        limit = self.policy.limit_usd
        if limit is not None and (amount is None or self._spent + self._held + amount > limit):
            if amount is not None or limit == 0:
                self._reason = f"{provider} blocked by the spending limit."
            elif provider in SEARCH_LABELS.values():
                self._reason = missing_search_rate(self.policy.search_provider or "tavily")
            else:
                self._reason = f"{provider} blocked because a rate or model context limit is missing."
            raise InterruptedRun(self._reason)
        if amount is None:
            self._priced = False

    def search(self, *, keyless: bool = False, scrape: bool = False) -> None:
        with self._lock:
            self.check()
            provider = self.policy.search_provider or "tavily"
            label = SEARCH_LABELS[provider]
            if type(scrape) is not bool:
                raise InterruptedRun("Invalid page read request.")
            if keyless and provider != "tavily":
                raise InterruptedRun(f"{label} requires an API key.")
            if self.policy.context_scrape and provider != "context":
                raise InterruptedRun("Page reads require Context.dev as the selected search provider.")
            if scrape and not self.policy.context_scrape:
                raise InterruptedRun("Context.dev page reads were not enabled for this run.")
            if scrape and self._context_scrapes >= CONTEXT_SCRAPE_LIMIT:
                raise InterruptedRun("Context.dev page read limit reached.")
            if self.policy.search_limit is not None and self._searches >= self.policy.search_limit:
                unit = "request" if provider == "context" else "search"
                self._reason = f"{label} {unit} limit reached."
                raise InterruptedRun(self._reason)
            amount = ZERO if keyless else self.policy.search_usd
            if provider == "context" and amount is not None:
                amount *= _context_credits(scrape)
            # Without a cap Exa can supply the estimate after the call.
            if provider == "exa" and self.policy.limit_usd is None and amount is None:
                amount = ZERO
            self._reserve(amount, label)
            # Include every attempted search, even when a response is lost.
            self._spent += amount or ZERO
            self._searches += 1
            self._keyless += int(keyless)
            if provider == "context":
                self._context_scrapes += int(scrape)
                self._context_pending[scrape] += 1

    def search_receipt(self, usage: object, *, scrape: bool = False) -> None:
        """Track reported search units separately from conservative spend estimates."""
        if (
            not isinstance(usage, dict)
            or type(scrape) is not bool
            or (scrape and self.policy.search_provider != "context")
        ):
            return
        if self.policy.search_provider == "exa":
            total = usage.get("total")
            if total is not None and type(total) in (int, float) and 0 <= total < float("inf"):
                receipt = Decimal(str(total))
                reserved = self.policy.search_usd or ZERO
                with self._lock:
                    self._exa_total += receipt
                    self._receipts += 1
                    self._spent += max(ZERO, receipt - reserved)
                    if self.policy.limit_usd is not None and receipt > reserved:
                        self._overrun = True
                        self._reason = "Exa reported more than the reserved amount. Further calls stopped."
            return
        credits = usage.get("credits")
        if type(credits) is int and credits >= 0:
            with self._lock:
                if self.policy.search_provider == "context":
                    # A missing or invalid receipt keeps the original reservation.
                    # A page receipt can never settle a web search or vice versa.
                    if not self._context_pending[scrape]:
                        return
                    self._context_pending[scrape] -= 1
                    delta = credits - _context_credits(scrape)
                    self._spent += delta * (self.policy.search_usd or ZERO)
                    if self.policy.limit_usd is not None and delta > 0:
                        self._overrun = True
                        self._reason = (
                            "Context.dev reported more credits than reserved. Further calls stopped."
                        )
                self._credits += credits
                self._receipts += 1

    def attempted(self) -> str:
        """Show attempts even when no evidence survived to create a report."""
        with self._lock:
            provider = self.policy.search_provider or "tavily"
            label = SEARCH_LABELS[provider]
            searches = self._searches - self._context_scrapes
            details = [f"{searches} search attempt{'s' if searches != 1 else ''}"]
            if provider == "context":
                details.append(
                    f"{self._context_scrapes} page read attempt{'s' if self._context_scrapes != 1 else ''}"
                )
            details.append(f"{self.http_calls} model request{'s' if self.http_calls != 1 else ''}")
            if self._searches:
                if self.policy.search_provider == "exa":
                    details.append(
                        f"Exa estimated USD {self._exa_total:f} ({self._receipts}/{self._searches} receipts)"
                        if self._receipts
                        else "Exa cost estimate unavailable"
                    )
                elif self._receipts:
                    unit = "credit" if self._credits == 1 else "credits"
                    details.append(
                        f"{label} reported {self._credits} {unit} ({self._receipts}/{self._searches} receipts)"
                    )
                else:
                    details.append(f"{label} credit usage unavailable")
            if self.http_calls:
                details.append(f"Model usage reports received ({self._reported}/{self.http_calls})")
            summary = " · ".join(details)
            if self._searches > self._keyless or self.http_calls:
                summary += ". Check provider billing for actual charges."
            return summary

    def _model_cost(self, inputs: int, outputs: int) -> Decimal | None:
        p = self.policy
        if p.input_per_million is None or p.output_per_million is None:
            return None
        return (inputs * p.input_per_million + outputs * p.output_per_million) / 1_000_000

    def request(self, request: httpx.Request, *, output_limit: int) -> None:
        """Reserve the configured full input context and enforced output ceiling atomically."""
        with self._lock:
            p = self.policy
            route = p.model_route
            label = route.label if route else "OpenAI"
            router = bool(route and route.router)
            amount = self._model_cost(p.context_tokens, output_limit) if p.context_tokens else None
            if p.limit_usd is not None or router:
                try:
                    payload = json.loads(request.content)
                    bound = payload["max_completion_tokens" if router else "max_output_tokens"]
                    if (
                        route
                        and router
                        and (
                            payload.get("model") != route.model
                            or payload.get("provider") != route.parameters()["provider"]
                            or "max_tokens" in payload
                            or payload.get("stream")
                            or payload.get("n", 1) != 1
                        )
                    ):
                        bound = None
                except (KeyError, ValueError, TypeError):
                    bound = None
                if type(bound) is not int or not 0 < bound <= output_limit:
                    self._reason = f"{label} blocked because the request lacks a verified output limit."
                    raise InterruptedRun(self._reason)
                if p.context_tokens and p.context_tokens < output_limit:
                    self._reason = (
                        f"{label} blocked because the configured context is below the output limit."
                    )
                    raise InterruptedRun(self._reason)
                self._reserve(amount, label)
            self.check()
            self.http_calls += 1
            self._held += amount or ZERO
            request.extensions["marketlens_router"] = router
            request.extensions["marketlens_hold"] = amount or ZERO
            request.extensions["marketlens_output"] = output_limit
            timeout = request.extensions.get("timeout", {})
            for key, value in timeout.items():
                timeout[key] = min(self.remaining, value) if value is not None else self.remaining

    def response(self, reply: httpx.Response) -> None:
        """Read token counts for the selected protocol. Retain unconfirmed reservations."""
        if not reply.is_success:
            return
        reply.read()
        try:
            usage = reply.json()["usage"]
            router = reply.request.extensions.get("marketlens_router", False)
            if router:
                inputs, outputs = usage["prompt_tokens"], usage["completion_tokens"]
            else:
                inputs, outputs = usage["input_tokens"], usage["output_tokens"]
        except (KeyError, TypeError, ValueError):
            return
        if any(type(n) is not int or n < 0 for n in (inputs, outputs)):
            return
        with self._lock:
            ext = reply.request.extensions
            if "marketlens_hold" not in ext:
                return
            hold = ext.pop("marketlens_hold")
            self._held -= hold
            self._input += inputs
            self._output += outputs
            self._reported += 1
            cost = self._model_cost(inputs, outputs)
            if router:
                charge = usage.get("cost")
                if type(charge) in (int, float) and 0 <= charge < float("inf"):
                    receipt = Decimal(str(charge))
                    self._router_total += receipt
                    self._router_receipts += 1
                    cost = max(cost or ZERO, receipt)
                    if self.policy.limit_usd is not None and receipt > hold:
                        self._overrun = True
                        self._reason = (
                            "OpenRouter reported more than the reserved amount. Further calls stopped."
                        )
            if cost is None:
                self._priced = False
            self._spent += cost or ZERO
            if self.policy.limit_usd is not None and (
                inputs > (self.policy.context_tokens or 0) or outputs > ext["marketlens_output"]
            ):
                self._overrun = True

    def wait_for(self, future: Future[T]) -> T:
        """Stop waiting for a slow provider without discarding completed siblings."""
        while not future.done():
            self.check()
            wait([future], timeout=min(0.1, self.remaining))
        return future.result()

    def invoke(self, call: Callable[[], T]) -> T:
        self.check()
        context = copy_context()

        def invoke_checked() -> T:
            self.check()
            return context.run(call)

        return self.wait_for(self._pool.submit(invoke_checked))

    def close(self, cleanup: Callable[[], None] | None = None) -> None:
        interrupted = self.stopped
        self._closed = True
        self._pending.clear()

        def drain():
            self._pool.shutdown(wait=True, cancel_futures=True)
            if cleanup:
                cleanup()

        if interrupted:
            self._pool.shutdown(wait=False, cancel_futures=True)
            Thread(target=drain, daemon=True).start()
        else:
            drain()

    def baseline(self, fields: set[tuple[str, str]], searches: int, models: int) -> None:
        self._before = fields
        self._base_searches = searches
        self._base_models = models

    def _estimate(self, models: int) -> Decimal | None:
        """Use the same completeness checks for live and final readings under the ledger lock."""
        if not self._priced or self._reported != models:
            return None
        if (
            self.policy.search_provider == "exa"
            and self.policy.search_usd is None
            and self._receipts < self._searches
        ):
            return None
        return self._spent

    def progress(self) -> RunProgress:
        with self._lock:
            return RunProgress(
                policy=self.policy,
                remaining=self.remaining,
                stopped=self._stop(),
                searches=self._searches,
                model_calls=self.http_calls,
                estimated_usd=self._estimate(self.http_calls),
                accounted_usd=self._spent,
                held_usd=self._held,
            )

    def metrics(self, fields: set[tuple[str, str]], searches: int, models: int) -> RunMetrics:
        with self._lock:
            exa = self.policy.search_provider == "exa"
            return RunMetrics(
                policy=self.policy,
                elapsed_ms=round((self.clock() - self.started) * 1000),
                stage_ms=self._stages,
                cache_hits=self._hits,
                oldest_hit_seconds=self._oldest,
                reuse_seconds=max(0, int(self._reuse_until - self.clock())),
                input_tokens=self._input,
                output_tokens=self._output,
                reported_calls=self._reported,
                router_cost_usd=self._router_total if models and self._router_receipts == models else None,
                exa_cost_usd=self._exa_total if exa and self._receipts else None,
                keyless_searches=self._keyless,
                context_scrapes=self._context_scrapes,
                search_receipts=self._receipts,
                search_credits=self._credits,
                estimated_usd=self._estimate(models),
                accounted_usd=self._spent,
                held_usd=self._held,
                stopped=self.reason,
                before_fields=len(self._before),
                after_fields=len(fields),
                added_fields=len(fields - self._before),
                lost_fields=len(self._before - fields),
                extra_searches=max(0, searches - self._base_searches),
                extra_model_calls=max(0, models - self._base_models),
            )
