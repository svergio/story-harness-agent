from qwen_skazki.infrastructure.model_limits import (
    DEFAULT_CONTEXT_WINDOW,
    DEFAULT_MAX_OUTPUT,
    ModelLimits,
    get_model_limits,
)


def test_get_model_limits_unknown_returns_default():
    limits = get_model_limits("some/unknown-model")
    assert limits.context_window_tokens == DEFAULT_CONTEXT_WINDOW
    assert limits.max_output_tokens == DEFAULT_MAX_OUTPUT


def test_get_model_limits_empty_returns_default():
    limits = get_model_limits("")
    assert limits.context_window_tokens == DEFAULT_CONTEXT_WINDOW
    assert limits.max_output_tokens == DEFAULT_MAX_OUTPUT


def test_get_model_limits_groq_prefix():
    limits = get_model_limits("groq:qwen/qwen3-32b")
    assert limits.context_window_tokens == 131072
    assert limits.max_output_tokens == 65536


def test_get_model_limits_openai_prefix():
    limits = get_model_limits("openai:gpt-4o-mini")
    assert limits.context_window_tokens == 128000
    assert limits.max_output_tokens == 16384


def test_get_model_limits_gemini_prefix():
    limits = get_model_limits("gemini:gemini-2.5-flash")
    assert limits.context_window_tokens == 128000
    assert limits.max_output_tokens == 8192


def test_get_model_limits_by_model_id_suffix():
    limits = get_model_limits("groq:openai/gpt-oss-120b")
    assert limits.context_window_tokens == 131072
    assert limits.max_output_tokens == 65536


def test_effective_review_max_chars_capped():
    limits = get_model_limits("groq:qwen/qwen3-32b")
    chars = limits.effective_review_max_chars()
    assert 0 < chars <= 12000


def test_effective_script_review_max_chars_capped():
    limits = get_model_limits("groq:qwen/qwen3-32b")
    chars = limits.effective_script_review_max_chars()
    assert 0 < chars <= 8000


def test_effective_revise_max_chars_capped():
    limits = get_model_limits("groq:qwen/qwen3-32b")
    chars = limits.effective_revise_max_chars()
    assert 0 < chars <= 10000


def test_default_limits_effective_chars_positive():
    limits = get_model_limits("unknown")
    assert limits.effective_review_max_chars() > 0
    assert limits.effective_script_review_max_chars() > 0
    assert limits.effective_revise_max_chars() > 0


def test_explicit_review_max_chars_used():
    limits = ModelLimits(
        context_window_tokens=100000,
        max_output_tokens=8000,
        review_max_chars=5000,
    )
    assert limits.effective_review_max_chars() == 5000
