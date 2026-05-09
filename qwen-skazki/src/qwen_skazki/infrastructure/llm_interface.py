from __future__ import annotations

from typing import Dict, List, Protocol


class LLMClient(Protocol):
    def generate(
        self,
        messages: List[Dict[str, str]],
        *,
        max_new_tokens: int,
        temperature: float,
        top_p: float,
        repetition_penalty: float,
    ) -> str:
        ...
