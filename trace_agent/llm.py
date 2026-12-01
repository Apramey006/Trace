"""Model-agnostic chat interface.

LiteLLMClient talks to any provider LiteLLM supports. ScriptedLLM drives tests offline.
Messages use the OpenAI chat format, which LiteLLM translates per provider.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    content: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)


class LLM(Protocol):
    model: str

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> LLMResponse: ...


class LiteLLMClient:
    def __init__(self, model: str, temperature: float | None = None, **kwargs: Any) -> None:
        # temperature=None omits the parameter: reasoning models (e.g. Sonnet 5.5 on Bedrock)
        # reject anything but their default, while older models fall back to the provider default.
        self.model = model
        self.temperature = temperature
        self.kwargs = kwargs

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> LLMResponse:
        import litellm  # optional dependency: pip install -e ".[llm]"

        litellm.drop_params = True  # ignore params a provider does not support instead of erroring
        resp = litellm.completion(
            model=self.model,
            messages=messages,
            tools=[{"type": "function", "function": t} for t in tools] if tools else None,
            **({"temperature": self.temperature} if self.temperature is not None else {}),
            **self.kwargs,
        )
        msg = resp.choices[0].message
        calls = [
            ToolCall(id=tc.id, name=tc.function.name, arguments=json.loads(tc.function.arguments or "{}"))
            for tc in (msg.tool_calls or [])
        ]
        usage = dict(resp.usage) if getattr(resp, "usage", None) else {}
        return LLMResponse(content=msg.content, tool_calls=calls, usage=usage)


class ScriptedLLM:
    """Test double: each step is a function of the message history returning an LLMResponse."""

    def __init__(self, steps: list[Callable[[list[dict[str, Any]]], LLMResponse]], model: str = "scripted") -> None:
        self.steps = list(steps)
        self.model = model

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> LLMResponse:
        if not self.steps:
            raise RuntimeError("ScriptedLLM ran out of steps")
        return self.steps.pop(0)(messages)
