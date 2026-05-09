import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_run_review_metrics_only_exits_zero_and_prints_metrics(tmp_path, capsys):
    (tmp_path / "tz.md").write_text("ТЗ: сказка про волка.", encoding="utf-8")
    story = "Пролог. Жили-были. Глава 1. Текст главы. Глава 2. Ещё текст. Эпилог. Конец."
    (tmp_path / "story.md").write_text(story, encoding="utf-8")
    old_argv = sys.argv
    sys.argv = [
        "run_review.py",
        "--tz", str(tmp_path / "tz.md"),
        "--story", str(tmp_path / "story.md"),
        "--metrics-only",
    ]
    try:
        import run_review as run_review_mod
        run_review_mod.main()
        out = capsys.readouterr().out
        assert "word_count:" in out
        assert "reading_time_minutes:" in out
        assert "validation_passed:" in out
        assert "validation_issues:" in out
        assert "structure_issues:" in out
    finally:
        sys.argv = old_argv


def test_run_review_metrics_only_missing_story_file_exits_nonzero(tmp_path):
    (tmp_path / "tz.md").write_text("ТЗ.", encoding="utf-8")
    story_path = tmp_path / "story.md"
    assert not story_path.exists()
    old_argv = sys.argv
    sys.argv = [
        "run_review.py",
        "--tz", str(tmp_path / "tz.md"),
        "--story", str(story_path),
        "--metrics-only",
    ]
    try:
        import run_review as run_review_mod
        with pytest.raises(SystemExit) as exc_info:
            run_review_mod.main()
        assert exc_info.value.code != 0
    finally:
        sys.argv = old_argv
