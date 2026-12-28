"""Serializable handoffs between the research agents and the briefing reader."""

import re
from datetime import date
from decimal import Decimal
from typing import Literal
from urllib.parse import parse_qsl, urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .providers import ROUTER_CONTEXT, ROUTER_RATES, ModelRoute, SearchProvider

QUESTIONS = (
    "Who are we really competing against?",
    "Why would customers choose them over us?",
    "What is changing, and what should we do about it?",
)


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


Depth = Literal["tavily", "openai", "deepagents"]
RequestedMode = Literal["auto", "tavily", "openai", "deepagents"]
Objective = Literal["landscape", "comparison", "market_entry", "strategy", "monitoring"]
DEPTHS: dict[Depth, str] = {
    "tavily": "Quick Scan",
    "openai": "Standard Research",
    "deepagents": "Deep Research",
}
SEARCH_LIMITS: dict[Depth, int] = {"tavily": 8, "openai": 15, "deepagents": 25}
CONTEXT_SCRAPE_LIMIT = 2
Relationship = Literal["direct", "indirect", "emerging", "potential", "unclassified"]
OBJECTIVES: dict[Objective, str] = {
    "landscape": "Competitive landscape",
    "comparison": "Product and pricing comparison",
    "market_entry": "Market entry",
    "strategy": "Strategic decision",
    "monitoring": "Market monitoring",
}


class RouteInfo(Record):
    requested: RequestedMode
    ceiling: Depth
    suggested: Depth
    executed: Depth
    score: int = Field(ge=0, le=14)
    signals: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(min_length=1)
    gaps: list[str] = Field(default_factory=list)
    conflict_ids: dict[str, list[str]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_route(self):
        levels = list(DEPTHS)
        if levels.index(self.executed) > levels.index(self.ceiling):
            raise ValueError("Executed depth exceeded the permitted ceiling")
        if self.requested != "auto" and self.requested != self.ceiling:
            raise ValueError("Manual mode must set the run ceiling")
        return self


class ResearchRequest(Record):
    objective: Objective = "landscape"
    max_depth: Depth = "openai"
    emerging_market: bool = False
    complex_pricing: bool = False
    multiple_markets: bool = False
    detailed_recommendations: bool = False
    company: str = Field(default="Asana", min_length=1, max_length=100)
    industry: str = Field(default="project management software", max_length=120)
    audience: str = Field(default="small teams", max_length=100)
    region: str = Field(default="United States", max_length=80)
    seats: int = Field(default=0, ge=0, le=100000)
    capability: str = Field(default="", max_length=100)
    follow_up: bool = False
    news_days: int = Field(default=30, ge=1, le=365)

    @model_validator(mode="before")
    @classmethod
    def explicit_company(cls, data):
        """The zero-argument example's assumptions never follow a submitted company."""
        if isinstance(data, dict) and "company" in data:
            return {"industry": "", "audience": "", "region": "", **data}
        return data


SourceKind = Literal["discovery", "pricing", "features", "news"]
Confidence = Literal["strong", "moderate", "weak", "unrated"]
ReportMode = Literal["sample", "tavily", "openai", "deepagents"]
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z-]{1,62}")
_PRIVATE_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".arpa")
_SECRET_KEYS = {
    "token",
    "accesstoken",
    "apikey",
    "secret",
    "signature",
    "password",
    "authorization",
    "xamzsignature",
}


class Source(Record):
    id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=1)
    url: str
    excerpt: str = ""
    kind: SourceKind
    published: date | None = None
    scraped: bool = Field(default=False, strict=True, exclude_if=lambda value: not value)

    @field_validator("url")
    @classmethod
    def public_link(cls, value: str) -> str:
        parts = urlsplit(value)
        host = (parts.hostname or "").rstrip(".").lower()
        # These are links for a human reader. Never connect to them to probe validity.
        if (
            parts.scheme not in {"http", "https"}
            or not _HOST.fullmatch(host)
            or host.endswith(_PRIVATE_SUFFIXES)
            or parts.username is not None
            or parts.password is not None
            or parts.port == 0
            or "\\" in value
            or len(value) > 4096
            or not value.isprintable()
            or any(c.isspace() for c in value)
        ):
            raise ValueError("Expected a public HTTP or HTTPS link")
        for key, _ in parse_qsl(parts.query, keep_blank_values=True):
            if re.sub("[^a-z0-9]", "", key.lower()) in _SECRET_KEYS:
                raise ValueError("Sensitive query parameters are prohibited in citations")
        return value


class SemanticEvidence(Record):
    """Quoted discovery tasks supporting a model's inference about buyer overlap."""

    target_task: str = Field(min_length=1, max_length=120)
    target_source_id: str
    rival_task: str = Field(min_length=1, max_length=72)
    rival_source_ids: list[str] = Field(min_length=1, max_length=3)

    def explanation(self, rival: str, target: str, relationship: Relationship) -> list[tuple[str, list[str]]]:
        conclusion = (
            "may meet the same buyer need through different approaches."
            if relationship == "indirect"
            else "appear to address the same buyer need."
        )
        return [
            (f"Semantic review — {rival}’s “{self.rival_task}”", self.rival_source_ids),
            (f"and {target}’s “{self.target_task}”", [self.target_source_id]),
            (conclusion, []),
        ]


class Candidate(Record):
    name: str = Field(min_length=1)
    domain: str = ""
    reason: str = Field(min_length=1)
    confidence: Confidence = "unrated"
    source_ids: list[str] = Field(default_factory=list)
    domain_source_ids: list[str] = Field(default_factory=list, exclude_if=lambda v: not v)
    unconfirmed_scope: list[str] = Field(default_factory=list, exclude_if=lambda v: not v)
    relationship: Relationship = Field(default="unclassified", exclude_if=lambda v: v == "unclassified")
    relationship_reason: str = Field(default="", exclude_if=lambda v: not v)
    semantic_evidence: SemanticEvidence | None = Field(default=None, exclude_if=lambda v: v is None)


class Claim(Record):
    text: str = Field(min_length=1)
    source_ids: list[str] = Field(min_length=1)


class Terms(Record):
    plan: str = ""
    unit: str = ""
    currency: str = ""
    region: str = ""
    cadence: str = ""
    quantity: str = ""
    promotion: str = ""
    capability: str = ""


class Requirement(Record):
    """Scope the status to one requested capability, independent of model selection."""

    status: Literal["supported", "unsupported", "unverified", "conflicting"]
    evidence: list[Claim] = Field(default_factory=list, max_length=2)

    @model_validator(mode="after")
    def check_proof(self):
        expected = {"unverified": 0, "unsupported": 1, "supported": 1, "conflicting": 2}
        if len({claim.text.casefold() for claim in self.evidence}) != expected[self.status]:
            raise ValueError("A capability finding requires a distinct cited passage for each side")
        return self


class Profile(Record):
    candidate: Candidate
    pricing: Claim | None = None
    terms: Terms = Field(default_factory=Terms)
    comparability: str = ""
    advantage: Claim | None = None
    limitation: Claim | None = None
    requirement: Requirement | None = Field(default=None, exclude_if=lambda value: value is None)
    features: list[Claim] = Field(default_factory=list)
    positioning: Claim | None = None
    analyst_fit: Claim | None = Field(default=None, exclude_if=lambda value: value is None)
    news: list[Claim] = Field(default_factory=list)


class AnnualCost(Record):
    name: str
    usd: float = Field(ge=0, allow_inf_nan=False)
    source_id: str


STANDARD_OUTPUT_TOKENS = 1200
DEEP_OUTPUT_TOKENS = 1600
DEEP_MODEL_LIMIT = 36
DEEP_TOOL_LIMIT = 48
DEEP_TURN_LIMIT = 6


def model_limit(mode: RequestedMode, ceiling: Depth) -> int:
    """Maximum attempts for the selected provider path, including unsuccessful calls."""
    path = ceiling if mode == "auto" else mode
    if path == "deepagents":
        return DEEP_MODEL_LIMIT
    if path == "openai":
        # One discovery pass, then synthesis and (in manual Standard) up to four profiles.
        return 2 if mode == "auto" else 6
    return 0


class RunPolicy(Record):
    """Optional contract rates in USD. The input bound is supplied by the operator."""

    model_config = ConfigDict(frozen=True)
    model_route: ModelRoute | None = Field(default=None, exclude_if=lambda v: v is None)
    search_provider: SearchProvider | None = Field(default=None, exclude_if=lambda v: v is None)
    context_scrape: bool = Field(default=False, strict=True, exclude_if=lambda v: not v)
    search_limit: int | None = Field(default=None, ge=3, le=25, strict=True, exclude_if=lambda v: v is None)
    deadline_seconds: int = Field(default=120, ge=1, le=900)
    limit_usd: Decimal | None = Field(default=None, ge=0, le=10000, decimal_places=6)
    search_usd: Decimal | None = Field(default=None, gt=0, le=100, decimal_places=6)
    input_per_million: Decimal | None = Field(default=None, gt=0, le=10000, decimal_places=6)
    output_per_million: Decimal | None = Field(default=None, gt=0, le=10000, decimal_places=6)
    context_tokens: int | None = Field(default=None, ge=1, le=10000000)

    @model_validator(mode="after")
    def check_context_scrape(self):
        if self.context_scrape and self.search_provider != "context":
            raise ValueError("Page reads require Context.dev as the selected search provider.")
        return self

    def for_model(self, route: ModelRoute) -> "RunPolicy":
        if not route.router:
            return self.model_copy(update={"model_route": route})
        rates = ROUTER_RATES[route.model]
        return self.model_copy(
            update={
                "model_route": route,
                "input_per_million": rates.prompt,
                "output_per_million": rates.completion,
                "context_tokens": ROUTER_CONTEXT,
            }
        )


class RunMetrics(Record):
    policy: RunPolicy
    elapsed_ms: int = Field(ge=0)
    stage_ms: dict[str, int]
    cache_hits: int = Field(ge=0)
    oldest_hit_seconds: int = Field(ge=0)
    reuse_seconds: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    reported_calls: int = Field(ge=0)
    router_cost_usd: Decimal | None = Field(default=None, ge=0, exclude_if=lambda v: v is None)
    exa_cost_usd: Decimal | None = Field(default=None, ge=0, exclude_if=lambda v: v is None)
    keyless_searches: int = Field(default=0, ge=0)
    context_scrapes: int = Field(
        default=0, ge=0, le=CONTEXT_SCRAPE_LIMIT, strict=True, exclude_if=lambda v: not v
    )
    search_receipts: int = Field(default=0, ge=0)
    search_credits: int = Field(default=0, ge=0)
    estimated_usd: Decimal | None = Field(default=None, ge=0)
    accounted_usd: Decimal = Field(ge=0)
    held_usd: Decimal = Field(default=Decimal(0), ge=0)
    stopped: str = ""
    before_fields: int = Field(ge=0)
    after_fields: int = Field(ge=0)
    added_fields: int = Field(ge=0)
    lost_fields: int = Field(ge=0)
    extra_searches: int = Field(ge=0)
    extra_model_calls: int = Field(ge=0)

    @model_validator(mode="after")
    def check_context_activity(self):
        if self.context_scrapes and (
            self.policy.search_provider != "context" or not self.policy.context_scrape
        ):
            raise ValueError("Page reads require permission in the Context.dev run policy.")
        if self.policy.search_provider == "context" and self.keyless_searches:
            raise ValueError("Context.dev requires an API key.")
        return self


class AgentUsage(Record):
    metrics: RunMetrics | None = Field(default=None, exclude_if=lambda v: v is None)
    simulated: bool = False
    partial: bool = False
    model_calls: int = Field(ge=0, le=DEEP_MODEL_LIMIT)
    model_limit: int = Field(default=DEEP_MODEL_LIMIT, ge=0, le=DEEP_MODEL_LIMIT)
    searches: int = Field(ge=0, le=25)
    search_limit: int = Field(ge=0, le=25)
    tool_calls: int = Field(ge=0, le=DEEP_TOOL_LIMIT)
    tool_limit: int = Field(default=DEEP_TOOL_LIMIT, ge=0, le=DEEP_TOOL_LIMIT)
    delegations: dict[str, int] = Field(default_factory=dict)
    notes: int = Field(ge=0)

    @model_validator(mode="after")
    def check_limits(self):
        if (
            self.model_calls > self.model_limit
            or self.searches > self.search_limit
            or self.tool_calls > self.tool_limit
        ):
            raise ValueError("Reported activity exceeds the run budget")
        m = self.metrics
        if m and (
            (m.policy.search_limit is not None and self.search_limit > m.policy.search_limit)
            or m.reported_calls > self.model_calls
            or m.search_receipts > self.searches
            or m.keyless_searches > self.searches
            or m.context_scrapes > self.searches
            or (m.search_credits and not m.search_receipts)
            or (m.policy.search_provider == "exa" and (m.search_credits or m.keyless_searches))
            or (m.exa_cost_usd is not None and (m.policy.search_provider != "exa" or not m.search_receipts))
            or m.extra_model_calls > self.model_calls
            or m.extra_searches > self.searches
            or m.before_fields + m.added_fields - m.lost_fields != m.after_fields
        ):
            raise ValueError("Run measurements disagree with provider activity or evidence coverage")
        return self


class Briefing(Record):
    questions: tuple[str, str, str] = QUESTIONS
    request: ResearchRequest
    as_of: date
    mode: ReportMode
    usage: AgentUsage | None = None
    routing: RouteInfo | None = None
    headline: str
    summary: str
    counterpoint: str
    action: str
    baseline: Profile | None = None
    summary_ids: list[str] = Field(default_factory=list)
    counterpoint_ids: list[str] = Field(default_factory=list)
    action_ids: list[str] = Field(default_factory=list)
    change_trigger: str = ""
    change_ids: list[str] = Field(default_factory=list)
    methodology: str = ""
    comparison_notes: list[Claim] = Field(default_factory=list, exclude_if=lambda v: not v)
    discovery_notes: list[str] = Field(default_factory=list, exclude_if=lambda v: not v)
    alias_refs: list[str] = Field(default_factory=list, exclude_if=lambda v: not v)
    inferred_category: str = Field(default="", exclude_if=lambda v: not v)
    assumptions: list[str] = Field(default_factory=list)
    profiles: list[Profile] = Field(max_length=3)
    sources: list[Source]
    warnings: list[str] = Field(default_factory=list)
    annual_costs: list[AnnualCost] = Field(default_factory=list)

    @property
    def offering_refs(self) -> list[str]:
        """Show target evidence without relabelling a buyer-supplied category as an inference."""
        if not self.request.industry or not self.baseline:
            return []
        ids = set(self.baseline.candidate.source_ids)
        return [s.id for s in self.sources if s.kind == "discovery" and s.id in ids]

    @property
    def category_refs(self) -> list[str]:
        """Only target passages containing the actual category can support the inference."""
        if not self.baseline or self.request.industry or not self.inferred_category:
            return []
        target = self.baseline.candidate
        ids = set(target.domain_source_ids + target.source_ids)
        return [
            s.id
            for s in self.sources
            if s.id in ids
            and s.kind == "discovery"
            and self.inferred_category.casefold() in (s.title + "\n" + s.excerpt).casefold()
        ]

    @model_validator(mode="after")
    def validate_links(self):
        # Legacy briefings omit a baseline. Their original citations still resolve.
        if self.routing and self.routing.executed != self.mode:
            raise ValueError("Report mode must match the executed research depth")
        indexed = {s.id: s for s in self.sources}
        if len(indexed) != len(self.sources):
            raise ValueError("Duplicate source ID")
        if self.baseline and self.baseline.candidate.name.casefold() != self.request.company.casefold():
            raise ValueError("Baseline must be the requested target")
        if self.inferred_category and not self.category_refs:
            raise ValueError(
                "An inferred category requires a matching target citation and an empty input category"
            )
        names = [self.request.company.casefold()] + [p.candidate.name.casefold() for p in self.profiles]
        if len(names) != len(set(names)):
            raise ValueError("Ranked companies must be distinct and exclude the baseline")
        refs = [
            *self.summary_ids,
            *self.counterpoint_ids,
            *self.action_ids,
            *self.change_ids,
            *self.alias_refs,
            *(ref for note in self.comparison_notes for ref in note.source_ids),
        ]
        for p in [self.baseline, *self.profiles]:
            if p is None:
                continue
            refs.extend(p.candidate.source_ids)
            refs.extend(p.candidate.domain_source_ids)
            if overlap := p.candidate.semantic_evidence:
                if p is self.baseline or len(set(overlap.rival_source_ids)) != len(overlap.rival_source_ids):
                    raise ValueError("Semantic evidence requires a rival and distinct comparison citations")
                for ref, task in [
                    (overlap.target_source_id, overlap.target_task),
                    *((ref, overlap.rival_task) for ref in overlap.rival_source_ids),
                ]:
                    if (
                        ref not in p.candidate.source_ids
                        or ref not in indexed
                        or indexed[ref].kind != "discovery"
                        or task.casefold()
                        not in (indexed[ref].title + "\n" + indexed[ref].excerpt).casefold()
                    ):
                        raise ValueError(
                            "A semantic match needs both quoted tasks in its discovery citations"
                        )
            if p.requirement:
                if not self.request.capability:
                    raise ValueError("Capability evidence needs a research requirement")
                for claim in p.requirement.evidence:
                    if any(
                        ref not in indexed or indexed[ref].kind not in ("features", "pricing")
                        for ref in claim.source_ids
                    ):
                        raise ValueError("A capability claim requires a product or plan source")
                    refs.extend(claim.source_ids)
            for c in [
                p.pricing,
                p.positioning,
                p.analyst_fit,
                *p.features,
                *p.news,
                p.advantage,
                p.limitation,
            ]:
                if c:
                    refs.extend(c.source_ids)
        if self.routing:
            if self.routing.requested == "auto" and self.request.max_depth != self.routing.ceiling:
                raise ValueError("Reported ceiling differs from the authorized Auto depth")
            # Historical replays predate selectable search ceilings.
            configured = self.usage and self.usage.metrics and self.usage.metrics.policy.search_limit
            cap = (
                SEARCH_LIMITS[self.routing.ceiling] if configured else (18 if self.request.follow_up else 14)
            )
            if self.usage and (
                self.usage.model_calls > model_limit(self.routing.requested, self.routing.ceiling)
                or self.usage.searches > cap
                or (configured and configured > cap)
                or (self.routing.ceiling != "deepagents" and self.usage.tool_calls)
            ):
                raise ValueError("Reported activity exceeds the requested research allowance")
            for name, ids in self.routing.conflict_ids.items():
                if (
                    name.casefold() not in names
                    or len(set(ids)) < 2
                    or any(ref not in indexed or indexed[ref].kind != "pricing" for ref in ids)
                ):
                    raise ValueError("A pricing conflict needs two cited offers for a researched company")
                refs.extend(ids)
        refs.extend(c.source_id for c in self.annual_costs)
        if not set(refs) <= indexed.keys():
            raise ValueError("Unresolved citation")
        return self
