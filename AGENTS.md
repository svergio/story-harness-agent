# AGENTS.md

Guide for contributors and coding agents working on story-harness-agent.

## Layout

- `src/story_harness/`: the package.
  - `loop.py` agent loop (tool budget, doom-loop nudge, deliverable landing, continuation)
  - `tools.py` core tools and the write-scope guard; other modules register tools with `register_tool`
  - `pipeline.py` stage table, gates and the two phases
  - `bible.py`, `domain.py` story file contract and types
  - `rag.py`, `memory.py`, `archive.py`, `session.py` story RAG, memory notes, session archive and log
  - `decisions.py`, `mcp_client.py`, `thinking.py`, `skills.py`, `names.py`
  - `images.py`, `export.py` optional images and PDF
  - `ui.py`, `chat.py`, `cli.py` terminal UI, chat and entry point
  - `prompts/<role>.md` role prompts
- `skills/<name>/SKILL.md`: in-repo skills.
- `config/story.example.yaml`: models, roles and pipeline settings.
- `tests/`: pytest with a fake LLM (`tests/story_fake.py`, `tests/conftest.py`).

## Test

```bash
.venv/bin/pytest -q
```

Tests must not use the network. Inject `chat_factory`, `services["image_client"]` and `DecisionsClient(None)` instead.

## Invariants

- No outside skills: the skills loader reads only `skills/` in this repo, never `~/.agents/skills` or parent folders.
- No hardcoded hosts: endpoints come from `LLM_BASE_URL` and `mcp.json`. Never import or reference paths of sibling projects.
- Critic, fixer and reviewer stay separate: the critic reports and never rewrites, the fixer edits only the files the critic named and never invents plot, the reviewer gives a verdict and never edits.
- The writer starts only after a passed plan verdict; `story.md` is written only after a passed draft verdict.
- One writer run writes only its scoped files; the write guard refuses the rest.
- Image prompts copy `bible/visual-lock.md` tokens verbatim.
- A new role is a YAML block, a prompt file and a skill folder; the loop code stays the same.
- UI code maps events to handlers through a table, not an if-chain.

## Style

No emojis anywhere. No docstrings; comments only for constraints the code cannot show. Commits list human authors only, with no `Co-authored-by` trailers.
