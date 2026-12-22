from __future__ import annotations

import difflib
import functools
import posixpath
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel

from story_harness.config import StoryConfig
from story_harness.domain import StoryProject
from story_harness.long_read import FoldStore
from story_harness.plan_board import PlanBoard
from story_harness.skills import SkillLibrary
from story_harness.textutil import word_count
from story_harness.thinking import DESCRIPTION as THINKING_DESCRIPTION
from story_harness.thinking import ThinkingSession, ThoughtInput

TOOL_ERROR = "TOOL_ERROR"


@dataclass
class RunState:
    role: str
    config: StoryConfig
    project: StoryProject
    skills: SkillLibrary
    allowed_writes: frozenset[str] = frozenset()
    ask_user: Callable[[str], str] | None = None
    services: dict[str, Any] = field(default_factory=dict)
    thinking: ThinkingSession = field(default_factory=ThinkingSession)
    folds: FoldStore = field(default_factory=FoldStore)
    written: list[str] = field(default_factory=list)
    baselines: dict[str, str] = field(default_factory=dict)


ToolFactory = Callable[[RunState], BaseTool | Sequence[BaseTool] | None]
TOOL_FACTORIES: dict[str, ToolFactory] = {}


def register_tool(name: str) -> Callable[[ToolFactory], ToolFactory]:
    def decorator(factory: ToolFactory) -> ToolFactory:
        TOOL_FACTORIES[name] = factory
        return factory

    return decorator


def tool_error(exc: BaseException) -> str:
    return f"{TOOL_ERROR}: {type(exc).__name__}: {exc}"


def wrap(fn: Callable[..., Any]) -> Callable[..., str]:
    @functools.wraps(fn)
    def inner(*args: Any, **kwargs: Any) -> str:
        try:
            return str(fn(*args, **kwargs))
        except Exception as exc:  # noqa: BLE001
            return tool_error(exc)

    return inner


def make_tool(name: str, description: str, fn: Callable[..., Any], args_schema: type[BaseModel] | dict[str, Any] | None = None) -> BaseTool:
    return StructuredTool.from_function(func=wrap(fn), name=name, description=description, args_schema=args_schema)


def build_tools(names: Iterable[str], state: RunState) -> tuple[list[BaseTool], list[str]]:
    tools: list[BaseTool] = []
    skipped: list[str] = []
    seen: set[str] = set()
    for name in dict.fromkeys(names):
        factory = TOOL_FACTORIES.get(name)
        built = factory(state) if factory else None
        if built is None:
            skipped.append(name)
            continue
        for tool in [built] if isinstance(built, BaseTool) else built:
            if tool.name not in seen:
                seen.add(tool.name)
                tools.append(tool)
    return tools, skipped


def normalize_rel(path: str) -> str:
    return posixpath.normpath(str(path).replace("\\", "/").strip()).lstrip("/")


def story_path(state: RunState, path: str) -> tuple[Path, str]:
    root = state.project.root.resolve()
    target = (root / (path or "").strip()).resolve()
    try:
        rel = target.relative_to(root).as_posix()
    except ValueError:
        raise PermissionError(f"path {path!r} is outside the story folder") from None
    return target, rel


def write_allowed(rel: str, allowed: Iterable[str]) -> bool:
    path = PurePosixPath(rel)
    return any(
        rel == entry or ("*" in entry and len(PurePosixPath(entry).parts) == len(path.parts) and path.match(entry))
        for entry in allowed
    )


def write_story_file(state: RunState, path: str, content: str) -> str:
    target, rel = story_path(state, path)
    if not write_allowed(rel, state.allowed_writes):
        allowed = ", ".join(sorted(state.allowed_writes)) or "nothing"
        raise PermissionError(f"role {state.role} may only write {allowed} in this run; refused {rel}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    if rel not in state.written:
        state.written.append(rel)
    return f"wrote {rel} ({len(content)} chars)"


def read_story_file(state: RunState, path: str, offset: int = 0, limit: int = 0) -> str:
    target, rel = story_path(state, path)
    if not target.is_file():
        raise FileNotFoundError(f"no file {rel} in the story folder")
    text = target.read_text(encoding="utf-8", errors="replace")
    start = max(0, offset)
    return text[start : start + limit] if limit > 0 else text[start:]


@register_tool("read_file")
def _read_file(state: RunState) -> BaseTool:
    def read_file(path: str, offset: int = 0, limit: int = 0) -> str:
        return read_story_file(state, path, offset, limit)

    return make_tool("read_file", "Read a UTF-8 file inside the story folder. Path is relative to the story folder; offset/limit are characters, limit 0 reads to the end.", read_file)


@register_tool("write_file")
def _write_file(state: RunState) -> BaseTool:
    def write_file(path: str, content: str) -> str:
        return write_story_file(state, path, content)

    return make_tool("write_file", "Create or overwrite a UTF-8 file inside the story folder. Only the files named in your write scope are allowed.", write_file)


def edit_story_file(state: RunState, path: str, old_text: str, new_text: str) -> str:
    target, rel = story_path(state, path)
    if not write_allowed(rel, state.allowed_writes):
        allowed = ", ".join(sorted(state.allowed_writes)) or "nothing"
        raise PermissionError(f"role {state.role} may only write {allowed} in this run; refused {rel}")
    if not target.is_file():
        raise FileNotFoundError(f"no file {rel} in the story folder")
    if not old_text:
        raise ValueError("old_text is empty")
    if old_text == new_text:
        raise ValueError("old_text and new_text are the same")
    text = target.read_text(encoding="utf-8")
    found = text.count(old_text)
    if found == 0:
        raise ValueError(f"old_text not found in {rel}")
    if found > 1:
        raise ValueError(f"old_text found {found} times in {rel}; include more surrounding text")
    updated = text.replace(old_text, new_text, 1)
    target.write_text(updated, encoding="utf-8")
    if rel not in state.written:
        state.written.append(rel)
    return f"edited {rel} ({len(text)} -> {len(updated)} chars)"


@register_tool("edit_file")
def _edit_file(state: RunState) -> BaseTool:
    def edit_file(path: str, old_text: str, new_text: str) -> str:
        return edit_story_file(state, path, old_text, new_text)

    return make_tool(
        "edit_file",
        "Replace one exact span in a story file. old_text must match the file once, including whitespace. Prefer this over write_file when changing part of an existing file.",
        edit_file,
    )


@register_tool("ask_user")
def _ask_user(state: RunState) -> BaseTool | None:
    if state.ask_user is None:
        return None
    ask = state.ask_user

    def ask_user(question: str) -> str:
        return ask(question).strip() or "(no answer)"

    return make_tool("ask_user", "Ask the human reader one short question and wait for the answer.", ask_user)


@register_tool("sequentialthinking")
def _sequentialthinking(state: RunState) -> BaseTool:
    return make_tool("sequentialthinking", THINKING_DESCRIPTION, state.thinking.process, ThoughtInput)


@register_tool("list_skills")
def _list_skills(state: RunState) -> BaseTool:
    def list_skills() -> str:
        return "\n".join(f"{s.name}\t{s.description}" for s in state.skills.list()) or "(no skills available)"

    return make_tool("list_skills", "List the skills you may load, with one-line descriptions.", list_skills)


@register_tool("load_skill")
def _load_skill(state: RunState) -> BaseTool:
    def load_skill(name: str, ref: str = "") -> str:
        return state.skills.load(name, ref=ref)

    return make_tool("load_skill", "Load the full instructions of one skill by name. Pass ref to read one of the skill's listed references.", load_skill)


def _snapshot(state: RunState, rel: str) -> None:
    if rel in state.baselines:
        return
    target = state.project.root / rel
    state.baselines[rel] = target.read_text(encoding="utf-8") if target.is_file() else ""


@register_tool("check_diff")
def _check_diff(state: RunState) -> BaseTool:
    def check_diff(path: str = "") -> str:
        paths = [normalize_rel(path)] if path else list(state.written)
        if not paths:
            return "(no edits in this run)"
        chunks = []
        for rel in paths:
            _snapshot(state, rel)
            target = state.project.root / rel
            now = target.read_text(encoding="utf-8") if target.is_file() else ""
            diff = difflib.unified_diff(
                state.baselines[rel].splitlines(),
                now.splitlines(),
                fromfile=f"a/{rel}",
                tofile=f"b/{rel}",
                lineterm="",
            )
            chunks.append("\n".join(diff) or f"{rel}: unchanged")
            chunks.append(f"{rel}: {word_count(now)} words")
        return "\n\n".join(chunks)

    return make_tool("check_diff", "Show the diff of this run's edits. Pass a path, or omit it to see every file written in this run.", check_diff)


@register_tool("plan_board")
def _plan_board(state: RunState) -> BaseTool:
    board = PlanBoard(state.project.plan_json)

    def plan_board(
        action: Literal["view", "add", "update"] = "view",
        id: str = "",
        title: str = "",
        status: Literal["pending", "in_progress", "done", "blocked"] | None = None,
    ) -> str:
        if action == "add":
            board.add(title, id)
        elif action == "update":
            board.update(id, status=status, title=title or None)
        return board.view()

    return make_tool("plan_board", "Shared story plan board. action=view lists items; add needs title; update needs id plus status and/or title. Returns the board.", plan_board)


@register_tool("todo")
def _todo(state: RunState) -> BaseTool:
    board = _plan_board(state)
    return make_tool("todo", board.description, board.func)


@register_tool("recall")
def _recall(state: RunState) -> BaseTool:
    def recall(handle: str, offset: int = 0, limit: int = 4_000) -> str:
        return state.folds.recall(handle, offset, limit)

    return make_tool("recall", "Read a slice of a folded long output by its handle.", recall)
