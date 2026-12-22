from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from story_harness.config import EmbeddingsConfig, StoryConfig, load_config
from story_harness.domain import StoryProject
from story_harness.loop import RunContext

ROOT = Path(__file__).resolve().parents[1]
_ids = itertools.count(1)


def tool_call(name: str, /, **args: Any) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"id": f"c{next(_ids)}", "name": name, "args": args}])


class ScriptedChat:
    def __init__(self, replies: list[Any]) -> None:
        self.replies = list(replies)
        self.calls: list[dict[str, Any]] = []
        self.factory_kwargs: dict[str, Any] = {}

    def bind_tools(self, tools: list[Any], **kwargs: Any) -> _Bound:
        return _Bound(self, [tool.name for tool in tools], kwargs)

    def invoke(self, messages: list[Any]) -> AIMessage:
        return _Bound(self, [], {}).invoke(messages)


class _Bound:
    def __init__(self, chat: ScriptedChat, tools: list[str], kwargs: dict[str, Any]) -> None:
        self.chat, self.tools, self.kwargs = chat, tools, kwargs

    def invoke(self, messages: list[Any]) -> AIMessage:
        self.chat.calls.append({"messages": list(messages), "tools": self.tools, "tool_choice": self.kwargs.get("tool_choice")})
        if not self.chat.replies:
            raise AssertionError("scripted chat ran out of replies")
        reply = self.chat.replies.pop(0)
        return reply(messages) if callable(reply) else reply


@pytest.fixture
def config(tmp_path: Path) -> StoryConfig:
    loaded = load_config(ROOT / "config" / "story.example.yaml", env={}, root=tmp_path)
    models = loaded.models.model_copy(update={"embeddings": EmbeddingsConfig(backend="none")})
    return loaded.model_copy(update={"models": models})


@pytest.fixture
def project(tmp_path: Path) -> StoryProject:
    return StoryProject.under(tmp_path / "stories", "lisa-tale")


@pytest.fixture
def make_ctx(config: StoryConfig, project: StoryProject, tmp_path: Path):
    def build(chat: ScriptedChat, **kwargs: Any) -> RunContext:
        def factory(model: str, **factory_kwargs: Any) -> ScriptedChat:
            chat.factory_kwargs = {"model": model, **factory_kwargs}
            return chat

        kwargs.setdefault("config", config)
        kwargs.setdefault("services", {"mcp_tools": ()})
        return RunContext(project=project, chat_factory=factory, skills_root=tmp_path / "skills", **kwargs)

    return build
