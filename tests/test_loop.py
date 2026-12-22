from __future__ import annotations

import json
import re

from conftest import ScriptedChat, tool_call
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from story_harness.loop import BUDGET_MSG, StopReason, run_agent_loop
from story_harness.session import SessionLog


def think(n: int, more: bool) -> AIMessage:
    return tool_call("sequentialthinking", thought=f"шаг {n}", nextThoughtNeeded=more, thoughtNumber=n, totalThoughts=2)


def test_sequentialthinking_twice_then_answer(make_ctx, project):
    chat = ScriptedChat([think(1, True), think(2, False), AIMessage(content="<think>hidden</think>План держится.")])
    result = run_agent_loop("critic", "Проверь план.", make_ctx(chat))

    assert result.stop_reason is StopReason.DONE
    assert not result.landed
    assert result.text == "План держится."
    assert [t["thoughtNumber"] for t in result.thoughts] == [1, 2]
    assert [c.name for c in result.tool_calls] == ["sequentialthinking", "sequentialthinking"]
    last_tool = [m for m in result.messages if isinstance(m, ToolMessage)][-1]
    assert json.loads(last_tool.content)["thoughtHistoryLength"] == 2
    assert chat.factory_kwargs["model"] == "qwen4-35b-iq2"
    assert chat.factory_kwargs["max_tokens"] == 4096
    records = SessionLog(project.session_log).records()
    assert [r["role"] for r in records] == ["critic"]
    assert records[0]["meta"]["stop_reason"] == "done"


def test_writer_landing_asks_for_document(make_ctx, project):
    document = "# Лиса и звёзды\n\n## Глава 1\n\nЖила-была лиса Алиса."
    chat = ScriptedChat([think(1, False), AIMessage(content="План готов, начинаю писать."), AIMessage(content=f"```markdown\n{document}\n```")])
    result = run_agent_loop("writer", "Напиши черновик.", make_ctx(chat, deliverable="draft.md"))

    assert len(chat.calls) == 3
    landing = chat.calls[-1]
    assert landing["tool_choice"] == "none"
    assert "write_file" in landing["tools"]
    prompt = landing["messages"][-1]
    assert isinstance(prompt, HumanMessage)
    assert "complete document for draft.md" in prompt.content
    assert result.stop_reason is StopReason.NO_DELIVERABLE
    assert result.landed and result.delivered
    assert result.files_written == ["draft.md"]
    assert project.draft.read_text(encoding="utf-8") == document + "\n"
    assert not {"story_rag", "memory", "session_search"} & set(result.skipped_tools)
    assert "mcp" in result.skipped_tools


def test_document_in_final_reply_is_adopted_without_landing(make_ctx, project):
    document = "# Лиса и звёзды\n\n## Глава 1\n\nЖила-была лиса Алиса, и звёзды светили ей каждую ночь."
    chat = ScriptedChat([think(1, False), AIMessage(content=f"```markdown\n{document}\n```")])
    events = []
    result = run_agent_loop("writer", "Напиши черновик.", make_ctx(chat, deliverable="draft.md", on_event=events.append))

    assert len(chat.calls) == 2
    assert result.stop_reason is StopReason.DONE
    assert result.delivered and not result.landed
    assert project.draft.read_text(encoding="utf-8") == document + "\n"
    assert [e["path"] for e in events if e["event"] == "adopt"] == ["draft.md"]
    tool_event = next(e for e in events if e["event"] == "tool")
    assert tool_event["tool"] == "sequentialthinking" and "thought=шаг 1" in tool_event["args"]


def test_chat_construction_error_is_returned_not_raised(make_ctx):
    def broken(model, **kwargs):
        raise RuntimeError("LLM_BASE_URL is not set")

    ctx = make_ctx(ScriptedChat([]))
    ctx.chat_factory = broken
    result = run_agent_loop("writer", "Пиши.", ctx)

    assert result.stop_reason is StopReason.ERROR
    assert "LLM_BASE_URL is not set" in result.error
    assert not result.delivered and result.tool_calls == []


def test_budget_exhausted_lands_with_tools_disabled(make_ctx, config):
    roles = dict(config.roles)
    roles["writer"] = roles["writer"].model_copy(update={"max_steps": 2})
    small = config.model_copy(update={"roles": roles})
    burst = AIMessage(
        content="",
        tool_calls=[
            {"id": f"t{n}", "name": "sequentialthinking", "args": {"thought": f"t{n}", "nextThoughtNeeded": True, "thoughtNumber": n, "totalThoughts": 3}}
            for n in (1, 2, 3)
        ],
    )
    chat = ScriptedChat([burst, AIMessage(content="# Сказка\n\nТекст.")])
    result = run_agent_loop("writer", "Пиши.", make_ctx(chat, config=small, deliverable="draft.md"))

    assert result.stop_reason is StopReason.BUDGET
    assert len(result.thoughts) == 2
    tool_outputs = [m.content for m in result.messages if isinstance(m, ToolMessage)]
    assert tool_outputs[-1] == BUDGET_MSG
    assert chat.calls[-1]["tool_choice"] == "none"
    assert result.files_written == ["draft.md"]


def test_write_scope_guard_rejects_out_of_scope_paths(make_ctx, project):
    chat = ScriptedChat(
        [
            tool_call("write_file", path="plot.md", content="чужой файл"),
            tool_call("write_file", path="../escape.md", content="побег"),
            tool_call("write_file", path="critic/plan.md", content="# Замечания\n"),
            AIMessage(content="Отчёт записан."),
        ]
    )
    result = run_agent_loop("critic", "Раскритикуй план.", make_ctx(chat, deliverable="critic/plan.md"))

    outputs = [m.content for m in result.messages if isinstance(m, ToolMessage)]
    assert outputs[0].startswith("TOOL_ERROR: PermissionError") and "critic/plan.md" in outputs[0]
    assert outputs[1].startswith("TOOL_ERROR: PermissionError") and "outside the story folder" in outputs[1]
    assert [c.ok for c in result.tool_calls] == [False, False, True]
    assert not project.plot.exists()
    assert not (project.root.parent / "escape.md").exists()
    assert result.files_written == ["critic/plan.md"]
    assert result.stop_reason is StopReason.DONE and not result.landed


def test_doom_loop_nudges_then_stops(make_ctx):
    repeats = [tool_call("read_file", path="brief.md") for _ in range(6)]
    chat = ScriptedChat([*repeats, AIMessage(content="Итог: brief.md нет.")])
    result = run_agent_loop("critic", "Прочитай бриф.", make_ctx(chat))

    assert result.stop_reason is StopReason.DOOM_LOOP
    assert len(result.tool_calls) == 6
    nudges = [m for m in result.messages if isinstance(m, HumanMessage) and "same arguments" in m.content]
    assert len(nudges) == 1
    assert result.landed and result.text == "Итог: brief.md нет."
    assert chat.calls[-1]["tool_choice"] == "none"


def test_long_tool_output_is_folded_and_recalled(make_ctx, project):
    project.root.mkdir(parents=True)
    manuscript = "".join(f"[{i:05d}]" for i in range(2_000))
    (project.root / "draft.md").write_text(manuscript, encoding="utf-8")

    def recall_from_stub(messages):
        handle = re.search(r"\[folded #(\w+)", messages[-1].content).group(1)
        return tool_call("recall", handle=handle, offset=700, limit=70)

    chat = ScriptedChat([tool_call("read_file", path="draft.md"), recall_from_stub, AIMessage(content="ok")])
    result = run_agent_loop("critic", "Прочитай черновик.", make_ctx(chat, fold_chars=1_000))

    stub, recalled = [m.content for m in result.messages if isinstance(m, ToolMessage)]
    assert stub.startswith("[folded #") and len(stub) < 1_000
    assert recalled.startswith(manuscript[700:770])
    assert result.stop_reason is StopReason.DONE


def test_system_prompt_injects_memory_preload_and_scope(make_ctx, tmp_path):
    for name, body in (("story-markdown", "Use ATX headings."), ("fairy-tale-write", "Write warm prose."), ("unrelated", "Never shown.")):
        folder = tmp_path / "skills" / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {name} rules\n---\n{body}\n", encoding="utf-8")
    chat = ScriptedChat([tool_call("load_skill", name="unrelated"), AIMessage(content="готово"), AIMessage(content="# Сказка")])
    ctx = make_ctx(chat, deliverable="draft.md", memory_snapshot="# Persistent memory\nЛиса боится воды.", system_prompt="Ты пишешь сказку.")
    result = run_agent_loop("writer", "Пиши.", ctx)

    system = chat.calls[0]["messages"][0].content
    assert system.startswith("Ты пишешь сказку.")
    assert "Лиса боится воды." in system
    assert "Use ATX headings." in system
    assert "`fairy-tale-write`" in system and "unrelated" not in system
    assert "Write scope for this run: draft.md." in system
    assert result.tool_calls[0].ok is False


def cut(text: str) -> AIMessage:
    return AIMessage(content=text, response_metadata={"finish_reason": "length"})


def test_truncated_fixer_reply_resumes_with_tools(make_ctx, project):
    project.root.mkdir(parents=True)
    project.draft.write_text("Совe кивнула.\n", encoding="utf-8")
    chat = ScriptedChat(
        [
            cut("Сейчас перепишу весь черновик целиком и вставлю"),
            tool_call("edit_file", path="draft.md", old_text="Совe", new_text="Сове"),
            AIMessage(content="1 fixed"),
        ]
    )
    result = run_agent_loop("fixer", "Поправь имя.", make_ctx(chat, allowed_writes=("draft.md",)))

    assert result.stop_reason is StopReason.DONE
    assert not result.landed
    assert chat.calls[1]["tool_choice"] is None
    assert "Do not paste the file" in chat.calls[1]["messages"][-1].content
    assert project.draft.read_text(encoding="utf-8") == "Сове кивнула.\n"
    assert result.files_written == ["draft.md"]


def test_fixer_keeps_tools_after_repeated_length_cuts(make_ctx, project):
    project.root.mkdir(parents=True)
    project.draft.write_text("Совe кивнула.\n", encoding="utf-8")
    chat = ScriptedChat(
        [
            cut("черновик " * 40),
            cut("черновик " * 40),
            cut("черновик " * 40),
            tool_call("edit_file", path="draft.md", old_text="Совe", new_text="Сове"),
            AIMessage(content="1 fixed"),
        ]
    )
    result = run_agent_loop("fixer", "Сократи черновик.", make_ctx(chat, allowed_writes=("draft.md",)))

    assert result.stop_reason is StopReason.DONE
    assert not result.landed
    assert [call["tool_choice"] for call in chat.calls[1:4]] == [None, None, None]
    assert project.draft.read_text(encoding="utf-8") == "Сове кивнула.\n"


def test_length_cut_final_reply_is_continued_and_concatenated(make_ctx):
    chat = ScriptedChat([cut("Жила-была ли"), cut("са Алиса. "), AIMessage(content="Конец.", response_metadata={"finish_reason": "stop"})])
    result = run_agent_loop("critic", "Расскажи.", make_ctx(chat))

    assert result.text == "Жила-была лиса Алиса. Конец."
    assert result.stop_reason is StopReason.DONE
    assert len(chat.calls) == 3
    assert [c["tool_choice"] for c in chat.calls[1:]] == ["none", "none"]
    assert "cut off by the length limit" in chat.calls[1]["messages"][-1].content


def test_continuations_are_capped_at_two(make_ctx):
    chat = ScriptedChat([cut("a"), cut("b"), cut("c"), AIMessage(content="never asked")])
    result = run_agent_loop("critic", "Пиши.", make_ctx(chat))

    assert result.text == "abc"
    assert len(chat.replies) == 1


def test_length_cut_landing_document_is_continued_before_writing(make_ctx, project):
    chat = ScriptedChat([AIMessage(content="Сейчас напишу."), cut("# Сказка\n\n## Глава 1\n\nЛиса шла"), AIMessage(content=" домой.")])
    result = run_agent_loop("writer", "Пиши.", make_ctx(chat, deliverable="draft.md"))

    assert result.landed and result.delivered
    assert project.draft.read_text(encoding="utf-8") == "# Сказка\n\n## Глава 1\n\nЛиса шла домой.\n"


def test_truncated_tool_call_is_retried(make_ctx):
    def boom(_messages):
        raise RuntimeError("Failed to parse tool call arguments as JSON: unexpected end of input")

    chat = ScriptedChat([boom, AIMessage(content="План держится.")])
    result = run_agent_loop("critic", "Проверь план.", make_ctx(chat))

    assert result.stop_reason is StopReason.DONE
    assert result.text == "План держится."
    assert len(chat.calls) == 2


def test_other_model_errors_are_not_retried(make_ctx):
    def boom(_messages):
        raise RuntimeError("upstream command exited prematurely")

    chat = ScriptedChat([boom, AIMessage(content="не должно вызваться")])
    result = run_agent_loop("critic", "Проверь план.", make_ctx(chat))

    assert result.stop_reason is StopReason.ERROR
    assert len(chat.calls) == 1


def test_continue_session_replays_prior_run(make_ctx):
    first = ScriptedChat([AIMessage(content="первый ответ")])
    run_agent_loop("critic", "первая задача", make_ctx(first))
    second = ScriptedChat([AIMessage(content="второй ответ")])
    run_agent_loop("critic", "вторая задача", make_ctx(second, continue_session=True))

    contents = [m.content for m in second.calls[0]["messages"][1:]]
    assert contents == ["первая задача", "первый ответ", "вторая задача"]
