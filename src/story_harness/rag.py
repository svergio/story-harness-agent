from __future__ import annotations

import functools
import hashlib
import importlib.util
import logging
import math
import re
import sqlite3
from array import array
from collections.abc import Callable, Mapping
from contextlib import closing
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool

from story_harness.config import StoryConfig
from story_harness.domain import StoryProject
from story_harness.textutil import fts_query
from story_harness.tools import RunState, make_tool, read_story_file, register_tool

log = logging.getLogger(__name__)

EmbedFn = Callable[[list[str]], list[list[float]]]

INDEX_GLOBS = (
    "brief.md",
    "plot.md",
    "locations.md",
    "bible/**/*.md",
    "draft.md",
    "chapter*.md",
    "chapters/**/*.md",
    "story.md",
    "memory/*.md",
)
CHUNK_CHARS = 1200
RRF_K = 60
GREP_MAX_HITS = 50
SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(
    story_id TEXT NOT NULL,
    path TEXT NOT NULL,
    hash TEXT NOT NULL,
    PRIMARY KEY(story_id, path)
);
CREATE TABLE IF NOT EXISTS chunks(
    id INTEGER PRIMARY KEY,
    story_id TEXT NOT NULL,
    path TEXT NOT NULL,
    chunk_idx INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding BLOB
);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(story_id, path);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    text, content='chunks', content_rowid='id', tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
    INSERT INTO chunks_fts(rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
"""


def chunk_text(text: str, size: int = CHUNK_CHARS) -> list[str]:
    chunks: list[str] = []
    current = ""
    for para in (p.strip() for p in re.split(r"\n\s*\n", text)):
        if not para:
            continue
        if current and len(current) + len(para) + 2 > size:
            chunks.append(current)
            current = ""
        while len(para) > size:
            chunks.append(para[:size])
            para = para[size:]
        current = f"{current}\n\n{para}" if current else para
    if current:
        chunks.append(current)
    return chunks


def story_files(project: StoryProject, patterns: tuple[str, ...] = INDEX_GLOBS) -> dict[str, Path]:
    root = project.root.resolve()
    if not root.is_dir():
        return {}
    found: dict[str, Path] = {}
    for pattern in patterns:
        for path in sorted(root.glob(pattern)):
            real = path.resolve()
            if real.is_file() and real.is_relative_to(root):
                found.setdefault(path.relative_to(root).as_posix(), real)
    return found


def _pack(vector: list[float]) -> bytes:
    return array("f", vector).tobytes()


def _unpack(blob: bytes) -> array:
    vector = array("f")
    vector.frombytes(blob)
    return vector


def _cosine(a: list[float] | array, b: list[float] | array) -> float:
    if len(a) != len(b):
        return -1.0
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def _rrf(rank_lists: list[list[int]], k: int = RRF_K) -> dict[int, float]:
    scores: dict[int, float] = {}
    for ranks in rank_lists:
        for i, chunk_id in enumerate(ranks):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + i + 1)
    return scores


@functools.cache
def st_embedder(model: str) -> EmbedFn | None:
    if importlib.util.find_spec("sentence_transformers") is None:
        log.warning("sentence-transformers is not installed (pip install 'story-harness-agent[rag]'); story RAG is lexical-only")
        return None

    @functools.cache
    def encoder() -> Any:
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(model)

    def embed(texts: list[str]) -> list[list[float]]:
        return [list(map(float, v)) for v in encoder().encode(texts, normalize_embeddings=True)]

    return embed


@functools.cache
def remote_embedder(model: str, base_url: str | None, api_key: str | None) -> EmbedFn | None:
    if not base_url:
        log.warning("embeddings backend is remote but LLM_BASE_URL is not set; story RAG is lexical-only")
        return None
    from openai import OpenAI

    client = OpenAI(base_url=base_url, api_key=api_key or "not-set")

    def embed(texts: list[str]) -> list[list[float]]:
        return [item.embedding for item in client.embeddings.create(model=model, input=texts).data]

    return embed


def make_embedder(config: StoryConfig) -> EmbedFn | None:
    emb = config.models.embeddings
    if emb.backend == "st" and emb.model:
        return st_embedder(emb.model)
    if emb.backend == "remote" and emb.model:
        return remote_embedder(emb.model, config.runtime.llm_base_url, config.runtime.llm_api_key)
    return None


class StoryRag:
    def __init__(self, path: Path, embed_fn: EmbedFn | None = None) -> None:
        self.path = Path(path)
        self.embed_fn = embed_fn
        self._ready = False

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=30)
        conn.row_factory = sqlite3.Row
        if not self._ready:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            self._ready = True
        return conn

    def _embed(self, texts: list[str]) -> list[list[float]] | None:
        if not self.embed_fn or not texts:
            return None
        try:
            return self.embed_fn(texts)
        except Exception as exc:  # noqa: BLE001
            log.warning("embedding failed, using lexical search only: %s", exc)
            return None

    def reindex_story(self, project: StoryProject) -> int:
        story_id = project.slug
        files = story_files(project)
        changed = 0
        with closing(self.connect()) as conn, conn:
            known = dict(conn.execute("SELECT path, hash FROM docs WHERE story_id = ?", (story_id,)).fetchall())
            for rel in known.keys() - files.keys():
                conn.execute("DELETE FROM chunks WHERE story_id = ? AND path = ?", (story_id, rel))
                conn.execute("DELETE FROM docs WHERE story_id = ? AND path = ?", (story_id, rel))
                changed += 1
            for rel, path in files.items():
                text = path.read_text(encoding="utf-8", errors="replace")
                digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
                if known.get(rel) == digest:
                    continue
                chunks = chunk_text(text)
                vectors = self._embed(chunks)
                if not vectors or len(vectors) != len(chunks):
                    vectors = [None] * len(chunks)
                conn.execute("DELETE FROM chunks WHERE story_id = ? AND path = ?", (story_id, rel))
                conn.executemany(
                    "INSERT INTO chunks(story_id, path, chunk_idx, text, embedding) VALUES (?, ?, ?, ?, ?)",
                    [(story_id, rel, i, chunk, _pack(vec) if vec else None) for i, (chunk, vec) in enumerate(zip(chunks, vectors))],
                )
                conn.execute("INSERT OR REPLACE INTO docs(story_id, path, hash) VALUES (?, ?, ?)", (story_id, rel, digest))
                changed += 1
        return changed

    def search(self, query: str, story_id: str | None = None, k: int = 5) -> list[dict[str, Any]]:
        q = (query or "").strip()
        k = max(1, min(int(k or 5), 20))
        if not q:
            return []
        fetch = k * 4
        scope, params = ("AND c.story_id = ?", [story_id]) if story_id else ("", [])
        rank_lists: list[list[int]] = []
        with closing(self.connect()) as conn:
            if words := fts_query(q):
                rank_lists.append([
                    row["id"]
                    for row in conn.execute(
                        f"SELECT c.id FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid "
                        f"WHERE chunks_fts MATCH ? {scope} ORDER BY bm25(chunks_fts) LIMIT ?",
                        [words, *params, fetch],
                    )
                ])
            query_vec = self._embed([q])
            if query_vec:
                rows = conn.execute(f"SELECT c.id, c.embedding FROM chunks c WHERE c.embedding IS NOT NULL {scope}", params)
                scored = sorted(((_cosine(query_vec[0], _unpack(row["embedding"])), row["id"]) for row in rows), reverse=True)
                rank_lists.append([chunk_id for score, chunk_id in scored[:fetch] if score > 0])
            scores = _rrf(rank_lists)
            top = sorted(scores, key=scores.get, reverse=True)[:k]
            if not top:
                return []
            marks = ",".join("?" * len(top))
            rows = {row["id"]: dict(row) for row in conn.execute(f"SELECT id, story_id, path, chunk_idx, text FROM chunks WHERE id IN ({marks})", top)}
        return [{**rows[chunk_id], "score": round(scores[chunk_id], 5)} for chunk_id in top]


def rag_for(config: StoryConfig, services: Mapping[str, Any]) -> StoryRag:
    return services.get("rag") or StoryRag(config.runtime.story_rag_db, make_embedder(config))


def reindex_after_write(config: StoryConfig, services: Mapping[str, Any], project: StoryProject) -> int:
    try:
        return rag_for(config, services).reindex_story(project)
    except Exception as exc:  # noqa: BLE001
        log.warning("story RAG reindex skipped: %s", exc)
        return 0


def grep_story(project: StoryProject, pattern: str, ignore_case: bool = True, max_hits: int = GREP_MAX_HITS) -> list[str]:
    regex = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
    hits: list[str] = []
    for rel, path in story_files(project, ("**/*.md",)).items():
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if regex.search(line):
                hits.append(f"{rel}:{number}: {line.strip()[:300]}")
                if len(hits) >= max_hits:
                    return hits
    return hits


@register_tool("story_rag")
def _story_rag(state: RunState) -> BaseTool:
    rag = rag_for(state.config, state.services)

    def story_rag(query: str, k: int = 5) -> str:
        rag.reindex_story(state.project)
        hits = rag.search(query, state.project.slug, k)
        return "\n\n".join(f"[{h['path']}#{h['chunk_idx']}]\n{h['text']}" for h in hits) or "(no matches)"

    return make_tool(
        "story_rag",
        "Search the current story (brief, plot, locations, bible cards, chapters, draft, memory notes) by meaning and words. Returns the best passages with their file paths.",
        story_rag,
    )


@register_tool("story_grep")
def _story_grep(state: RunState) -> BaseTool:
    def story_grep(pattern: str, ignore_case: bool = True) -> str:
        hits = grep_story(state.project, pattern, ignore_case)
        return "\n".join(hits) or "(no matches)"

    return make_tool("story_grep", f"Regex search over the story markdown files. Returns path:line: text, at most {GREP_MAX_HITS} lines.", story_grep)


@register_tool("story_get")
def _story_get(state: RunState) -> BaseTool:
    def story_get(path: str) -> str:
        return read_story_file(state, path)

    return make_tool("story_get", "Read one story file by its path relative to the story folder, for example plot.md or bible/characters/fox.md.", story_get)
