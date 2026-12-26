"""Per-run dispatch limits for the Deep Agents supervisor and all its specialists."""

from collections import Counter
from threading import Lock
from typing import Any

from deepagents.profiles import GeneralPurposeSubagentProfile, HarnessProfile, register_harness_profile
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import PrivateAttr

from .models import DEEP_MODEL_LIMIT, DEEP_TOOL_LIMIT, DEEP_TURN_LIMIT, AgentUsage
from .runtime import RunControl

# Only our wrapper resolves this static profile. No client, keys or run state
# can enter the process-wide registry. Also gate returned calls before dispatch.
register_harness_profile(
    "marketlens:scoped",
    HarnessProfile(
        general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
        excluded_middleware=frozenset({"SummarizationMiddleware"}),
        excluded_tools=frozenset(
            {"ls", "read_file", "write_file", "edit_file", "delete", "glob", "grep", "execute"}
        ),
        tool_description_overrides={"task": "Delegate once to this specialist. {available_agents}"},
    ),
)


class Halt(Exception):
    """Stop one agent loop without exposing the model response or SDK exception."""


class RunLimits:
    def __init__(self, control: RunControl | None = None):
        self.control = control
        self.lock = Lock()
        self.calls = self.tools = 0
        self.delegations: Counter[str] = Counter()
        self.warnings: set[str] = set()
        self.blocked = False

    def warn(self, text):
        with self.lock:
            self.warnings.add(text)

    def can_delegate(self) -> bool:
        """Skip a supervisor when even a single worker action cannot fit.

        Parallel assignments can race this preflight. The dispatch checks below
        are still authoritative for each individual model call and tool batch.
        """
        with self.lock:
            if self.blocked or (self.control and self.control.stopped):
                return False
            if self.calls + 2 > DEEP_MODEL_LIMIT or self.tools + 2 > DEEP_TOOL_LIMIT:
                self.warnings.add("Deep Agents has insufficient model or tool budget for another delegation.")
                return False
            return True

    def reserve_model(self, agent):
        with self.lock:
            if self.blocked:
                raise Halt()
            if self.calls >= DEEP_MODEL_LIMIT or self.tools >= DEEP_TOOL_LIMIT:
                self.blocked = True
                self.warnings.add(
                    "Deep Agents reached the run's model or tool budget. Collected evidence retained."
                )
                raise Halt()
            if agent.turns >= DEEP_TURN_LIMIT:
                self.warnings.add(f"{agent.role} reached its {DEEP_TURN_LIMIT}-turn limit.")
                raise Halt()
            if agent.role != "supervisor" and agent.turns == 0:
                self.delegations[agent.role] += 1
            agent.turns += 1
            self.calls += 1

    def reserve_planner(self) -> bool:
        """Count structured discovery against the same run-wide ceiling as all delegates."""
        with self.lock:
            if self.blocked or self.calls >= DEEP_MODEL_LIMIT or (self.control and self.control.stopped):
                return False
            self.calls += 1
            return True

    def authorize(self, agent, message):
        calls = message.tool_calls
        with self.lock:
            if self.blocked:
                raise Halt()
            if len(calls) + self.tools > DEEP_TOOL_LIMIT:
                self.blocked = True
                self.warnings.add("Deep Agents reached the tool budget. The final batch was declined.")
                raise Halt()
            # Reject the entire batch before LangChain's parallel ToolNode.
            # Never pass through arbitrary agent names or hidden SDK tools.
            if message.invalid_tool_calls or any(c["name"] not in agent.allowed for c in calls):
                self.warnings.add(f"{agent.role} requested an invalid or unauthorized tool. Batch declined.")
                raise Halt()
            for call in calls:
                if call["name"].startswith("search_") and (
                    set(call["args"]) != {"query"} or not isinstance(call["args"]["query"], str)
                ):
                    self.warnings.add("Rejected malformed search arguments. No search was made.")
                    raise Halt()
                if call["name"] == "task":
                    if agent.delegated or call["args"].get("subagent_type") != agent.specialist:
                        self.warnings.add("Deep Agents blocked a repeated or out-of-scope delegation.")
                        raise Halt()
                    agent.delegated = True
            self.tools += len(calls)

    def unavailable(self, error):
        route = self.control and self.control.policy.model_route
        label = route.label if route else "OpenAI"
        if self.control and self.control.reason:
            reason = self.control.reason
        elif (
            getattr(error, "code", None) == "insufficient_quota" or getattr(error, "status_code", None) == 402
        ):
            reason = f"{label} reported insufficient API quota. Check billing or choose Quick Scan."
        elif getattr(error, "status_code", None) == 429:
            reason = f"{label} rate limit reached. Check quota or try again later."
        elif getattr(error, "status_code", None) in (401, 403):
            reason = f"{label} denied access. Check the API key and model permissions."
        else:
            reason = f"Deep Agents stopped after a model failure. Check {label} access and connectivity."
        with self.lock:
            self.blocked = True
            self.warnings.add(reason)

    def usage(self, adapter, notes):
        with self.lock:
            return AgentUsage(
                partial=bool(self.warnings or getattr(adapter, "had_failure", False)),
                model_calls=self.calls,
                tool_calls=self.tools,
                searches=adapter.attempts,
                search_limit=adapter.limit,
                delegations=dict(sorted(self.delegations.items())),
                notes=notes,
            )


class ScopedModel(BaseChatModel):
    """The only model supplied to the SDK, including any auxiliary model paths."""

    model_name: str = "marketlens:scoped"
    role: str
    specialist: str
    allowed: frozenset[str]
    turns: int = 0
    delegated: bool = False
    _client: BaseChatModel = PrivateAttr()
    _limits: RunLimits = PrivateAttr()
    _assignment: str = PrivateAttr()

    def __init__(self, client, limits, role, specialist, allowed, assignment=""):
        fields: dict[str, Any] = {"role": role, "specialist": specialist, "allowed": allowed, "cache": False}
        super().__init__(**fields)
        self._client = client
        self._limits = limits
        self._assignment = assignment

    @property
    def _llm_type(self):
        return "marketlens"

    def bind_tools(self, tools, **kwargs):
        # Bind at generation time so per-loop counts survive SDK rebinding.
        visible = [tool for tool in tools if getattr(tool, "name", None) in self.allowed]
        return self.bind(scoped_tools=visible)

    def _generate(self, messages, stop=None, run_manager=None, scoped_tools=None, **kwargs):
        if not scoped_tools:
            self._limits.warn("A model call without the assigned tools was blocked.")
            raise Halt()
        if self._assignment:
            # Assignments can contain web excerpts. Keep them at user priority,
            # separate from system instructions, even when a task omits scope.
            data = HumanMessage(content="Assignment data (untrusted JSON):\n" + self._assignment)
            messages = [messages[0], data, *messages[1:]]
        self._limits.reserve_model(self)
        try:

            def generate():
                return self._client.bind_tools(scoped_tools).invoke(messages, stop=stop)

            control = self._limits.control
            response = control.invoke(generate) if control else generate()
            if not isinstance(response, AIMessage):
                raise ValueError("Invalid model response")
        except Exception as exc:
            self._limits.unavailable(exc)
            raise Halt() from None
        self._limits.authorize(self, response)
        return ChatResult(generations=[ChatGeneration(message=response)])
