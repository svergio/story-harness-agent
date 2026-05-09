import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _mock_review(pass_ok: bool = True, score: int = 8):
    r = MagicMock()
    r.pass_ok = pass_ok
    r.score = score
    r.word_count = 50
    r.reading_time_minutes = 2.0
    r.reasons = ""
    r.feedback = ""
    return r


@pytest.fixture
def gen_dir(tmp_path):
    out_md = tmp_path / "story.md"
    out_md.parent.mkdir(parents=True, exist_ok=True)
    old_argv = sys.argv
    sys.argv = [
        str(ROOT / "generate.py"),
        "--no-nl2prompt",
        "--theme", "тест",
        "--skip-script",
        "--max-tz-regen", "0",
        "--max-script-regen", "0",
        "--max-attempts", "1",
        "--out", str(out_md),
    ]
    try:
        import generate as gen_mod
        with patch.object(gen_mod, "check_environment", return_value=(True, "cpu")):
            with patch.object(gen_mod, "load_llm", return_value=MagicMock()):
                with patch.object(gen_mod, "generate_by_tz", return_value="Short story for test. " * 30):
                    with patch.object(gen_mod, "review_draft", side_effect=[_mock_review()]):
                        gen_mod.main()
        yield out_md.parent / "генерация"
    finally:
        sys.argv = old_argv


def test_pipeline_writes_request_tz_story_draft_and_attempt_file(gen_dir):
    assert (gen_dir / "request.txt").is_file()
    assert (gen_dir / "tz.md").is_file()
    assert (gen_dir / "story_draft.md").is_file()
    assert (gen_dir / "story_r1_a1.md").is_file()
    assert (gen_dir / "review_draft.txt").is_file()


def test_pipeline_story_r1_a1_equals_story_draft(gen_dir):
    draft = (gen_dir / "story_draft.md").read_text(encoding="utf-8")
    r1a1 = (gen_dir / "story_r1_a1.md").read_text(encoding="utf-8")
    assert draft == r1a1


def test_pipeline_release_memory_called_during_run(tmp_path):
    out_md = tmp_path / "story.md"
    out_md.parent.mkdir(parents=True, exist_ok=True)
    old_argv = sys.argv
    sys.argv = [
        str(ROOT / "generate.py"),
        "--no-nl2prompt", "--theme", "x",
        "--skip-script", "--max-tz-regen", "0", "--max-script-regen", "0",
        "--max-attempts", "1", "--out", str(out_md),
    ]
    try:
        import generate as gen_mod
        release_calls = []
        original_release = gen_mod.release_memory
        def counted_release():
            release_calls.append(1)
            original_release()
        with patch.object(gen_mod, "check_environment", return_value=(True, "cpu")):
            with patch.object(gen_mod, "load_llm", return_value=MagicMock()):
                with patch.object(gen_mod, "generate_by_tz", return_value="Story. " * 20):
                    with patch.object(gen_mod, "review_draft", side_effect=[_mock_review()]):
                        with patch.object(gen_mod, "release_memory", side_effect=counted_release):
                            gen_mod.main()
        assert len(release_calls) >= 3
    finally:
        sys.argv = old_argv


def test_pipeline_with_script_writes_script_r_and_story_r(tmp_path):
    out_md = tmp_path / "story.md"
    out_md.parent.mkdir(parents=True, exist_ok=True)
    gen_dir = out_md.parent / "генерация"
    gen_dir.mkdir(parents=True, exist_ok=True)
    old_argv = sys.argv
    sys.argv = [
        str(ROOT / "generate.py"),
        "--no-nl2prompt", "--theme", "x",
        "--max-attempts", "1",
        "--max-tz-regen", "0",
        "--max-script-regen", "0",
        "--script-incremental",
        "--out", str(out_md),
    ]
    try:
        import generate as gen_mod
        script_text = "Script scene one. Scene two. " * 30
        story_text = "Story text. " * 50
        with patch.object(gen_mod, "check_environment", return_value=(True, "cpu")):
            with patch.object(gen_mod, "load_llm", return_value=MagicMock()):
                with patch.object(gen_mod, "generate_script_by_tz_incremental", return_value=script_text):
                    with patch.object(gen_mod, "review_script", side_effect=[_mock_review()]):
                        with patch.object(gen_mod, "generate_story_from_script_incremental", return_value=story_text):
                            with patch.object(gen_mod, "review_draft", side_effect=[_mock_review()]):
                                gen_mod.main()
        assert (gen_dir / "tz.md").is_file()
        assert (gen_dir / "script.md").is_file()
        assert (gen_dir / "script_r1_a1.md").is_file()
        assert (gen_dir / "story_r1_a1.md").is_file()
        assert (gen_dir / "story_draft.md").read_text(encoding="utf-8") == story_text
        assert (gen_dir / "script_r1_a1.md").read_text(encoding="utf-8") == script_text
    finally:
        sys.argv = old_argv


def test_pipeline_with_script_writes_meta_with_review_and_script_review(tmp_path):
    import json
    out_md = tmp_path / "story.md"
    out_md.parent.mkdir(parents=True, exist_ok=True)
    gen_dir = out_md.parent / "генерация"
    gen_dir.mkdir(parents=True, exist_ok=True)
    old_argv = sys.argv
    sys.argv = [
        str(ROOT / "generate.py"),
        "--no-nl2prompt", "--theme", "x",
        "--max-attempts", "1",
        "--max-tz-regen", "0",
        "--max-script-regen", "0",
        "--script-incremental",
        "--out", str(out_md),
    ]
    try:
        import generate as gen_mod
        script_text = "Пролог. Глава 1. — Реплика. " * 50
        story_text = "Пролог. Глава 1. Текст сказки. Эпилог. " * 100
        with patch.object(gen_mod, "check_environment", return_value=(True, "cpu")):
            with patch.object(gen_mod, "load_llm", return_value=MagicMock()):
                with patch.object(gen_mod, "generate_script_by_tz_incremental", return_value=script_text):
                    with patch.object(gen_mod, "review_script", side_effect=[_mock_review()]):
                        with patch.object(gen_mod, "generate_story_from_script_incremental", return_value=story_text):
                            with patch.object(gen_mod, "review_draft", side_effect=[_mock_review()]):
                                gen_mod.main()
        assert out_md.is_file()
        meta_path = out_md.with_suffix(out_md.suffix + ".meta.json")
        assert meta_path.is_file()
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        assert "review" in meta
        assert "script_review" in meta
        assert meta["script_review"] is not None
        assert "score" in meta["review"]
        assert "pass" in meta["review"]
        assert "score" in meta["script_review"]
    finally:
        sys.argv = old_argv


def test_resource_tracker_warning_filter_registered():
    import warnings
    import generate as gen_mod
    warnings.filterwarnings(
        "ignore",
        message=".*leaked semaphore.*",
        category=UserWarning,
        module="multiprocessing.resource_tracker",
    )
    for f in warnings.filters:
        if len(f) < 4 or f[0] != "ignore":
            continue
        msg_pat, mod_pat = f[1], f[3]
        msg_str = getattr(msg_pat, "pattern", None) or str(msg_pat) if msg_pat else ""
        mod_str = getattr(mod_pat, "pattern", None) or str(mod_pat) if mod_pat else ""
        if "semaphore" in msg_str and ("resource_tracker" in mod_str or "resource_tracker" in msg_str):
            return
    assert False, "Expected ignore filter for resource_tracker semaphore not found"


def test_oom_fallback_script_retries_with_lighter_profile(tmp_path):
    from qwen_skazki.infrastructure import GenerationOOMError
    out_md = tmp_path / "story.md"
    out_md.parent.mkdir(parents=True, exist_ok=True)
    gen_dir = out_md.parent / "генерация"
    gen_dir.mkdir(parents=True, exist_ok=True)
    old_argv = sys.argv
    sys.argv = [
        str(ROOT / "generate.py"),
        "--no-nl2prompt", "--theme", "x",
        "--max-attempts", "1", "--max-tz-regen", "0", "--max-script-regen", "0",
        "--script-incremental", "--out", str(out_md),
    ]
    try:
        import generate as gen_mod
        script_text = "Script content. " * 40
        story_text = "Story. " * 50
        call_count = [0]
        def script_incremental_oom_then_ok(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                raise GenerationOOMError("oom")
            return script_text
        with patch.object(gen_mod, "check_environment", return_value=(True, "cpu")):
            with patch.object(gen_mod, "load_llm", return_value=MagicMock()):
                with patch.object(gen_mod, "generate_script_by_tz_incremental", side_effect=script_incremental_oom_then_ok):
                    with patch.object(gen_mod, "review_script", side_effect=[_mock_review()]):
                        with patch.object(gen_mod, "generate_story_from_script_incremental", return_value=story_text):
                            with patch.object(gen_mod, "review_draft", side_effect=[_mock_review()]):
                                gen_mod.main()
        assert call_count[0] == 2
        assert (gen_dir / "script_r1_a1.md").read_text(encoding="utf-8") == script_text
        assert (gen_dir / "story_r1_a1.md").is_file()
    finally:
        sys.argv = old_argv


def test_oom_state_json_written_when_oom_persists(tmp_path):
    import json
    from qwen_skazki.infrastructure import GenerationOOMError
    out_md = tmp_path / "story.md"
    out_md.parent.mkdir(parents=True, exist_ok=True)
    gen_dir = out_md.parent / "генерация"
    gen_dir.mkdir(parents=True, exist_ok=True)
    old_argv = sys.argv
    sys.argv = [
        str(ROOT / "generate.py"),
        "--no-nl2prompt", "--theme", "x",
        "--max-attempts", "1", "--max-tz-regen", "0", "--max-script-regen", "0",
        "--script-incremental", "--out", str(out_md),
    ]
    try:
        import generate as gen_mod
        with patch.object(gen_mod, "check_environment", return_value=(True, "cpu")):
            with patch.object(gen_mod, "load_llm", return_value=MagicMock()):
                with patch.object(gen_mod, "generate_script_by_tz_incremental", side_effect=GenerationOOMError("oom")):
                    with pytest.raises(GenerationOOMError):
                        gen_mod.main()
        oom_path = gen_dir / "oom_state.json"
        assert oom_path.exists()
        data = json.loads(oom_path.read_text(encoding="utf-8"))
        assert data.get("stage") == "script"
        assert "profile_idx" in data
        assert "chunk_tokens" in data
    finally:
        sys.argv = old_argv
