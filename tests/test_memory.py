from __future__ import annotations

import subprocess
import sys

import pytest
from conftest import ScriptedChat
from langchain_core.messages import AIMessage

from story_harness.loop import run_agent_loop
from story_harness.memory import LIMITS, MemoryStore, memory_snapshot
from story_harness.skills import SkillLibrary
from story_harness.tools import RunState, build_tools


def test_memory_add_survives_fresh_store(tmp_path):
    root = tmp_path / "memory"
    MemoryStore(root).apply("add", "memory", "Лиса Алиса боится воды.")
    MemoryStore(root).apply("add", "user", "Читателю 6 лет, любит котов.")

    fresh = MemoryStore(root)
    assert fresh.entries("memory") == ["Лиса Алиса боится воды."]
    assert fresh.entries("user") == ["Читателю 6 лет, любит котов."]
    assert (root / "MEMORY.md").is_file() and (root / "USER.md").is_file()


def test_memory_survives_real_subprocess(tmp_path):
    root = tmp_path / "memory"
    script = "import sys; from pathlib import Path; from story_harness.memory import MemoryStore; print(MemoryStore(Path(sys.argv[1])).apply('add', 'memory', sys.argv[2]))"
    out = subprocess.run([sys.executable, "-c", script, str(root), "Ключ спрятан под дубом."], capture_output=True, text=True, check=True)
    assert out.stdout.startswith("ok;")
    assert MemoryStore(root).entries("memory") == ["Ключ спрятан под дубом."]

    MemoryStore(root).apply("add", "memory", "Ёж знает про ключ.")
    read = "import sys; from pathlib import Path; from story_harness.memory import MemoryStore; print('|'.join(MemoryStore(Path(sys.argv[1])).entries('memory')))"
    out = subprocess.run([sys.executable, "-c", read, str(root)], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "Ключ спрятан под дубом.|Ёж знает про ключ."


def test_memory_replace_remove_and_caps(tmp_path):
    store = MemoryStore(tmp_path)
    store.apply("add", "memory", "Алиса рыжая.")
    store.apply("add", "memory", "Ёж Петя.")
    assert store.apply("add", "memory", "Ёж Петя.").startswith("already present")
    store.apply("replace", "memory", "Алиса огненно-рыжая.", old_text="рыжая")
    store.apply("remove", "memory", old_text="Петя")
    assert store.entries("memory") == ["Алиса огненно-рыжая."]
    with pytest.raises(ValueError, match="exactly one"):
        store.apply("remove", "memory", old_text="нет такого")
    with pytest.raises(ValueError, match="exceed"):
        store.apply("add", "user", "x" * (LIMITS["user"] + 1))
    with pytest.raises(ValueError):
        store.apply("add", "vault", "x")
    store.apply("add", "memory", "a § b")
    assert store.entries("memory")[-1] == "a  b"


def test_memory_tool_and_snapshot_in_loop(config, project, tmp_path, make_ctx):
    state = RunState(role="writer", config=config, project=project, skills=SkillLibrary(tmp_path))
    tools, _ = build_tools(["memory"], state)
    assert tools[0].invoke({"action": "add", "content": "Лиса Алиса боится воды."}).startswith("ok;")
    assert "TOOL_ERROR" in tools[0].invoke({"action": "replace", "old_text": "нет", "content": "x"})
    assert "Лиса Алиса боится воды." in memory_snapshot(project)

    chat = ScriptedChat([AIMessage(content="Помню.")])
    run_agent_loop("critic", "Проверь.", make_ctx(chat))
    system = chat.calls[0]["messages"][0].content
    assert "# Persistent memory" in system and "Лиса Алиса боится воды." in system
