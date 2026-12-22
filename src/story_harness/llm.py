from __future__ import annotations

import os
from typing import Any

from langchain_core.messages import BaseMessage
from langchain_openai import ChatOpenAI

from story_harness.textutil import strip_think


def make_chat(model: str, *, base_url: str | None = None, api_key: str | None = None, **kwargs: Any) -> ChatOpenAI:
    base_url = base_url or os.environ.get("LLM_BASE_URL", "").strip()
    if not base_url:
        raise RuntimeError("LLM_BASE_URL is not set; point it at an OpenAI-compatible chat endpoint")
    api_key = api_key or os.environ.get("LLM_API_KEY", "").strip() or "not-set"
    return ChatOpenAI(model=model, base_url=base_url, api_key=api_key, **kwargs)


def content_text(content: Any) -> str:
    if isinstance(content, list):
        return "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
    return content if isinstance(content, str) else str(content or "")


def message_text(message: BaseMessage | str | None) -> str:
    return strip_think(content_text(getattr(message, "content", message)))[0]
