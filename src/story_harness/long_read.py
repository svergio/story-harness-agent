from __future__ import annotations

import hashlib

FOLD_PREFIX = "[folded #"


class FoldStore:
    def __init__(self, budget_chars: int = 8_000, preview_chars: int = 300) -> None:
        self.budget_chars = budget_chars
        self.preview_chars = preview_chars
        self._texts: dict[str, str] = {}

    def fold(self, text: str, label: str = "") -> str:
        if len(text) <= self.budget_chars:
            return text
        handle = hashlib.sha1(text.encode("utf-8", errors="replace")).hexdigest()[:10]
        self._texts[handle] = text
        head = " ".join(text[: self.preview_chars].split())
        source = f" {label}" if label else ""
        return (
            f"{FOLD_PREFIX}{handle}{source} chars={len(text)}] {head} ... "
            f'call recall(handle="{handle}", offset=0, limit={self.budget_chars}) to read it'
        )

    def recall(self, handle: str, offset: int = 0, limit: int = 4_000) -> str:
        key = (handle or "").strip().lstrip("#")
        text = self._texts.get(key)
        if text is None:
            raise KeyError(f"unknown handle {handle!r}; only folds from this run are kept")
        start = max(0, min(int(offset), len(text)))
        end = min(len(text), start + max(1, min(int(limit), self.budget_chars)))
        more = f'\n[{start}-{end} of {len(text)} chars; recall(handle="{key}", offset={end}) for more]'
        return text[start:end] + (more if end < len(text) else "")
