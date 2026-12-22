from pathlib import Path

from story_harness.config import load_config
from story_harness.domain import StoryBrief

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "config" / "story.example.yaml"
ROLES = {"interviewer", "cast", "locator", "planner", "critic", "fixer", "reviewer", "writer", "illustrator"}


def test_example_config_lists_swap_roster():
    config = load_config(EXAMPLE, env={}, root=ROOT)
    assert config.models.decision == "qwen4-35b-iq2"
    assert config.models.tools == "inkling-2-mini"
    assert config.models.decision_uncensored == "qwen4-35b-uncensored"
    assert config.models.tools_uncensored == "inkling-2-mini-uncensored"
    assert config.models.vision == "qwen25-vl-7b"
    assert config.models.image == "qwen-image-turbo"
    assert config.models.decisions == "nemotron-decision"
    assert config.models.embeddings.backend == "st"
    assert set(config.available.chat) == {
        "inkling-2-mini",
        "inkling-2-mini-uncensored",
        "qwen4-35b-iq2",
        "qwen4-35b-uncensored",
        "qwen4-coder",
        "qwen25-vl-7b",
    }
    assert set(config.available.image) == {"comfy-qwen-image", "comfy-sdxl-anime", "qwen-image-turbo", "sdxl-anime"}
    assert set(config.roles) == ROLES
    assert config.model_for("writer") == "qwen4-35b-iq2"
    assert config.model_for("cast") == "qwen4-35b-iq2"
    assert config.model_for("planner") == "inkling-2-mini"
    assert config.model_for("fixer") == "inkling-2-mini"
    assert config.model_for("illustrator") == "inkling-2-mini"
    adult = StoryBrief(prompt="x", rating="18+", content="эротика")
    kids = StoryBrief(prompt="x", rating="6+", content="без эротики")
    assert config.model_for("writer", adult) == "qwen4-35b-uncensored"
    assert config.model_for("planner", adult) == "inkling-2-mini-uncensored"
    assert config.model_for("writer", kids) == "qwen4-35b-iq2"
    assert config.model_for("planner", kids) == "inkling-2-mini"
    assert (config.pipeline.plan_rounds, config.pipeline.draft_rounds) == (2, 4)
    assert not config.images_enabled
    assert config.runtime.stories_dir == ROOT / "stories"


def test_env_override_wins_over_yaml():
    env = {"LOCAL_DECISION_MODEL": "qwen4-35b-uncensored", "DECISIONS_MODEL": "other-gate", "LOCAL_TOOLS_MODEL": ""}
    config = load_config(EXAMPLE, env=env, root=ROOT)
    assert config.models.decision == "qwen4-35b-uncensored"
    assert config.models.decisions == "other-gate"
    assert config.models.tools == "inkling-2-mini"
    assert config.model_for("writer") == "qwen4-35b-uncensored"
    assert config.model_for("planner") == "inkling-2-mini"


def test_uncensored_env_override_wins_over_yaml():
    env = {"LOCAL_DECISION_UNCENSORED_MODEL": "qwen4-coder", "LOCAL_TOOLS_UNCENSORED_MODEL": "qwen4-coder"}
    config = load_config(EXAMPLE, env=env, root=ROOT)
    assert config.models.decision_uncensored == "qwen4-coder"
    assert config.models.tools_uncensored == "qwen4-coder"


def test_runtime_paths_default_and_override(tmp_path):
    default = load_config(EXAMPLE, env={}, root=tmp_path)
    assert default.runtime.story_rag_db == tmp_path / "data" / "story-rag.db"
    assert default.runtime.llm_base_url is None
    custom = load_config(EXAMPLE, env={"AGENT_SESSIONS_DB": "/var/x.db"}, root=tmp_path)
    assert custom.runtime.agent_sessions_db == Path("/var/x.db")


def test_local_story_yaml_preferred(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "story.example.yaml").write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    local = EXAMPLE.read_text(encoding="utf-8").replace("decision: qwen4-35b-iq2", "decision: qwen4-coder")
    (tmp_path / "config" / "story.yaml").write_text(local, encoding="utf-8")
    config = load_config(env={}, root=tmp_path)
    assert config.source.name == "story.yaml"
    assert config.models.decision == "qwen4-coder"
