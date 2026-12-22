from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, model_validator

ModelRole = Literal["decision", "tools", "vision", "image", "decisions"]

ENV_MODEL_OVERRIDES: dict[str, str] = {
    "LOCAL_DECISION_MODEL": "decision",
    "LOCAL_TOOLS_MODEL": "tools",
    "LOCAL_DECISION_UNCENSORED_MODEL": "decision_uncensored",
    "LOCAL_TOOLS_UNCENSORED_MODEL": "tools_uncensored",
    "LOCAL_VLM_MODEL": "vision",
    "DECISIONS_MODEL": "decisions",
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EmbeddingsConfig(_Strict):
    backend: Literal["st", "remote", "none"] = "st"
    model: str = ""


class ModelsConfig(_Strict):
    decision: str
    tools: str
    vision: str
    image: str | None = None
    decisions: str | None = None
    decision_uncensored: str | None = None
    tools_uncensored: str | None = None
    embeddings: EmbeddingsConfig


class AvailableModels(_Strict):
    chat: list[str] = Field(default_factory=list)
    image: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)


class RoleConfig(_Strict):
    tools: list[str] = Field(default_factory=list)
    max_steps: int = Field(gt=0)
    max_tokens: int = Field(gt=0)
    timeout_sec: int = Field(gt=0)
    skills: list[str] = Field(default_factory=list)
    preload: list[str] = Field(default_factory=list)
    model_role: ModelRole
    model: str | None = None

    @model_validator(mode="after")
    def _preload_within_skills(self) -> RoleConfig:
        outside = sorted(set(self.preload) - set(self.skills))
        if outside:
            raise ValueError(f"preload skills not in the role allowlist: {outside}")
        return self


class PipelineConfig(_Strict):
    plan_rounds: int = Field(default=2, gt=0)
    draft_rounds: int = Field(default=2, gt=0)
    images: bool = False
    image_size: str = "1024x1024"
    vision_check: bool = True


class ExportConfig(_Strict):
    font: Path | None = None


class RuntimeConfig(_Strict):
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    story_rag_db: Path
    agent_sessions_db: Path
    stories_dir: Path


class StoryConfig(_Strict):
    models: ModelsConfig
    available: AvailableModels = Field(default_factory=AvailableModels)
    roles: dict[str, RoleConfig]
    pipeline: PipelineConfig = Field(default_factory=PipelineConfig)
    export: ExportConfig = Field(default_factory=ExportConfig)
    runtime: RuntimeConfig
    source: Path

    def model_for(self, role: str, brief: Any = None, *, uncensored: bool = False) -> str | None:
        spec = self.roles[role]
        if spec.model:
            return spec.model
        slot = spec.model_role
        if not uncensored and brief is not None:
            from story_harness.domain import needs_uncensored as _needs_uncensored

            uncensored = _needs_uncensored(brief=brief)
        if uncensored and slot == "decision" and self.models.decision_uncensored:
            return self.models.decision_uncensored
        if uncensored and slot == "tools" and self.models.tools_uncensored:
            return self.models.tools_uncensored
        return getattr(self.models, slot)

    @property
    def images_enabled(self) -> bool:
        return self.pipeline.images and bool(self.models.image)


def project_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "config").is_dir():
        return cwd
    return Path(__file__).resolve().parents[2]


def resolve_config_path(path: Path | None = None, root: Path | None = None) -> Path:
    if path is not None:
        return path
    config_dir = (root or project_root()) / "config"
    local = config_dir / "story.yaml"
    return local if local.is_file() else config_dir / "story.example.yaml"


def _env_value(env: Mapping[str, str], key: str) -> str | None:
    value = env.get(key, "").strip()
    return value or None


def load_config(
    path: Path | None = None,
    env: Mapping[str, str] | None = None,
    root: Path | None = None,
) -> StoryConfig:
    root = root or project_root()
    if env is None:
        load_dotenv(root / ".env", override=False)
        env = os.environ
    source = resolve_config_path(path, root)
    raw = yaml.safe_load(source.read_text(encoding="utf-8")) or {}

    models = dict(raw.get("models") or {})
    for key, slot in ENV_MODEL_OVERRIDES.items():
        override = _env_value(env, key)
        if override:
            models[slot] = override

    runtime = RuntimeConfig(
        llm_base_url=_env_value(env, "LLM_BASE_URL"),
        llm_api_key=_env_value(env, "LLM_API_KEY"),
        story_rag_db=root / (_env_value(env, "STORY_RAG_DB") or "data/story-rag.db"),
        agent_sessions_db=root / (_env_value(env, "AGENT_SESSIONS_DB") or "data/agent-sessions.db"),
        stories_dir=root / (_env_value(env, "STORIES_DIR") or "stories"),
    )
    return StoryConfig(
        models=models,
        available=raw.get("available") or {},
        roles=raw.get("roles") or {},
        pipeline=raw.get("pipeline") or {},
        export=raw.get("export") or {},
        runtime=runtime,
        source=source,
    )
