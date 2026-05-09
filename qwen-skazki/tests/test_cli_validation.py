import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_cli_skip_script_and_script_incremental_incompatible():
    old_argv = sys.argv
    sys.argv = [
        str(ROOT / "generate.py"),
        "--skip-script",
        "--script-incremental",
        "--no-nl2prompt",
        "--theme", "x",
        "--out", "/tmp/out.md",
    ]
    try:
        import generate as gen_mod
        with pytest.raises(SystemExit) as exc_info:
            gen_mod.main()
        assert exc_info.value.code != 0
        assert "несовместимы" in str(exc_info.value)
    finally:
        sys.argv = old_argv


def test_cli_skip_script_and_max_tz_regen_incompatible():
    old_argv = sys.argv
    sys.argv = [
        str(ROOT / "generate.py"),
        "--skip-script",
        "--max-tz-regen", "1",
        "--no-nl2prompt",
        "--theme", "x",
        "--out", "/tmp/out.md",
    ]
    try:
        import generate as gen_mod
        with pytest.raises(SystemExit) as exc_info:
            gen_mod.main()
        assert exc_info.value.code != 0
        assert "max-tz-regen" in str(exc_info.value) or "несовместимы" in str(exc_info.value)
    finally:
        sys.argv = old_argv


def test_cli_skip_script_and_max_script_regen_incompatible():
    old_argv = sys.argv
    sys.argv = [
        str(ROOT / "generate.py"),
        "--skip-script",
        "--max-script-regen", "1",
        "--no-nl2prompt",
        "--theme", "x",
        "--out", "/tmp/out.md",
    ]
    try:
        import generate as gen_mod
        with pytest.raises(SystemExit) as exc_info:
            gen_mod.main()
        assert exc_info.value.code != 0
        assert "max-script-regen" in str(exc_info.value) or "несовместимы" in str(exc_info.value)
    finally:
        sys.argv = old_argv
