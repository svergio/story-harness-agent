from __future__ import annotations

import re
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from rich.console import Console
from rich.markdown import Markdown
from rich.table import Table
from rich.text import Text

from story_harness import bible
from story_harness.config import StoryConfig, project_root
from story_harness.domain import StoryProject
from story_harness.export import FORMATS, export_story
from story_harness.llm import make_chat
from story_harness.mcp_client import cached_mcp_tools, read_servers
from story_harness.pipeline import PipelineState, Runtime, create_project, current_state, open_project, run_all, run_plan
from story_harness.skills import SkillLibrary
from story_harness.ui import Renderer, banner, plain_mode, role_style, show_state, status_text

Read = Callable[[str], str]
Action = Callable[..., PipelineState]
SLOTS = ("decision", "tools", "decision_uncensored", "tools_uncensored", "vision", "image", "decisions")
COMMAND = re.compile(r"^/(\S+)\s*(.*)$", re.DOTALL)
HISTORY_FILE = "story-history"


@dataclass(frozen=True)
class Command:
    name: str
    rest: str = ""

    @property
    def args(self) -> list[str]:
        return self.rest.split()


@dataclass(frozen=True)
class CommandSpec:
    method: str
    usage: str
    help: str


COMMANDS: dict[str, CommandSpec] = {
    "new": CommandSpec("cmd_new", "/new <idea>", "interview, plan and write a new tale (plain text does the same)"),
    "plan": CommandSpec("cmd_plan", "/plan <idea>", "interview plus plot and location plan, then stop"),
    "run": CommandSpec("cmd_run", "/run [slug]", "continue a saved story into writing"),
    "status": CommandSpec("cmd_status", "/status [slug]", "where a story stands"),
    "stories": CommandSpec("cmd_stories", "/stories", "list stories on disk"),
    "skill": CommandSpec("cmd_skill", "/skill [name]", "list skills or show one"),
    "model": CommandSpec("cmd_model", "/model [role|slot] [id]", "show models or override one for this session"),
    "mcp": CommandSpec("cmd_mcp", "/mcp", "list MCP tools from mcp.json"),
    "export": CommandSpec("cmd_export", "/export [slug] [pdf|md]", "export a finished story"),
    "help": CommandSpec("cmd_help", "/help", "this list"),
    "quit": CommandSpec("cmd_quit", "/quit", "leave"),
}
ALIASES = {"exit": "quit", "q": "quit", "h": "help", "?": "help"}


def parse_command(line: str) -> Command | None:
    line = line.strip()
    if not line:
        return None
    match = COMMAND.match(line)
    if not match:
        return Command("new", line)
    name = match.group(1).lower()
    return Command(ALIASES.get(name, name), match.group(2).strip())


def set_model(config: StoryConfig, name: str, model_id: str) -> StoryConfig:
    if name in config.roles:
        allowed = config.available.chat
        roles = {**config.roles, name: config.roles[name].model_copy(update={"model": model_id})}
        updated = config.model_copy(update={"roles": roles})
    elif name in SLOTS:
        allowed = {"image": config.available.image, "decisions": config.available.decisions}.get(name, config.available.chat)
        updated = config.model_copy(update={"models": config.models.model_copy(update={name: model_id})})
    else:
        raise ValueError(f"unknown role or slot {name!r}; roles: {', '.join(config.roles)}; slots: {', '.join(SLOTS)}")
    if allowed and model_id not in allowed:
        raise ValueError(f"{model_id!r} is not listed under available: {', '.join(allowed)}")
    return updated


def story_slugs(config: StoryConfig) -> list[str]:
    root = config.runtime.stories_dir
    return sorted(p.name for p in root.iterdir() if (p / "project.json").is_file()) if root.is_dir() else []


def _split_export_args(args: list[str]) -> tuple[str | None, str]:
    fmt = next((a for a in args if a in FORMATS), "pdf")
    slug = next((a for a in args if a not in FORMATS), None)
    return slug, fmt


def export_report(console: Console, project: StoryProject, config: StoryConfig, fmt: str) -> bool:
    try:
        result = export_story(project, config, fmt)
    except (OSError, RuntimeError, ValueError) as exc:
        console.print(Text(f"export failed: {exc}", style="bold red"), soft_wrap=True)
        return False
    console.print(Text.assemble(("exported: ", "green"), str(result.path)), soft_wrap=True)
    if fmt == "pdf":
        font = str(result.font) if result.font else "none found; Cyrillic may render as boxes, set export.font in the YAML"
        console.print(Text(f"font: {font}", style="dim" if result.font else "yellow"), soft_wrap=True)
    return True


def terminal_reader(history: bool = True, completer: Any = None) -> Read:
    if not sys.stdin.isatty():
        return input
    from prompt_toolkit import PromptSession
    from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
    from prompt_toolkit.history import FileHistory, InMemoryHistory

    path = project_root() / "data" / HISTORY_FILE
    if history:
        path.parent.mkdir(parents=True, exist_ok=True)
    session: PromptSession = PromptSession(
        history=FileHistory(str(path)) if history else InMemoryHistory(),
        completer=completer,
        auto_suggest=AutoSuggestFromHistory(),
        complete_while_typing=True,
    )
    return lambda prompt: session.prompt([("ansicyan bold", prompt)])


def _completer(app: ChatApp) -> Any:
    from prompt_toolkit.completion import Completer, Completion

    class SlashCompleter(Completer):
        def get_completions(self, document: Any, complete_event: Any) -> Iterator[Completion]:
            text = document.text_before_cursor
            if not text.startswith("/"):
                return
            words = text.split()
            if len(words) == 1 and not text.endswith(" "):
                for name, spec in COMMANDS.items():
                    if f"/{name}".startswith(text):
                        yield Completion(f"/{name}", start_position=-len(text), display_meta=spec.help)
                return
            current = "" if text.endswith(" ") else words[-1]
            position = len(words) if text.endswith(" ") else len(words) - 1
            for option in app.options(words[0][1:], position):
                if option.startswith(current):
                    yield Completion(option, start_position=-len(current))

    return SlashCompleter()


class ChatApp:
    def __init__(self, config: StoryConfig, console: Console, chat_factory: Callable[..., Any] | None = None, read: Read | None = None) -> None:
        self.config = config
        self.console = console
        self.chat_factory = chat_factory
        self.read = read or terminal_reader(completer=_completer(self))
        self.slug: str | None = None
        self.running = True

    def loop(self) -> int:
        self.console.print(banner(self.config, plain=plain_mode(self.console)))
        self.console.print(Text("Type an idea to start a story, or /help.", style="dim"))
        while self.running:
            try:
                line = self.read("story> ")
            except KeyboardInterrupt:
                continue
            except EOFError:
                break
            command = parse_command(line)
            if command:
                self.dispatch(command)
        return 0

    def dispatch(self, command: Command) -> None:
        spec = COMMANDS.get(command.name)
        if spec is None:
            self.console.print(Text(f"unknown command /{command.name}; try /help", style="yellow"))
            return
        try:
            getattr(self, spec.method)(command)
        except KeyboardInterrupt:
            self.console.print(Text("interrupted", style="yellow"))
        except Exception as exc:  # noqa: BLE001
            self.console.print(Text(f"{type(exc).__name__}: {exc}", style="bold red"), soft_wrap=True)

    def options(self, name: str, position: int) -> Iterable[str]:
        if name == "skill" and position == 1:
            return [skill.name for skill in self.skills().list()]
        if name == "model":
            return [*self.config.roles, *SLOTS] if position == 1 else self.config.available.chat + self.config.available.image
        if name in ("run", "status") and position == 1:
            return story_slugs(self.config)
        if name == "export":
            return [*story_slugs(self.config), *FORMATS] if position == 1 else list(FORMATS)
        return []

    def skills(self) -> SkillLibrary:
        return SkillLibrary(project_root() / "skills")

    def endpoint_ok(self) -> bool:
        if self.chat_factory is not None or self.config.runtime.llm_base_url:
            return True
        self.console.print(Text("LLM_BASE_URL is not set; point it at an OpenAI-compatible chat endpoint in .env", style="bold red"))
        return False

    def project(self, slug: str | None) -> StoryProject | None:
        slug = slug or self.slug
        if not slug:
            self.console.print(Text("no story yet; give a slug or start one with /new", style="yellow"))
            return None
        project = open_project(self.config, slug)
        if not project.meta.is_file():
            self.console.print(Text(f"no story {slug!r}; see /stories", style="yellow"))
            return None
        self.slug = slug
        return project

    def drive(self, project: StoryProject, action: Action) -> PipelineState:
        renderer = Renderer(self.console)
        runtime = Runtime(
            config=self.config,
            ask_user=lambda question: renderer.ask(question, lambda: self.read("answer> ")),
            on_event=renderer,
            chat_factory=self.chat_factory or make_chat,
        )
        try:
            state = action(project, runtime)
        finally:
            renderer.close()
        show_state(self.console, state)
        return state

    def start(self, idea: str, action: Action) -> None:
        if not idea:
            self.console.print(Text("give the tale idea after the command", style="yellow"))
            return
        if self.endpoint_ok():
            project = create_project(self.config, idea)
            self.slug = project.slug
            self.drive(project, action)

    def cmd_new(self, command: Command) -> None:
        self.start(command.rest, run_all)

    def cmd_plan(self, command: Command) -> None:
        self.start(command.rest, run_plan)

    def cmd_run(self, command: Command) -> None:
        project = self.project(command.args[0] if command.args else None)
        if project and self.endpoint_ok():
            self.drive(project, run_all)

    def cmd_status(self, command: Command) -> None:
        project = self.project(command.args[0] if command.args else None)
        if project is None:
            return
        state = current_state(project, self.config)
        table = Table.grid(padding=(0, 2))
        table.add_column(style="dim")
        table.add_column()
        table.add_row("story", Text(project.slug, style="bold"))
        table.add_row("prompt", str(bible.read_meta(project).get("prompt") or ""))
        table.add_row("status", status_text(state.status.value if state.status else None))
        table.add_row("next stage", state.stage.value if state.stage else "-")
        for name, verdict, rounds in (("plan", project.plan_verdict, state.plan_reviews), ("draft", project.draft_verdict, state.draft_reviews)):
            shown = f"{verdict.verdict.value} score {verdict.score}" if verdict else "-"
            table.add_row(f"{name} review", f"{shown} ({rounds} round(s))")
        files = [p.name for p in (project.story, project.pdf, project.plot, project.draft) if p.is_file()]
        table.add_row("files", ", ".join(files) or "-")
        self.console.print(table)

    def cmd_stories(self, command: Command) -> None:
        slugs = story_slugs(self.config)
        if not slugs:
            self.console.print(Text("no stories yet", style="dim"))
            return
        table = Table("slug", "status", "next", "prompt", box=None, header_style="bold")
        for slug in slugs:
            project = open_project(self.config, slug)
            state = current_state(project, self.config)
            prompt = str(bible.read_meta(project).get("prompt") or "")
            table.add_row(slug, status_text(state.status.value if state.status else None), state.stage.value if state.stage else "-", prompt[:60])
        self.console.print(table)

    def cmd_skill(self, command: Command) -> None:
        library = self.skills()
        if command.args:
            self.console.print(Markdown(library.load(command.args[0])))
            return
        table = Table("skill", "description", box=None, header_style="bold")
        for skill in library.list():
            table.add_row(Text(skill.name, style="bold"), skill.description)
        self.console.print(table)

    def cmd_model(self, command: Command) -> None:
        args = command.args
        if len(args) >= 2:
            self.config = set_model(self.config, args[0], args[1])
            self.console.print(Text.assemble(("model ", "dim"), (args[0], "bold"), " -> ", (args[1], "bold green"), ("  (this session)", "dim")))
            return
        table = Table("role", "slot", "model", box=None, header_style="bold")
        for role, spec in self.config.roles.items():
            if not args or args[0] in (role, spec.model_role):
                table.add_row(Text(role, style=role_style(role)), spec.model_role, self.config.model_for(role) or "-")
        for slot in ("decision_uncensored", "tools_uncensored", "vision", "image", "decisions"):
            if not args or args[0] == slot:
                table.add_row("-", slot, getattr(self.config.models, slot) or "-")
        self.console.print(table)
        available = self.config.available
        self.console.print(Text(f"available chat: {', '.join(available.chat) or '-'}; image: {', '.join(available.image) or '-'}", style="dim"), soft_wrap=True)

    def cmd_mcp(self, command: Command) -> None:
        path = project_root() / "mcp.json"
        if not path.is_file():
            self.console.print(Text("no MCP servers: copy mcp.example.json to mcp.json to add a search server", style="dim"))
            return
        servers = read_servers(path)
        tools = cached_mcp_tools(path) if servers else ()
        if not tools:
            self.console.print(Text(f"no MCP tools loaded (servers in mcp.json: {', '.join(servers) or 'none'})", style="dim"))
            return
        table = Table("tool", "description", box=None, header_style="bold")
        for tool in tools:
            table.add_row(Text(tool.name, style="bold"), (tool.description or "")[:80])
        self.console.print(table)

    def cmd_export(self, command: Command) -> None:
        slug, fmt = _split_export_args(command.args)
        project = self.project(slug)
        if project:
            export_report(self.console, project, self.config, fmt)

    def cmd_help(self, command: Command) -> None:
        table = Table("command", "what it does", box=None, header_style="bold")
        for spec in COMMANDS.values():
            table.add_row(Text(spec.usage, style="bold cyan"), spec.help)
        self.console.print(table)

    def cmd_quit(self, command: Command) -> None:
        self.running = False
