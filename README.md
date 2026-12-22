# story-harness-agent

A self-contained command-line harness where nine specialist agents write a story together. An interviewer fills an adaptive brief, then the team plans the plot and the places before a single line of prose exists. A critic attacks every plan and draft, a fixer patches exactly what the critic named, and a reviewer gates each phase against that brief. The story is written only after the draft passes.

Everything runs locally except the model calls: the agent loop, tools, skills, story RAG, memory, session archive and the `sequentialthinking` tool all live in this repo. Point it at any OpenAI-compatible chat endpoint and run `story`.

Version `0.1.0` is a pre-release. The example YAML lists one local model roster. Replace those ids with the ids your endpoint serves.

![story CLI demo: banner, live plan and draft checklist, role spinner, and the finished story](docs/assets/story-demo.gif)

## Install

Python 3.11 or newer.

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e '.[rag,pdf,mcp]'
```

Extras are optional:

| extra | adds |
| --- | --- |
| `rag` | `sentence-transformers` for local story RAG embeddings (without it RAG is lexical-only) |
| `pdf` | `xhtml2pdf` for `story.pdf` export |
| `mcp` | the MCP client, for tools listed in `mcp.json` |
| `dev` | `pytest`, `pypdf` |

## Configure

Copy `.env.example` to `.env` and set the endpoint:

```bash
LLM_BASE_URL=http://your-openai-compatible-host/v1
LLM_API_KEY=changeme
```

Any server that speaks the OpenAI chat completions API works: llama.cpp server, vLLM, Ollama's OpenAI endpoint, LM Studio, llama-swap, a hosted provider. Images, when enabled, use `/v1/images/generations` on the same base URL.

Copy `config/story.example.yaml` to `config/story.yaml` when you change models or roles. The CLI reads the example file when `config/story.yaml` is missing:

```bash
cp config/story.example.yaml config/story.yaml
```

Models come from that YAML:

```yaml
models:
  decision: qwen4-35b-iq2      # invent and judge: interview, cast, places, critic, review, prose
  tools: inkling-2-mini        # planner, fixer, illustrator
  decision_uncensored: qwen4-35b-uncensored
  tools_uncensored: inkling-2-mini-uncensored
  vision: qwen25-vl-7b         # optional illustration check
  image: qwen-image-turbo      # character sheets and scenes
  decisions: nemotron-decision # cheap gates: brief match, uncensored route, skip fixer, fail review
  embeddings:
    backend: st                # st | remote | none
    model: sentence-transformers/all-MiniLM-L6-v2
```

`available:` lists the model ids you can switch to from the chat with `/model`. Each role picks a slot with `model_role`, or pins its own id with `model:`. When the request or `brief.md` is `18+` or asks for erotica, decision roles use `decision_uncensored` and tools roles use `tools_uncensored`.

Environment overrides win over YAML:

| variable | overrides |
| --- | --- |
| `LOCAL_DECISION_MODEL` | `models.decision` |
| `LOCAL_TOOLS_MODEL` | `models.tools` |
| `LOCAL_DECISION_UNCENSORED_MODEL` | `models.decision_uncensored` |
| `LOCAL_TOOLS_UNCENSORED_MODEL` | `models.tools_uncensored` |
| `LOCAL_VLM_MODEL` | `models.vision` |
| `DECISIONS_MODEL` | `models.decisions` |
| `DECISIONS_ENABLED=0` | turns the decisions gates off |
| `STORIES_DIR`, `STORY_RAG_DB`, `AGENT_SESSIONS_DB` | storage paths |

Other YAML knobs: `pipeline.plan_rounds` and `pipeline.draft_rounds` (review retries), `pipeline.images`, `pipeline.image_size`, `pipeline.vision_check`, and `export.font` (a TTF used for PDF export).

## The nine roles and two phases

Phase 0 is the interview. Phase 1 plans plot and places with no prose. Phase 2 writes.

| role | writes | job |
| --- | --- | --- |
| interviewer | `brief.md` | extracts the request, asks only for missing brief fields; the only role that talks to a human |
| cast | `bible/characters/*.md`, `bible/visual-lock.md` | character cards with Faker `ru_RU` names and locked appearance tokens |
| locator | `bible/places/*.md` | place cards with mood and sensory details |
| planner | `plot.md`, `locations.md` | chapters and beats, each beat tied to a place |
| critic | `critic/plan.md`, `critic/draft.md` | attacks the plan or draft; never rewrites |
| fixer | the files the critic named | applies the critic list; never invents plot |
| reviewer | verdict JSON | passes or fails each phase; never edits |
| writer | `chapters/chapter-NN.md` | drafts chapters from the locked plan |
| illustrator | `illustrations/prompts.md` | image prompts that reuse the visual-lock tokens verbatim |

```mermaid
flowchart TB
  interview[Interviewer]
  cast[Cast]
  locator[Locator]
  planner[Planner]
  criticPlan[Critic]
  fixerPlan[Fixer]
  reviewPlan[Reviewer]
  writer[Writer]
  criticDraft[Critic]
  fixerDraft[Fixer]
  reviewDraft[Reviewer]
  illustrator[Illustrator]
  interview --> cast
  cast --> locator
  locator --> planner
  planner --> criticPlan
  criticPlan --> fixerPlan
  fixerPlan --> reviewPlan
  reviewPlan -->|"pass"| writer
  reviewPlan -->|"fail"| planner
  writer --> criticDraft
  criticDraft --> fixerDraft
  fixerDraft --> reviewDraft
  reviewDraft -->|"fail"| writer
  reviewDraft -->|"pass"| illustrator
```

The writer cannot start until the plan review passes. `story.md` is written only after the draft review passes. When images are on, an images step follows the illustrator.

## Story files

Every tale lives in `stories/<slug>/`:

```
brief.md
bible/characters/<id>.md
bible/places/<id>.md
bible/visual-lock.md
plot.md
locations.md
critic/plan.md, critic/draft.md     (older rounds kept as *.round-N.md)
chapters/chapter-NN.md
draft.md
story.md
story.pdf                           (after export)
character-sheets/<id>.png           (images on)
illustrations/prompts.md, NN.png    (images on)
memory/MEMORY.md, memory/USER.md
project.json, plan.json, session.jsonl
```

Shared databases live in `data/`: `story-rag.db` and `agent-sessions.db`.

## CLI

```bash
story                                  # interactive chat
story --plan "сказка про лису"         # interview, plot and places, then stop
story --run <slug>                     # continue a saved story into writing
story --auto "сказка про лису"         # full run, asks only for missing brief fields
story --print "сказка про лису"        # one-shot, no TUI; interviews when the request is incomplete
story --run <slug> --export pdf        # finish if needed, then export
```

Exit codes: 0 when the story (or plan) is done, 1 when a gate failed or the run was blocked, 2 when `LLM_BASE_URL` is not set.

In a terminal the run shows a live panel: a cyan banner, a progress bar, a spinner per active role, elapsed seconds, colored role names, a plan and draft checklist, and the last thinking and tool steps with timings. Piped, with `NO_COLOR`, or with `--print` it prints plain lines with no escape codes.

### Chat commands

Type a tale idea as plain text to start one, or use a slash command. Tab completes commands, skill names, roles, model ids and story slugs. History is kept in `data/story-history`.

| command | does |
| --- | --- |
| `/new <idea>` | interview, plan and write a new tale |
| `/plan <idea>` | interview plus plan, then stop |
| `/run [slug]` | continue a saved story |
| `/status [slug]` | where a story stands |
| `/stories` | list stories on disk |
| `/skill [name]` | list skills or show one |
| `/model [role or slot] [id]` | show models or override one for this session |
| `/mcp` | list MCP tools |
| `/export [slug] [pdf or md]` | export a finished story |
| `/help`, `/quit` | |

## PDF export

`story --run <slug> --export pdf` or `/export` renders `story.md` through python-markdown and xhtml2pdf, with illustrations placed after their chapter heading. The built-in PDF fonts have no Cyrillic, so the exporter embeds a TTF: `export.font` from the YAML if set, else the first of DejaVuSans in the usual Linux, macOS and Windows font folders, Liberation Serif, FreeSerif, Georgia, Times New Roman or Arial. If none is found the PDF is still written and Cyrillic shows as boxes; set `export.font` to any TTF with Cyrillic glyphs.

## Images

Off by default. Set `pipeline.images: true` and `models.image`. After the illustrator writes `illustrations/prompts.md`, the images step draws character sheets for every main, and for a secondary only if that id appears in a scene prompt, into `character-sheets/<id>.png`, then one picture per prompt into `illustrations/NN.png`. With `models.vision` set and `pipeline.vision_check: true`, a vision model is asked whether each picture shows the locked tokens; a mismatch regenerates the picture once. Existing pictures are kept, so a rerun only draws what is missing.

## MCP tools

Internet search is not built in. To give agents a search tool, copy `mcp.example.json` to `mcp.json` and add a server under `mcpServers` (stdio `command`/`args`/`env`, or a streamable HTTP `url`). Roles with `mcp` in their tool list see the server tools as `mcp__<server>__<tool>`. A missing file or a server that is down never stops a story.

## RAG and memory

- Story RAG (`story_rag`, `story_grep`, `story_get`) indexes the brief, bible, plan, chapters, story and memory notes into SQLite FTS5 plus embeddings, reindexed after every file a role writes.
- `memory` keeps continuity facts in `memory/MEMORY.md` and reader preferences in `memory/USER.md`; a snapshot is injected at the start of every run.
- `session_search` searches the SQLite archive of past agent turns (90-day retention).
- `sequentialthinking` is an in-process tool with the same schema as the MCP server of that name.

## Skills and adding a role

Skills are folders under `skills/` with a `SKILL.md`; the loader never reads outside this folder. Each role lists the skills it may load and the ones preloaded into its system prompt.

A new specialist is three pieces, no loop changes:

1. A YAML block under `roles.<name>` with its tools, skills, budgets and `model_role`.
2. A prompt at `src/story_harness/prompts/<name>.md`, starting with `You are the <name> agent`.
3. A skill folder `skills/<skill>/SKILL.md` with its rules.

Then add a stage for it in `src/story_harness/pipeline.py`.

## Development

```bash
pip install -e '.[dev,pdf]'
pytest -q
```

Tests run against a fake LLM and never touch the network.

## Credits

- [Faker](https://github.com/joke2k/faker) for seeded Russian names.
- [obsidian-skills](https://github.com/obsidianmd/obsidian-skills) (MIT): `skills/story-markdown` is adapted from its `obsidian-markdown` skill.
- [story-skills](https://github.com/danjdewhurst/story-skills) (MIT): ideas for the critic, fixer, writer and memory skills.
- `skills/story-craft`: scene craft and anti-slop rules, restated from public craft notes (see `skills/NOTICE.md`).
- [Pi](https://github.com/earendil-works/pi): inspiration for the terminal UX. Not a dependency.

See `skills/NOTICE.md` for details. Licensed under MIT, see `LICENSE`.
