import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from qwen_skazki.application.persistence import (
    clear_oom_state,
    write_oom_state,
    write_review_draft_file,
    write_review_script_file,
    write_stage_checkpoint,
)


def test_write_review_script_file(tmp_path):
    r = MagicMock()
    r.score = 7
    r.pass_ok = True
    r.word_count = 1000
    r.reading_time_minutes = 10.0
    r.reasons = "ok"
    r.feedback = "fix ending"
    write_review_script_file(tmp_path, r)
    content = (tmp_path / "review_script.txt").read_text(encoding="utf-8")
    assert "score: 7" in content
    assert "pass: True" in content
    assert "word_count: 1000" in content
    assert "fix ending" in content


def test_write_review_draft_file(tmp_path):
    r = MagicMock()
    r.score = 6
    r.pass_ok = False
    r.word_count = 500
    r.reading_time_minutes = 5.0
    r.reasons = "short"
    r.feedback = "add more"
    write_review_draft_file(tmp_path, r)
    content = (tmp_path / "review_draft.txt").read_text(encoding="utf-8")
    assert "score: 6" in content
    assert "pass: False" in content
    assert "add more" in content


def test_write_stage_checkpoint(tmp_path):
    write_stage_checkpoint(tmp_path, "script", 1, 2)
    data = json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf-8").strip())
    assert data["stage"] == "script"
    assert data["profile_idx"] == 1
    assert data["attempt"] == 2


def test_write_oom_state_with_extra(tmp_path):
    write_oom_state(tmp_path, "story_from_script", 0, 2000, story_tail_words=800)
    data = json.loads((tmp_path / "oom_state.json").read_text(encoding="utf-8"))
    assert data["stage"] == "story_from_script"
    assert data["profile_idx"] == 0
    assert data["chunk_tokens"] == 2000
    assert data["story_tail_words"] == 800


def test_clear_oom_state_removes_file(tmp_path):
    (tmp_path / "oom_state.json").write_text("{}", encoding="utf-8")
    assert (tmp_path / "oom_state.json").exists()
    clear_oom_state(tmp_path)
    assert not (tmp_path / "oom_state.json").exists()


def test_clear_oom_state_no_file(tmp_path):
    clear_oom_state(tmp_path)
