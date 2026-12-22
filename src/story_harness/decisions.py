from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import httpx
from langchain_core.messages import HumanMessage, SystemMessage

from story_harness.config import StoryConfig
from story_harness.llm import make_chat, message_text
from story_harness.textutil import extract_json

log = logging.getLogger(__name__)

OFF_VALUES = {"0", "false", "no", "off"}
SYSTEM = (
    "You are a strict gate for a fairy-tale writing team. Pick exactly one option. "
    'Reply with JSON only: {"choice": "<one of the options>", "confidence": <0..1>, "reason": "<one short sentence>"}'
)


@dataclass(frozen=True)
class GateHint:
    choice: str
    confidence: float
    reason: str


class DecisionsClient:
    def __init__(
        self,
        model: str | None,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: int = 60,
        max_tokens: int = 256,
        chat_factory: Callable[..., Any] = make_chat,
        post: Callable[..., Any] | None = None,
    ) -> None:
        self.model = model or None
        self.base_url, self.api_key = base_url, api_key
        self.timeout, self.max_tokens = timeout, max_tokens
        self.chat_factory = chat_factory
        self.post = post or _post_json

    @property
    def enabled(self) -> bool:
        return self.model is not None

    def gate(self, question: str, context: str, options: Sequence[str]) -> GateHint | None:
        if not self.enabled or not options:
            return None
        hint = self._systemone(question, context, options)
        if hint is not None:
            return hint
        prompt = f"Question: {question}\nOptions: {json.dumps(list(options), ensure_ascii=False)}\n\nContext:\n{context}"
        try:
            chat = self.chat_factory(
                self.model,
                temperature=0,
                max_tokens=self.max_tokens,
                timeout=self.timeout,
                base_url=self.base_url,
                api_key=self.api_key,
            )
            data = extract_json(message_text(chat.invoke([SystemMessage(content=SYSTEM), HumanMessage(content=prompt)])))
        except Exception as exc:  # noqa: BLE001
            log.warning("decisions gate failed: %s", exc)
            return None
        if not isinstance(data, dict):
            return None
        by_lower = {str(option).strip().lower(): option for option in options}
        choice = by_lower.get(str(data.get("choice", "")).strip().lower())
        if choice is None:
            return None
        try:
            confidence = min(1.0, max(0.0, float(data.get("confidence", 0.5))))
        except (TypeError, ValueError):
            confidence = 0.5
        return GateHint(choice=choice, confidence=confidence, reason=str(data.get("reason", "")).strip())

    def _systemone(self, question: str, context: str, options: Sequence[str]) -> GateHint | None:
        if not self.base_url or not self.model:
            return None
        url = self.base_url.rstrip("/") + "/systemone"
        payload = {
            "model": self.model,
            "state": context,
            "questions": {
                "gate": {
                    "type": "choice",
                    "instructions": question,
                    "criteria": {str(option): str(option) for option in options},
                }
            },
        }
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            data = self.post(url, payload, timeout=self.timeout, headers=headers)
        except Exception as exc:  # noqa: BLE001
            log.warning("decisions systemone failed: %s", exc)
            return None
        answer = ((data or {}).get("answers") or {}).get("gate") or {}
        by_lower = {str(option).strip().lower(): option for option in options}
        choice = by_lower.get(str(answer.get("choice", "")).strip().lower())
        if choice is None:
            return None
        try:
            confidence = min(1.0, max(0.0, float(answer.get("confidence", 0.5))))
        except (TypeError, ValueError):
            confidence = 0.5
        return GateHint(choice=choice, confidence=confidence, reason=str(answer.get("reason") or "").strip())


def _post_json(url: str, payload: dict[str, Any], *, timeout: int, headers: dict[str, str]) -> Any:
    response = httpx.post(url, json=payload, timeout=timeout, headers=headers)
    response.raise_for_status()
    return response.json()


def decisions_client(config: StoryConfig, env: Mapping[str, str] | None = None, **kwargs: Any) -> DecisionsClient:
    env = os.environ if env is None else env
    enabled = env.get("DECISIONS_ENABLED", "1").strip().lower() not in OFF_VALUES
    model = config.models.decisions if enabled else None
    return DecisionsClient(model, base_url=config.runtime.llm_base_url, api_key=config.runtime.llm_api_key, **kwargs)
