from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage

from story_harness.decisions import DecisionsClient, GateHint, decisions_client


class FakeChat:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.kwargs: dict[str, Any] = {}
        self.messages: list[Any] = []

    def factory(self, model: str, **kwargs: Any) -> FakeChat:
        self.kwargs = {"model": model, **kwargs}
        return self

    def invoke(self, messages: list[Any]) -> AIMessage:
        self.messages = messages
        return AIMessage(content=self.reply)


def test_fake_decisions_client_returns_gate_hint(config):
    chat = FakeChat('<think>hmm</think>```json\n{"choice": "PASS", "confidence": 1.4, "reason": "beats tie to places"}\n```')
    client = decisions_client(config, env={}, chat_factory=chat.factory)
    hint = client.gate("Does the plan pass?", "plot.md: ...", ["pass", "fail"])
    assert hint == GateHint(choice="pass", confidence=1.0, reason="beats tie to places")
    assert chat.kwargs["model"] == "nemotron-decision"
    assert chat.kwargs["temperature"] == 0
    assert '["pass", "fail"]' in chat.messages[1].content


def test_disabled_or_broken_client_is_neutral(config):
    chat = FakeChat('{"choice": "pass", "confidence": 0.9, "reason": "ok"}')
    off = decisions_client(config, env={"DECISIONS_ENABLED": "0"}, chat_factory=chat.factory)
    assert not off.enabled
    assert off.gate("q", "c", ["pass", "fail"]) is None
    assert chat.kwargs == {}
    assert DecisionsClient(None, chat_factory=chat.factory).gate("q", "c", ["pass"]) is None
    assert DecisionsClient("m", chat_factory=FakeChat('{"choice": "maybe"}').factory).gate("q", "c", ["pass", "fail"]) is None
    assert DecisionsClient("m", chat_factory=FakeChat("no json").factory).gate("q", "c", ["pass"]) is None

    def boom(model: str, **kwargs: Any) -> Any:
        raise RuntimeError("endpoint down")

    assert DecisionsClient("m", chat_factory=boom).gate("q", "c", ["pass"]) is None


def test_systemone_choice_wins_over_chat(config):
    calls: list[str] = []

    def post(url: str, payload: dict, **kwargs: Any) -> dict:
        calls.append(url)
        assert payload["questions"]["gate"]["type"] == "choice"
        return {"answers": {"gate": {"choice": "skip", "confidence": 0.8}}}

    chat = FakeChat('{"choice": "fix", "confidence": 1, "reason": "chat"}')
    client = DecisionsClient("nemotron-decision", base_url="http://llm.test/v1", chat_factory=chat.factory, post=post)
    hint = client.gate("minor?", "report", ["fix", "skip"])
    assert hint == GateHint(choice="skip", confidence=0.8, reason="")
    assert calls == ["http://llm.test/v1/systemone"]
    assert chat.kwargs == {}
