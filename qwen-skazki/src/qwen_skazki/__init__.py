__version__ = "0.1.0"

from qwen_skazki.infrastructure import Llm, load_llm, chat_generate_text
from qwen_skazki.prompting import PromptSpec, formulate_tz_from_request, build_prompt_spec_from_theme
from qwen_skazki.generation import (
    generate_by_tz,
    generate_by_tz_incremental,
    revise_draft_by_feedback,
    revise_draft_by_feedback_incremental,
)
from qwen_skazki.review import (
    ReviewResult,
    ReadingMetrics,
    ReadingValidationResult,
    review_draft,
    validate_reading,
    compute_metrics,
    word_count,
    reading_time_minutes,
    wpm_for_age,
)

__all__ = [
    "Llm",
    "load_llm",
    "chat_generate_text",
    "PromptSpec",
    "formulate_tz_from_request",
    "build_prompt_spec_from_theme",
    "generate_by_tz",
    "generate_by_tz_incremental",
    "revise_draft_by_feedback",
    "revise_draft_by_feedback_incremental",
    "ReviewResult",
    "ReadingMetrics",
    "ReadingValidationResult",
    "review_draft",
    "validate_reading",
    "compute_metrics",
    "word_count",
    "reading_time_minutes",
    "wpm_for_age",
]
