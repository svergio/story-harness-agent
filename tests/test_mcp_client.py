from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from story_harness import mcp_client
from story_harness.config import load_config
from story_harness.mcp_client import cached_mcp_tools, load_mcp_tools, tool_name
from story_harness.skills import SkillLibrary
from story_harness.tools import RunState, build_tools

ROOT = Path(__file__).resolve().parents[1]
SERVER = """
try:
    from mcp.server.mcpserver import MCPServer as Server
except ImportError:
    from mcp.server.fastmcp import FastMCP as Server

app = Server("demo")


@app.tool()
def echo(text: str) -> str:
    return "echo:" + text


app.run()
"""


def test_loader_returns_empty_without_or_with_bad_mcp_json(tmp_path):
    path = tmp_path / "mcp.json"
    assert load_mcp_tools(path) == []
    for raw in ("{not json", '{"mcpServers": []}', '{"mcpServers": {"x": 1}}', "[]", '{"mcpServers": {}}'):
        path.write_text(raw, encoding="utf-8")
        assert load_mcp_tools(path) == []


def test_failed_server_is_skipped(tmp_path):
    pytest.importorskip("mcp")
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"mcpServers": {"bad": {"args": []}, "gone": {"command": str(tmp_path / "missing-binary")}}}), encoding="utf-8")
    assert load_mcp_tools(path) == []


def test_cli_and_config_start_without_mcp_json(tmp_path, monkeypatch, project):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "story.example.yaml").write_text((ROOT / "config" / "story.example.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    story = Path(sys.executable).with_name("story")
    out = subprocess.run([str(story), "--help"], cwd=tmp_path, capture_output=True, text=True, env={**os.environ, "PYTHONWARNINGS": "ignore"})
    assert out.returncode == 0 and "--plan" in out.stdout

    monkeypatch.chdir(tmp_path)
    cached_mcp_tools.cache_clear()
    config = load_config(env={})
    state = RunState(role="writer", config=config, project=project, skills=SkillLibrary(tmp_path))
    tools, skipped = build_tools(config.roles["writer"].tools, state)
    assert "mcp" in skipped
    assert not any(t.name.startswith("mcp__") for t in tools)
    cached_mcp_tools.cache_clear()


def test_tool_name_is_sanitized():
    assert tool_name("web search", "find.page") == "mcp__web_search__find_page"
    assert len(tool_name("s" * 40, "t" * 40)) == 64


def test_stdio_server_round_trip(tmp_path, config, project):
    pytest.importorskip("mcp")
    script = tmp_path / "server.py"
    script.write_text(SERVER, encoding="utf-8")
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"mcpServers": {"demo": {"command": sys.executable, "args": [str(script)]}}}), encoding="utf-8")

    tools = load_mcp_tools(path)
    assert [t.name for t in tools] == ["mcp__demo__echo"]
    assert tools[0].invoke({"text": "лиса"}) == "echo:лиса"

    state = RunState(role="writer", config=config, project=project, skills=SkillLibrary(tmp_path), services={"mcp_tools": tools})
    built, skipped = build_tools(["mcp"], state)
    assert [t.name for t in built] == ["mcp__demo__echo"] and not skipped
    assert mcp_client.result_text(type("R", (), {"content": [], "structured_content": {"a": 1}, "is_error": False})()) == '{"a": 1}'
