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

from .models import RunMetrics, RunPolicy, Source, SourceKind

T = TypeVar("T")
Refresh = Literal["expired", "news", "all"]
TTL = {"discovery": 1800, "features": 7200, "pricing": 1800, "news": 600}
ZERO = Decimal(0)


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
        self._priced = True
        self._searches = 0
        self._keyless = self._credits = self._receipts = 0
        self._hits = self._oldest = 0
        self._reuse_until = self.started + min(TTL.values())
        self._input = self._output = self._reported = 0
        self.http_calls = 0
        self.tracks_http = False
        self._before: set[tuple[str, str]] = set()
        self._base_searches = self._base_models = 0
        self._pending: dict[str, Entry] = {}

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def remaining(self) -> float:
        return max(0.0, self.policy.deadline_seconds - (self.clock() - self.started))

    def _stop(self) -> str:
        if self._overrun:
            return "Reported usage exceeded the configured token bound. Further calls stopped."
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

    def publish(self, cited: list[Source]) -> None:
        """Retain only searches that contributed evidence. Preserve context for re-verification."""
        if not self.cache:
            return

        def identity(page: Source):
            return (page.kind, page.url, page.title, page.excerpt, page.published)

        used = {identity(page) for page in cited}
        with self._lock:
            for key, entry in self._pending.items():
                if any(identity(page) in used for page in entry.sources):
                    self.cache.put(key, entry)
            self._pending.clear()

    def _reserve(self, amount: Decimal | None, provider: str) -> None:
        self.check()
        limit = self.policy.limit_usd
        if limit is not None and (amount is None or self._spent + self._held + amount > limit):
            self._reason = (
                f"{provider} blocked by the spending limit."
                if amount is not None or limit == 0
                else f"{provider} blocked because a rate or model context limit is missing."
            )
            raise InterruptedRun(self._reason)
        if amount is None:
            self._priced = False

    def search(self, *, keyless: bool = False) -> None:
        with self._lock:
            amount = ZERO if keyless else self.policy.search_usd
            self._reserve(amount, "Tavily")
            # Include every attempted search, even when a response is lost.
            self._spent += amount or ZERO
            self._searches += 1
            self._keyless += int(keyless)

    def search_receipt(self, usage: object) -> None:
        """Track reported search units separately from conservative spend estimates."""
        credits = usage.get("credits") if isinstance(usage, dict) else None
        if type(credits) is int and credits >= 0:
            with self._lock:
                self._credits += credits
                self._receipts += 1

    def attempted(self) -> str:
        """Show attempts even when no evidence survived to create a report."""
        with self._lock:
            return (
                f"{self._searches} search attempts · {self.http_calls} model requests · "
                f"Provider usage received for {self._reported} calls. "
                "Check provider billing for any dispatched requests."
            )

    def _model_cost(self, inputs: int, outputs: int) -> Decimal | None:
        p = self.policy
        if p.input_per_million is None or p.output_per_million is None:
            return None
        return (inputs * p.input_per_million + outputs * p.output_per_million) / 1_000_000

    def request(self, request: httpx.Request, *, output_limit: int) -> None:
        """Reserve the configured full input context and enforced output ceiling atomically."""
        with self._lock:
            p = self.policy
            amount = self._model_cost(p.context_tokens, output_limit) if p.context_tokens else None
            if p.limit_usd is not None:
                try:
                    bound = json.loads(request.content)["max_output_tokens"]
                except (KeyError, ValueError, TypeError):
                    bound = None
                if type(bound) is not int or not 0 < bound <= output_limit:
                    self._reason = "OpenAI blocked because the request lacks a verified output limit."
                    raise InterruptedRun(self._reason)
                if p.context_tokens and p.context_tokens < output_limit:
                    self._reason = "OpenAI blocked because the configured context is below the output limit."
                    raise InterruptedRun(self._reason)
                self._reserve(amount, "OpenAI")
            self.check()
            self.http_calls += 1
            self._held += amount or ZERO
            request.extensions["marketlens_hold"] = amount or ZERO
            request.extensions["marketlens_output"] = output_limit
            timeout = request.extensions.get("timeout", {})
            for key, value in timeout.items():
                timeout[key] = min(self.remaining, value) if value is not None else self.remaining

    def response(self, reply: httpx.Response) -> None:
        """Read only the non-streamed Responses usage totals. Retain unconfirmed reservations."""
        if not reply.is_success:
            return
        reply.read()
        try:
            usage = reply.json()["usage"]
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

    def metrics(self, fields: set[tuple[str, str]], searches: int, models: int) -> RunMetrics:
        with self._lock:
            known = self._priced and self._reported == models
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
                keyless_searches=self._keyless,
                search_receipts=self._receipts,
                search_credits=self._credits,
                estimated_usd=self._spent if known else None,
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
