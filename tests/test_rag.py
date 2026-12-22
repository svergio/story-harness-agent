from __future__ import annotations

import zlib

from conftest import ScriptedChat, tool_call
from langchain_core.messages import AIMessage

from story_harness.archive import SessionArchive
from story_harness.domain import StoryProject
from story_harness.loop import run_agent_loop
from story_harness.rag import StoryRag, chunk_text, grep_story
from story_harness.skills import SkillLibrary
from story_harness.textutil import WORD
from story_harness.tools import RunState, build_tools

CHAPTER_1 = "# Глава 1\n\nЛиса Алиса спрятала золотой ключ под старым дубом у реки."
CHAPTER_2 = "# Глава 2\n\nЁж Петя пёк пироги и пел песни на опушке."


def fake_embed(texts: list[str]) -> list[list[float]]:
    vectors = []
    for text in texts:
        vec = [0.0] * 32
        for token in WORD.findall(text.lower()):
            vec[zlib.crc32(token[:4].encode()) % 32] += 1.0
        vectors.append(vec)
    return vectors


def write(project: StoryProject, rel: str, text: str) -> None:
    path = project.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_story_rag_finds_chapter_fact(config, project, tmp_path):
    write(project, "chapters/01.md", CHAPTER_1)
    write(project, "chapters/02.md", CHAPTER_2)
    write(project, "critic/draft.md", "Ключ не упомянут.")
    rag = StoryRag(tmp_path / "rag.db", fake_embed)
    assert rag.reindex_story(project) == 2

    hits = rag.search("Где лиса спрятала ключ?", project.slug)
    assert hits[0]["path"] == "chapters/01.md"
    assert "под старым дубом" in hits[0]["text"]

    state = RunState(role="writer", config=config, project=project, skills=SkillLibrary(tmp_path), services={"rag": rag})
    tools, skipped = build_tools(["story_rag", "story_grep", "story_get"], state)
    assert skipped == []
    by_name = {t.name: t for t in tools}
    out = by_name["story_rag"].invoke({"query": "золотой ключ", "k": 1})
    assert out.startswith("[chapters/01.md#0]") and "дубом" in out
    assert "chapters/02.md:3:" in by_name["story_grep"].invoke({"pattern": "пироги"})
    assert "critic/draft.md:1:" in by_name["story_grep"].invoke({"pattern": "ключ"})
    assert by_name["story_get"].invoke({"path": "chapters/02.md"}) == CHAPTER_2
    assert "TOOL_ERROR" in by_name["story_get"].invoke({"path": "../escape.md"})
    assert "TOOL_ERROR" in by_name["story_grep"].invoke({"pattern": "("})


def test_vector_ranking_without_lexical_overlap(project, tmp_path):
    write(project, "chapters/01.md", CHAPTER_1)
    write(project, "chapters/02.md", CHAPTER_2)
    rag = StoryRag(tmp_path / "rag.db", fake_embed)
    rag.reindex_story(project)
    assert StoryRag(tmp_path / "rag.db").search("пирожки", project.slug) == []
    assert rag.search("пирожки", project.slug)[0]["path"] == "chapters/02.md"


def test_reindex_is_idempotent_and_scoped(project, tmp_path):
    write(project, "chapters/01.md", CHAPTER_1)
    write(project, "plot.md", "# План\n\nКлюч, дуб, река.")
    rag = StoryRag(tmp_path / "rag.db")
    assert rag.reindex_story(project) == 2
    assert rag.reindex_story(project) == 0
    write(project, "plot.md", "# План\n\nКлюч, дуб, мельница.")
    assert rag.reindex_story(project) == 1
    (project.root / "chapters" / "01.md").unlink()
    assert rag.reindex_story(project) == 1
    assert {h["path"] for h in rag.search("ключ", project.slug)} == {"plot.md"}

    other = StoryProject.under(project.root.parent, "bear-tale")
    write(other, "story.md", "Медведь хранил ключ в берлоге.")
    rag.reindex_story(other)
    assert {h["story_id"] for h in rag.search("ключ", project.slug)} == {project.slug}
    assert {h["story_id"] for h in rag.search("ключ")} == {project.slug, "bear-tale"}


def test_chunk_text_splits_on_paragraphs():
    chunks = chunk_text("a" * 50 + "\n\n" + "b" * 50 + "\n\n" + "c" * 250, size=120)
    assert chunks == ["a" * 50 + "\n\n" + "b" * 50, "c" * 120, "c" * 120, "c" * 10]


def test_loop_reindexes_and_archives_after_write(make_ctx, project, tmp_path):
    rag = StoryRag(tmp_path / "rag.db", fake_embed)
    archive = SessionArchive(tmp_path / "sessions.db")
    chat = ScriptedChat([tool_call("write_file", path="chapters/01.md", content=CHAPTER_1), AIMessage(content="Глава готова.")])
    ctx = make_ctx(chat, deliverable="chapters/01.md", run_id="run-7", services={"rag": rag, "archive": archive, "mcp_tools": ()})
    result = run_agent_loop("writer", "Напиши первую главу про золотой ключ.", ctx)

    assert result.delivered
    assert rag.search("ключ", project.slug)[0]["path"] == "chapters/01.md"
    hits = archive.search("золотой ключ", story_id=project.slug)
    assert {h["run_id"] for h in hits} == {"run-7"}
    assert {h["role"] for h in hits} == {"writer"}
    assert grep_story(project, "дубом") == ["chapters/01.md:3: Лиса Алиса спрятала золотой ключ под старым дубом у реки."]
