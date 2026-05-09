from __future__ import annotations

import gc
import os
import time
from pathlib import Path
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional


class GenerationOOMError(Exception):
    pass


def _is_oom_error(e: BaseException) -> bool:
    msg = str(e).lower()
    if "out of memory" in msg or "oom" in msg:
        return True
    if "cuda" in msg and ("memory" in msg or "out of memory" in msg):
        return True
    if "mps" in msg and "memory" in msg:
        return True
    return False

_progress_log: Optional[Callable[[str], None]] = None
_oom_retries: int = 0


def set_progress_log(fn: Optional[Callable[[str], None]]) -> None:
    global _progress_log
    _progress_log = fn


def get_progress_log() -> Optional[Callable[[str], None]]:
    return _progress_log


def set_oom_retries(n: int) -> None:
    global _oom_retries
    _oom_retries = max(0, n)


def get_oom_retries() -> int:
    return _oom_retries

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent


_dotenv_loaded = False


def _load_dotenv() -> None:
    global _dotenv_loaded
    if _dotenv_loaded:
        return
    _dotenv_loaded = True
    env_file = _PROJECT_ROOT / ".env"
    if not env_file.is_file():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip("'\"")
            if k:
                os.environ.setdefault(k, v)


def _hf_token() -> Optional[str]:
    _load_dotenv()
    t = os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN") or ""
    return t.strip() or None


@dataclass(frozen=True)
class Llm:
    tokenizer: Any
    model: Any


@dataclass(frozen=True)
class OpenAILlm:
    model_id: str


@dataclass(frozen=True)
class GeminiLlm:
    model_id: str


@dataclass(frozen=True)
class GroqLlm:
    model_id: str


def _openai_api_key() -> Optional[str]:
    _load_dotenv()
    return (os.environ.get("OPENAI_API_KEY") or "").strip() or None


def _gemini_api_key() -> Optional[str]:
    _load_dotenv()
    return (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip() or None


def _groq_api_key() -> Optional[str]:
    _load_dotenv()
    return (os.environ.get("GROQ_API_KEY") or "").strip() or None


def _chat_generate_openai(
    llm: OpenAILlm,
    messages: List[Dict[str, str]],
    *,
    max_new_tokens: int,
    temperature: float,
    top_p: float,
) -> str:
    from openai import OpenAI
    import random
    api_key = _openai_api_key()
    if not api_key:
        raise RuntimeError("Для OpenAI задайте OPENAI_API_KEY в окружении или в .env")
    client = OpenAI(api_key=api_key, timeout=300.0)
    t = max(1e-7, min(2.0, float(temperature)))
    max_retries = 5
    base_delay = 2
    progress_fn = get_progress_log()
    last_error = None
    for attempt in range(max_retries):
        try:
            if attempt > 0:
                wait_time = base_delay * (2 ** (attempt - 1)) + random.uniform(0, 1)
                if progress_fn:
                    progress_fn(f"  OpenAI retry {attempt}/{max_retries}, ожидание {wait_time:.1f}с...")
                time.sleep(wait_time)
            r = client.chat.completions.create(
                model=llm.model_id,
                messages=[{"role": m["role"], "content": m["content"]} for m in messages],
                max_tokens=max_new_tokens,
                temperature=t,
            )
            if not r.choices:
                if progress_fn:
                    progress_fn("  OpenAI вернул пустой ответ (нет choices)")
                return ""
            content = (r.choices[0].message.content or "").strip()
            if not content and progress_fn:
                progress_fn("  OpenAI вернул пустой контент")
            return content
        except Exception as e:
            last_error = e
            error_msg = str(e).lower()
            is_retryable = (
                "timeout" in error_msg
                or "rate limit" in error_msg
                or "429" in error_msg
                or "503" in error_msg
                or "502" in error_msg
                or "500" in error_msg
                or "connection" in error_msg
            )
            if is_retryable and attempt < max_retries - 1:
                continue
            if progress_fn:
                progress_fn(f"  OpenAI ошибка: {e}")
            raise RuntimeError(f"OpenAI API error after {attempt + 1} attempts: {e}") from last_error


def _chat_generate_groq(
    llm: GroqLlm,
    messages: List[Dict[str, str]],
    *,
    max_new_tokens: int,
    temperature: float,
    top_p: float,
) -> str:
    from openai import OpenAI
    import random
    api_key = _groq_api_key()
    if not api_key:
        raise RuntimeError("Для Groq задайте GROQ_API_KEY в окружении или в .env")
    client = OpenAI(api_key=api_key, base_url="https://api.groq.com/openai/v1", timeout=300.0)
    t = max(1e-7, min(2.0, float(temperature)))
    max_retries = 5
    base_delay = 2
    progress_fn = get_progress_log()
    last_error = None
    for attempt in range(max_retries):
        try:
            if attempt > 0:
                wait_time = base_delay * (2 ** (attempt - 1)) + random.uniform(0, 1)
                if progress_fn:
                    progress_fn(f"  Groq retry {attempt}/{max_retries}, ожидание {wait_time:.1f}с...")
                time.sleep(wait_time)
            r = client.chat.completions.create(
                model=llm.model_id,
                messages=[{"role": m["role"], "content": m["content"]} for m in messages],
                max_tokens=max_new_tokens,
                temperature=t,
                top_p=top_p if top_p > 0 else None,
            )
            if not r.choices:
                if progress_fn:
                    progress_fn("  Groq вернул пустой ответ (нет choices)")
                return ""
            content = (r.choices[0].message.content or "").strip()
            if not content and progress_fn:
                progress_fn("  Groq вернул пустой контент")
            return content
        except Exception as e:
            last_error = e
            error_msg = str(e).lower()
            is_retryable = (
                "timeout" in error_msg
                or "rate limit" in error_msg
                or "429" in error_msg
                or "503" in error_msg
                or "502" in error_msg
                or "500" in error_msg
                or "connection" in error_msg
            )
            if is_retryable and attempt < max_retries - 1:
                continue
            if progress_fn:
                progress_fn(f"  Groq ошибка: {e}")
            raise RuntimeError(f"Groq API error after {attempt + 1} attempts: {e}") from last_error


def _chat_generate_gemini(
    llm: GeminiLlm,
    messages: List[Dict[str, str]],
    *,
    max_new_tokens: int,
    temperature: float,
    top_p: float,
) -> str:
    import requests
    import json
    import time
    api_key = _gemini_api_key()
    if not api_key:
        raise RuntimeError("Для Gemini задайте GEMINI_API_KEY или GOOGLE_API_KEY в окружении или в .env")
    model_name = llm.model_id
    if not model_name.startswith("models/"):
        model_name = f"models/{model_name}"
    url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent?key={api_key}"
    t = max(0.0, min(2.0, float(temperature)))
    contents = []
    for m in messages:
        role = m.get("role", "").lower()
        content = m.get("content", "").strip()
        if not content:
            continue
        if role == "system":
            contents.append({"role": "user", "parts": [{"text": content}]})
        elif role == "user":
            contents.append({"role": "user", "parts": [{"text": content}]})
        elif role == "assistant":
            contents.append({"role": "model", "parts": [{"text": content}]})
    if not contents:
        return ""
    payload = {
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": max_new_tokens,
            "temperature": t,
        }
    }
    if top_p > 0:
        payload["generationConfig"]["topP"] = top_p
    max_retries = 5
    base_delay = 3
    request_delay = 13.0
    progress_fn = get_progress_log()
    for attempt in range(max_retries):
        try:
            if attempt > 0:
                wait_time = base_delay * (2 ** (attempt - 1))
                if progress_fn:
                    progress_fn(f"  Gemini rate limit, ожидание {wait_time}с...")
                time.sleep(wait_time)
            else:
                time.sleep(request_delay)
            response = requests.post(url, json=payload, timeout=300)
            if response.status_code == 429:
                if attempt < max_retries - 1:
                    continue
                raise RuntimeError(f"Gemini API rate limit exceeded after {max_retries} attempts")
            response.raise_for_status()
            result = response.json()
            if "candidates" not in result or not result["candidates"]:
                if "promptFeedback" in result:
                    fb = result["promptFeedback"]
                    if "blockReason" in fb:
                        reason = fb.get("blockReason", "unknown")
                        if progress_fn:
                            progress_fn(f"  Gemini API blocked request: {reason}")
                        raise RuntimeError(f"Gemini API blocked request: {reason}")
                if progress_fn:
                    progress_fn("  Gemini вернул пустой ответ (нет candidates)")
                return ""
            candidate = result["candidates"][0]
            if "finishReason" in candidate and candidate["finishReason"] != "STOP":
                if candidate["finishReason"] == "SAFETY":
                    if progress_fn:
                        progress_fn("  Gemini API blocked content due to safety filters")
                    raise RuntimeError("Gemini API blocked content due to safety filters")
            if "content" not in candidate or "parts" not in candidate["content"]:
                if progress_fn:
                    progress_fn("  Gemini вернул ответ без content/parts")
                return ""
            parts = candidate["content"]["parts"]
            if not parts or "text" not in parts[0]:
                if progress_fn:
                    progress_fn("  Gemini вернул ответ без текста в parts")
                return ""
            content = parts[0]["text"].strip()
            if not content and progress_fn:
                progress_fn("  Gemini вернул пустой текст")
            return content
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 429:
                if attempt < max_retries - 1:
                    continue
                raise RuntimeError(f"Gemini API rate limit exceeded after {max_retries} attempts") from e
            raise


def get_device_map() -> str:
    import torch
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available() and torch.backends.mps.is_built():
        return "mps"
    if torch.cuda.is_available():
        return "auto"
    return "cpu"


def check_environment() -> tuple[bool, str]:
    """Проверка окружения: torch, transformers, устройство. Возвращает (ok, device_name)."""
    try:
        import torch
    except ModuleNotFoundError:
        return False, "torch не установлен"
    try:
        import transformers
    except ModuleNotFoundError:
        return False, "transformers не установлен"
    dev = get_device_map()
    return True, dev


def load_llm(
    model_id: str,
    trust_remote_code: bool = False,
    load_in_4bit: bool = False,
    compile_model: bool = False,
):
    model_id_lower = model_id.strip().lower()
    if model_id_lower.startswith("openai:"):
        name = model_id.split(":", 1)[1].strip() or "gpt-4o-mini"
        if not _openai_api_key():
            raise RuntimeError("Для OpenAI задайте OPENAI_API_KEY в окружении или в .env")
        return OpenAILlm(model_id=name)
    if model_id_lower.startswith("gemini:"):
        name = model_id.split(":", 1)[1].strip() or "gemini-2.5-flash"
        if not _gemini_api_key():
            raise RuntimeError("Для Gemini задайте GEMINI_API_KEY или GOOGLE_API_KEY в окружении или в .env")
        return GeminiLlm(model_id=name)
    if model_id_lower.startswith("groq:"):
        name = model_id.split(":", 1)[1].strip() or "qwen/qwen3-32b"
        if not _groq_api_key():
            raise RuntimeError("Для Groq задайте GROQ_API_KEY в окружении или в .env")
        return GroqLlm(model_id=name)
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    token = _hf_token()
    tokenizer = AutoTokenizer.from_pretrained(
        model_id, trust_remote_code=trust_remote_code, token=token
    )
    dtype = torch.float16
    if load_in_4bit:
        from transformers import BitsAndBytesConfig
        dev = get_device_map()
        if dev == "mps":
            os.environ.setdefault("PYTORCH_MPS_HIGH_WATERMARK_RATIO", "0.0")
        quantization_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_compute_dtype=torch.float16,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            llm_int8_enable_fp32_cpu_offload=True,
        )
        model = AutoModelForCausalLM.from_pretrained(
            model_id,
            quantization_config=quantization_config,
            device_map="auto",
            trust_remote_code=trust_remote_code,
            token=token,
            low_cpu_mem_usage=True,
        )
        return Llm(tokenizer=tokenizer, model=model)
    dev = get_device_map()
    load_kw = dict(
        torch_dtype=dtype,
        trust_remote_code=trust_remote_code,
        token=token,
        low_cpu_mem_usage=True,
    )
    if dev == "mps":
        os.environ.setdefault("PYTORCH_MPS_HIGH_WATERMARK_RATIO", "0.0")
        model = AutoModelForCausalLM.from_pretrained(
            model_id,
            device_map=None,
            **load_kw,
        )
        model = model.to("mps")
    elif dev == "auto":
        model = AutoModelForCausalLM.from_pretrained(
            model_id,
            device_map="auto",
            **load_kw,
        )
    else:
        model = AutoModelForCausalLM.from_pretrained(
            model_id,
            device_map=None,
            **load_kw,
        )
    if getattr(torch.cuda, "empty_cache", None):
        torch.cuda.empty_cache()
    if getattr(getattr(torch, "mps", None), "empty_cache", None):
        torch.mps.empty_cache()
    if compile_model and hasattr(torch, "compile"):
        try:
            model = torch.compile(model, mode="reduce-overhead")
        except Exception:
            pass
    return Llm(tokenizer=tokenizer, model=model)


def release_memory() -> None:
    gc.collect(generation=2)
    gc.collect(generation=1)
    gc.collect(generation=0)
    try:
        import torch
        if getattr(torch.cuda, "empty_cache", None):
            torch.cuda.empty_cache()
        if getattr(getattr(torch, "mps", None), "empty_cache", None):
            torch.mps.empty_cache()
    except Exception:
        pass


class _ProgressStreamer:
    def __init__(self, log_fn: Callable[[str], None], step: int = 25):
        self.log_fn = log_fn
        self.step = step
        self.n = 0

    def put(self, value: Any) -> None:
        if value is None:
            return
        try:
            if hasattr(value, "numel"):
                self.n += value.numel()
            else:
                self.n += 1
        except Exception:
            self.n += 1
        if self.n % self.step == 0 or self.n == 1:
            self.log_fn(f"  модель: {self.n} токенов")

    def end(self) -> None:
        pass


OOM_RETRY_FACTORS = (1.0, 0.7, 0.5, 0.35)
OOM_MIN_TOKENS = 120


def chat_generate_text(
    llm: Llm | OpenAILlm | GeminiLlm | GroqLlm,
    messages: List[Dict[str, str]],
    *,
    max_new_tokens: int,
    temperature: float,
    top_p: float,
    repetition_penalty: float,
    oom_retries: Optional[int] = None,
) -> str:
    if oom_retries is None:
        oom_retries = get_oom_retries()
    progress_fn = get_progress_log()
    if progress_fn:
        system_msg = next((m.get("content", "") for m in messages if m.get("role", "").lower() == "system"), None)
        user_msgs = [m.get("content", "") for m in messages if m.get("role", "").lower() == "user"]
        if system_msg:
            preview = system_msg[:500] + ("..." if len(system_msg) > 500 else "")
            progress_fn(f"  [prompt:system] {preview}")
        if user_msgs:
            user_text = "\n".join(user_msgs)
            preview = user_text[:500] + ("..." if len(user_text) > 500 else "")
            progress_fn(f"  [prompt:user] {preview}")
        progress_fn(f"  [prompt:params] max_new_tokens={max_new_tokens}, temperature={temperature:.2f}, top_p={top_p:.2f}")
    if isinstance(llm, OpenAILlm):
        return _chat_generate_openai(llm, messages, max_new_tokens=max_new_tokens, temperature=temperature, top_p=top_p)
    if isinstance(llm, GeminiLlm):
        return _chat_generate_gemini(llm, messages, max_new_tokens=max_new_tokens, temperature=temperature, top_p=top_p)
    if isinstance(llm, GroqLlm):
        return _chat_generate_groq(llm, messages, max_new_tokens=max_new_tokens, temperature=temperature, top_p=top_p)
    import logging
    tokenizer = llm.tokenizer
    model = llm.model
    _log = logging.getLogger("transformers.generation.configuration_utils")
    _level = _log.level
    _log.setLevel(logging.ERROR)
    progress_fn = get_progress_log()
    try:
        prompt = None
        if hasattr(tokenizer, "apply_chat_template"):
            try:
                prompt = tokenizer.apply_chat_template(
                    messages, tokenize=False, add_generation_prompt=True
                )
            except ValueError:
                pass
        if prompt is None:
            prompt = "\n\n".join(f'{m["role"]}: {m["content"]}' for m in messages) + "\n\n"

        inputs = tokenizer([prompt], return_tensors="pt")
        try:
            dev = getattr(model, "device", None)
            if dev is None:
                p = next(model.parameters(), None)
                dev = getattr(p, "device", None) if p is not None else None
            if dev is not None:
                inputs = inputs.to(dev)
        except Exception:
            pass

        pad_token_id = getattr(tokenizer, "pad_token_id", None)
        if pad_token_id is None:
            pad_token_id = getattr(tokenizer, "eos_token_id", None)
        t = max(1e-7, min(2.0, float(temperature)))
        if getattr(model, "generation_config", None) is not None:
            model.generation_config.do_sample = True
            model.generation_config.temperature = t
            model.generation_config.top_p = top_p
            model.generation_config.repetition_penalty = repetition_penalty

        max_attempts = min(oom_retries + 1, len(OOM_RETRY_FACTORS))
        last_error = None
        for attempt in range(max_attempts):
            factor = OOM_RETRY_FACTORS[attempt]
            current_tokens = max(OOM_MIN_TOKENS, int(max_new_tokens * factor))
            if attempt > 0 and progress_fn:
                progress_fn(f"  OOM retry {attempt}, max_new_tokens={current_tokens} (was {max_new_tokens})")
            streamer = _ProgressStreamer(progress_fn, step=25) if progress_fn else None
            gen_kwargs = dict(
                **inputs,
                max_new_tokens=current_tokens,
                do_sample=True,
                temperature=t,
                top_p=top_p,
                repetition_penalty=repetition_penalty,
                pad_token_id=pad_token_id,
            )
            if streamer is not None:
                gen_kwargs["streamer"] = streamer
            try:
                try:
                    generated = model.generate(**gen_kwargs)
                except RuntimeError as e:
                    if _is_oom_error(e):
                        last_error = e
                        release_memory()
                        time.sleep(2)
                        continue
                    if "probability tensor" in str(e) or "nan" in str(e).lower() or "inf" in str(e).lower():
                        if getattr(model, "generation_config", None) is not None:
                            model.generation_config.do_sample = False
                        gen_kwargs["do_sample"] = False
                        gen_kwargs.pop("temperature", None)
                        gen_kwargs.pop("top_p", None)
                        gen_kwargs.pop("repetition_penalty", None)
                        if "streamer" in gen_kwargs:
                            gen_kwargs.pop("streamer")
                        generated = model.generate(**gen_kwargs)
                    else:
                        raise
                input_len = inputs["input_ids"].shape[-1]
                new_tokens = generated[0][input_len:]
                return tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
            except Exception as e:
                if _is_oom_error(e):
                    last_error = e
                    release_memory()
                    time.sleep(2)
                    continue
                raise
        raise GenerationOOMError(
            f"Generation OOM after {max_attempts} attempts (max_new_tokens down to {OOM_MIN_TOKENS})"
        ) from last_error
    finally:
        _log.setLevel(_level)
