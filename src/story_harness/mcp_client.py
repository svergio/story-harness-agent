from __future__ import annotations

import asyncio
import functools
import importlib.util
import json
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, TypeVar

from langchain_core.tools import BaseTool

from story_harness.config import project_root
from story_harness.tools import RunState, make_tool, register_tool

log = logging.getLogger(__name__)

T = TypeVar("T")
UNSAFE_NAME = re.compile(r"[^A-Za-z0-9_-]")
LIST_TIMEOUT = 60
CALL_TIMEOUT = 120


def _attr(obj: Any, *names: str) -> Any:
    for name in names:
        value = getattr(obj, name, None)
        if value is not None:
            return value
    return None


def _run(make: Callable[[], Awaitable[T]], timeout: float) -> T:
    async def bounded() -> T:
        return await asyncio.wait_for(make(), timeout)

    # A worker thread keeps this safe when the caller already runs an event loop.
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, bounded()).result()


@asynccontextmanager
async def _session(spec: dict[str, Any]) -> AsyncIterator[Any]:
    from mcp import ClientSession

    if spec.get("url"):
        try:
            from mcp.client.streamable_http import streamable_http_client as http_client
        except ImportError:
            from mcp.client.streamable_http import streamablehttp_client as http_client
        transport = http_client(spec["url"])
    else:
        from mcp import StdioServerParameters
        from mcp.client.stdio import get_default_environment, stdio_client

        env = {**get_default_environment(), **{k: str(v) for k, v in (spec.get("env") or {}).items()}}
        transport = stdio_client(StdioServerParameters(command=spec["command"], args=[str(a) for a in spec.get("args") or []], env=env))
    async with transport as streams:
        async with ClientSession(streams[0], streams[1]) as session:
            await session.initialize()
            yield session


async def _list_tools(spec: dict[str, Any]) -> list[Any]:
    async with _session(spec) as session:
        return list((await session.list_tools()).tools)


async def _call_tool(spec: dict[str, Any], name: str, args: dict[str, Any]) -> Any:
    async with _session(spec) as session:
        return await session.call_tool(name, args)


def result_text(result: Any) -> str:
    parts = [_attr(item, "text") or json.dumps(item.model_dump(mode="json"), ensure_ascii=False) for item in getattr(result, "content", None) or []]
    text = "\n".join(parts) or json.dumps(_attr(result, "structured_content", "structuredContent") or {}, ensure_ascii=False)
    if _attr(result, "is_error", "isError"):
        raise RuntimeError(text)
    return text


def tool_name(server: str, tool: str) -> str:
    return f"mcp__{UNSAFE_NAME.sub('_', server)}__{UNSAFE_NAME.sub('_', tool)}"[:64]


def _caller(spec: dict[str, Any], name: str) -> Callable[..., str]:
    def call(**args: Any) -> str:
        return result_text(_run(lambda: _call_tool(spec, name, args), CALL_TIMEOUT))

    return call


def _server_tools(server: str, spec: dict[str, Any]) -> list[BaseTool]:
    if not spec.get("url") and not spec.get("command"):
        raise ValueError("needs command or url")
    tools = []
    for tool in _run(lambda: _list_tools(spec), LIST_TIMEOUT):
        schema = _attr(tool, "input_schema", "inputSchema") or {"type": "object", "properties": {}}
        description = f"[MCP {server}] {tool.description or tool.name}"
        tools.append(make_tool(tool_name(server, tool.name), description, _caller(spec, tool.name), schema))
    return tools


def read_servers(path: Path) -> dict[str, dict[str, Any]]:
    servers = json.loads(path.read_text(encoding="utf-8")).get("mcpServers") or {}
    if not isinstance(servers, dict) or not all(isinstance(spec, dict) for spec in servers.values()):
        raise ValueError("mcpServers must map server names to objects")
    return servers


def load_mcp_tools(path: Path) -> list[BaseTool]:
    if not path.is_file():
        log.info("no %s; MCP tools off", path.name)
        return []
    try:
        servers = read_servers(path)
    except (OSError, ValueError, AttributeError) as exc:
        log.warning("%s ignored: %s", path.name, exc)
        return []
    if not servers:
        return []
    if importlib.util.find_spec("mcp") is None:
        log.warning("mcp.json lists servers but the mcp package is missing (pip install 'story-harness-agent[mcp]')")
        return []
    tools: list[BaseTool] = []
    for server, spec in servers.items():
        try:
            tools.extend(_server_tools(server, spec))
        except Exception as exc:  # noqa: BLE001
            log.warning("MCP server %s skipped: %s", server, exc)
    return tools


@functools.cache
def cached_mcp_tools(path: Path) -> tuple[BaseTool, ...]:
    return tuple(load_mcp_tools(path))


@register_tool("mcp")
def _mcp(state: RunState) -> list[BaseTool] | None:
    tools = state.services.get("mcp_tools")
    if tools is None:
        tools = cached_mcp_tools(project_root() / "mcp.json")
    return list(tools) or None
