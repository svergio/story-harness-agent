from __future__ import annotations

import re
from typing import Optional

from qwen_skazki.infrastructure.llm import get_progress_log

META_TAIL_PATTERN = re.compile(
    r"\n\s*(Это написанная сказка|Вот несколько шагов|что можно улучшить|Построение исторических|"
    r"Одобрение и оценка|Развивающее действие|Глубокий финал|Эта сказка будет интересна).*",
    re.IGNORECASE | re.DOTALL,
)

THINK_BLOCK_PATTERN = re.compile(r'<think>.*?</think>', re.DOTALL | re.IGNORECASE)
THINK_OPEN_PATTERN = re.compile(r'<think>.*', re.DOTALL | re.IGNORECASE)


def strip_think_blocks(text: str) -> tuple[str, list[str]]:
    s = text or ""
    think_blocks = []
    for match in THINK_BLOCK_PATTERN.finditer(s):
        think_blocks.append(match.group(0))
    s = THINK_BLOCK_PATTERN.sub('', s)
    open_match = THINK_OPEN_PATTERN.search(s)
    if open_match:
        think_blocks.append(open_match.group(0))
    s = THINK_OPEN_PATTERN.sub('', s)
    return s.strip(), think_blocks


def strip_meta_tail(text: str) -> str:
    cleaned, think_blocks = strip_think_blocks(text)
    progress_fn = get_progress_log()
    if think_blocks and progress_fn:
        for i, block in enumerate(think_blocks, 1):
            block_content = block.replace('<think>', '').replace('</think>', '').strip()
            preview = block_content[:300] + ('...' if len(block_content) > 300 else '')
            progress_fn(f"  [reasoning {i}] {preview}")
    s = (cleaned or "").strip()
    m = META_TAIL_PATTERN.search(s)
    if m:
        s = s[: m.start()].rstrip()
    return s


def extract_json_block(text: str) -> Optional[str]:
    if not text:
        return None
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return None
    return m.group(0)


def truncate_text(
    text: str,
    max_chars: int,
    head_chars: Optional[int] = None,
    tail_chars: Optional[int] = None,
    omit_label: str = "[... опущено ...]",
) -> str:
    s = (text or "").strip()
    if len(s) <= max_chars:
        return s
    if head_chars is None:
        head_chars = max_chars // 2
    if tail_chars is None:
        tail_chars = max_chars // 2
    head = s[:head_chars].rstrip()
    tail = s[-tail_chars:].lstrip()
    return f"{head}\n\n{omit_label}\n\n{tail}"
