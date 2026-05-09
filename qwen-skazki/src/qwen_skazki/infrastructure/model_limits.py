from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

DEFAULT_CONTEXT_WINDOW = 8192
DEFAULT_MAX_OUTPUT = 4096
CHARS_PER_TOKEN_APPROX = 4
REVIEW_CONTEXT_FRACTION = 0.12
REVISE_CONTEXT_FRACTION = 0.12

GROQ_RATE_LIMITS: dict[str, tuple[int, int, int, int]] = {
    "allam-2-7b": (30, 7000, 6000, 500_000),
    "canopylabs/orpheus-arabic-saudi": (10, 100, 1200, 3600),
    "canopylabs/orpheus-v1-english": (10, 100, 1200, 3600),
    "groq/compound": (30, 250, 70_000, 0),
    "groq/compound-mini": (30, 250, 70_000, 0),
    "llama-3.1-8b-instant": (30, 14_400, 6000, 500_000),
    "llama-3.3-70b-versatile": (30, 1000, 12_000, 100_000),
    "meta-llama/llama-4-maverick-17b-128e-instruct": (30, 1000, 6000, 500_000),
    "meta-llama/llama-4-scout-17b-16e-instruct": (30, 1000, 30_000, 500_000),
    "meta-llama/llama-guard-4-12b": (30, 14_400, 15_000, 500_000),
    "meta-llama/llama-prompt-guard-2-22m": (30, 14_400, 15_000, 500_000),
    "meta-llama/llama-prompt-guard-2-86m": (30, 14_400, 15_000, 500_000),
    "moonshotai/kimi-k2-instruct": (60, 1000, 10_000, 300_000),
    "moonshotai/kimi-k2-instruct-0905": (60, 1000, 10_000, 300_000),
    "openai/gpt-oss-120b": (30, 1000, 8000, 200_000),
    "openai/gpt-oss-20b": (30, 1000, 8000, 200_000),
    "openai/gpt-oss-safeguard-20b": (30, 1000, 8000, 200_000),
    "qwen/qwen3-32b": (60, 1000, 6000, 500_000),
    "whisper-large-v3": (20, 2000, 0, 0),
    "whisper-large-v3-turbo": (20, 2000, 0, 0),
}
"""Groq model IDs -> (RPM, RPD, TPM, TPD). Reference only; context/max_output in BY_PREFIX and BY_MODEL_ID."""

BY_PREFIX: dict[str, tuple[int, int]] = {
    "groq:": (131072, 65536),
    "openai:": (128000, 16384),
    "gemini:": (128000, 8192),
}

BY_MODEL_ID: dict[str, tuple[int, int]] = {
    "openai/gpt-oss-120b": (131072, 65536),
    "openai/gpt-oss-20b": (131072, 16384),
    "qwen/qwen3-32b": (131072, 32768),
}


@dataclass(frozen=True)
class ModelLimits:
    context_window_tokens: int
    max_output_tokens: int
    review_max_chars: Optional[int] = None
    script_review_max_chars: Optional[int] = None
    revise_max_chars: Optional[int] = None

    def effective_review_max_chars(self) -> int:
        if self.review_max_chars is not None:
            return self.review_max_chars
        reserve = 800
        prompt_tokens = max(0, self.context_window_tokens - reserve)
        return min(12000, int(prompt_tokens * REVIEW_CONTEXT_FRACTION * CHARS_PER_TOKEN_APPROX))

    def effective_script_review_max_chars(self) -> int:
        if self.script_review_max_chars is not None:
            return self.script_review_max_chars
        reserve = 600
        prompt_tokens = max(0, self.context_window_tokens - reserve)
        return min(8000, int(prompt_tokens * REVIEW_CONTEXT_FRACTION * CHARS_PER_TOKEN_APPROX))

    def effective_revise_max_chars(self) -> int:
        if self.revise_max_chars is not None:
            return self.revise_max_chars
        reserve = 1000
        prompt_tokens = max(0, self.context_window_tokens - reserve)
        return min(10000, int(prompt_tokens * REVISE_CONTEXT_FRACTION * CHARS_PER_TOKEN_APPROX))


def get_model_limits(model_id: str) -> ModelLimits:
    raw = (model_id or "").strip().lower()
    if not raw:
        return ModelLimits(context_window_tokens=DEFAULT_CONTEXT_WINDOW, max_output_tokens=DEFAULT_MAX_OUTPUT)
    if raw in BY_MODEL_ID:
        ctx, out = BY_MODEL_ID[raw]
        return ModelLimits(context_window_tokens=ctx, max_output_tokens=out)
    if ":" in raw:
        suffix = raw.split(":", 1)[1].strip()
        if suffix in BY_MODEL_ID:
            ctx, out = BY_MODEL_ID[suffix]
            return ModelLimits(context_window_tokens=ctx, max_output_tokens=out)
    for prefix, (ctx, out) in BY_PREFIX.items():
        if raw.startswith(prefix):
            return ModelLimits(context_window_tokens=ctx, max_output_tokens=out)
    return ModelLimits(context_window_tokens=DEFAULT_CONTEXT_WINDOW, max_output_tokens=DEFAULT_MAX_OUTPUT)
