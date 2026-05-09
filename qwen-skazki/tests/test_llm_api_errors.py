from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from qwen_skazki.infrastructure.llm import (
    GenerationOOMError,
    GroqLlm,
    OpenAILlm,
    _chat_generate_groq,
    _chat_generate_openai,
)


def test_openai_timeout_retry():
    llm = OpenAILlm(model_id="gpt-4o-mini")
    messages = [{"role": "user", "content": "test"}]
    
    with patch("qwen_skazki.infrastructure.llm.OpenAI") as mock_openai_class:
        mock_client = MagicMock()
        mock_openai_class.return_value = mock_client
        
        timeout_error = Exception("Connection timeout")
        mock_client.chat.completions.create.side_effect = [timeout_error, MagicMock(choices=[MagicMock(message=MagicMock(content="response"))])]
        
        with patch("qwen_skazki.infrastructure.llm.time.sleep"):
            with patch("qwen_skazki.infrastructure.llm.get_progress_log", return_value=None):
                result = _chat_generate_openai(
                    llm,
                    messages,
                    max_new_tokens=100,
                    temperature=0.7,
                    top_p=0.9,
                )
                assert result == "response"
                assert mock_client.chat.completions.create.call_count == 2


def test_openai_rate_limit_retry():
    llm = OpenAILlm(model_id="gpt-4o-mini")
    messages = [{"role": "user", "content": "test"}]
    
    with patch("qwen_skazki.infrastructure.llm.OpenAI") as mock_openai_class:
        mock_client = MagicMock()
        mock_openai_class.return_value = mock_client
        
        rate_limit_error = Exception("Rate limit exceeded")
        mock_client.chat.completions.create.side_effect = [rate_limit_error, MagicMock(choices=[MagicMock(message=MagicMock(content="ok"))])]
        
        with patch("qwen_skazki.infrastructure.llm.time.sleep"):
            with patch("qwen_skazki.infrastructure.llm.get_progress_log", return_value=None):
                result = _chat_generate_openai(
                    llm,
                    messages,
                    max_new_tokens=100,
                    temperature=0.7,
                    top_p=0.9,
                )
                assert result == "ok"


def test_openai_empty_response():
    llm = OpenAILlm(model_id="gpt-4o-mini")
    messages = [{"role": "user", "content": "test"}]
    
    with patch("qwen_skazki.infrastructure.llm.OpenAI") as mock_openai_class:
        mock_client = MagicMock()
        mock_openai_class.return_value = mock_client
        mock_client.chat.completions.create.return_value = MagicMock(choices=[])
        
        with patch("qwen_skazki.infrastructure.llm.get_progress_log", return_value=None):
            result = _chat_generate_openai(
                llm,
                messages,
                max_new_tokens=100,
                temperature=0.7,
                top_p=0.9,
            )
            assert result == ""


def test_groq_retry_on_error():
    llm = GroqLlm(model_id="qwen/qwen3-32b")
    messages = [{"role": "user", "content": "test"}]
    
    with patch("qwen_skazki.infrastructure.llm.OpenAI") as mock_openai_class:
        mock_client = MagicMock()
        mock_openai_class.return_value = mock_client
        
        error = Exception("503 Service Unavailable")
        mock_client.chat.completions.create.side_effect = [error, MagicMock(choices=[MagicMock(message=MagicMock(content="response"))])]
        
        with patch("qwen_skazki.infrastructure.llm.time.sleep"):
            with patch("qwen_skazki.infrastructure.llm.get_progress_log", return_value=None):
                result = _chat_generate_groq(
                    llm,
                    messages,
                    max_new_tokens=100,
                    temperature=0.7,
                    top_p=0.9,
                )
                assert result == "response"
                assert mock_client.chat.completions.create.call_count == 2


def test_groq_max_retries_exceeded():
    llm = GroqLlm(model_id="qwen/qwen3-32b")
    messages = [{"role": "user", "content": "test"}]
    
    with patch("qwen_skazki.infrastructure.llm.OpenAI") as mock_openai_class:
        mock_client = MagicMock()
        mock_openai_class.return_value = mock_client
        mock_client.chat.completions.create.side_effect = Exception("500 Internal Server Error")
        
        with patch("qwen_skazki.infrastructure.llm.time.sleep"):
            with patch("qwen_skazki.infrastructure.llm.get_progress_log", return_value=None):
                with pytest.raises(RuntimeError, match="Groq API error after"):
                    _chat_generate_groq(
                        llm,
                        messages,
                        max_new_tokens=100,
                        temperature=0.7,
                        top_p=0.9,
                    )
                assert mock_client.chat.completions.create.call_count == 5
