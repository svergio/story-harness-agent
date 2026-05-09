from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_review_script_file(gen_dir: Path, review_result: Any) -> None:
    lines = [
        f"score: {getattr(review_result, 'score', '')}",
        f"pass: {getattr(review_result, 'pass_ok', '')}",
        f"word_count: {getattr(review_result, 'word_count', '')}",
        f"reading_time_minutes: {getattr(review_result, 'reading_time_minutes', '')}",
        "reasons: " + (getattr(review_result, "reasons", "") or ""),
        "feedback: " + (getattr(review_result, "feedback", "") or ""),
    ]
    (gen_dir / "review_script.txt").write_text("\n".join(lines), encoding="utf-8")


def write_review_draft_file(gen_dir: Path, review_result: Any) -> None:
    lines = [
        f"score: {getattr(review_result, 'score', '')}",
        f"pass: {getattr(review_result, 'pass_ok', '')}",
        f"word_count: {getattr(review_result, 'word_count', '')}",
        f"reading_time_minutes: {getattr(review_result, 'reading_time_minutes', '')}",
        "reasons: " + (getattr(review_result, "reasons", "") or ""),
        "feedback: " + (getattr(review_result, "feedback", "") or ""),
    ]
    (gen_dir / "review_draft.txt").write_text("\n".join(lines), encoding="utf-8")


def write_stage_checkpoint(gen_dir: Path, stage: str, profile_idx: int, attempt: int) -> None:
    (gen_dir / "checkpoint.json").write_text(
        json.dumps({"stage": stage, "profile_idx": profile_idx, "attempt": attempt}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def write_oom_state(gen_dir: Path, stage: str, profile_idx: int, chunk_tokens: int, **extra: Any) -> None:
    data = {"stage": stage, "profile_idx": profile_idx, "chunk_tokens": chunk_tokens, **extra}
    (gen_dir / "oom_state.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def clear_oom_state(gen_dir: Path) -> None:
    p = gen_dir / "oom_state.json"
    if p.exists():
        p.unlink()
