from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from conftest import ScriptedChat, tool_call
from langchain_core.messages import AIMessage, ToolMessage

from story_harness.bible import read_meta
from story_harness.domain import Gender
from story_harness.loop import run_agent_loop
from story_harness.names import character_names, ensure_seed, place_names

SCRIPT = (
    "import json, sys\n"
    "from story_harness.names import character_names, place_names\n"
    "seed = int(sys.argv[1])\n"
    "chars = [[n.name, n.gender.value, n.full_name] for n in character_names(seed, 8, adult=True)]\n"
    "places = [p.name for p in place_names(seed, 6)]\n"
    "print(json.dumps([chars, places], ensure_ascii=False))\n"
)


def names_in_subprocess(seed: int) -> list:
    env = {**os.environ, "PYTHONHASHSEED": str(seed + 1)}
    out = subprocess.run([sys.executable, "-c", SCRIPT, str(seed)], capture_output=True, text=True, check=True, env=env)
    return json.loads(out.stdout)


def test_seeded_names_are_stable_across_processes():
    first, second = names_in_subprocess(1234), names_in_subprocess(1234)
    assert first == second
    assert len(first[0]) == 8 and len(first[1]) == 6
    assert names_in_subprocess(99) != first


def test_names_are_gender_aware_and_unique():
    female = character_names(5, 10, Gender.FEMALE)
    assert {n.gender for n in female} == {Gender.FEMALE}
    assert len({n.name for n in female}) == 10
    adults = character_names(5, 3, Gender.MALE, adult=True)
    assert all(n.full_name.startswith(n.name + " ") and n.full_name.endswith("ич") for n in adults)
    assert character_names(5, 4, Gender.FEMALE, start=6) == female[6:10]
    with pytest.raises(ValueError):
        character_names(5, 1, Gender.NEUTER)
    first = character_names(11, 20, Gender.FEMALE)
    second = character_names(11, 15, Gender.FEMALE, start=20)
    assert len({n.name for n in first + second}) == 35


def test_place_names_follow_kind():
    villages = place_names(3, 4, "village")
    assert all(p.name.startswith("деревня ") and p.name.endswith("ка") for p in villages)
    rivers = place_names(3, 3, "river")
    assert all(p.name.endswith(" река") and p.id.endswith("-reka") for p in rivers)


def test_seed_is_persisted_on_the_project(project):
    seeded = ensure_seed(project)
    assert isinstance(seeded.faker_seed, int)
    assert read_meta(project)["faker_seed"] == seeded.faker_seed
    assert ensure_seed(project).faker_seed == seeded.faker_seed
    assert ensure_seed(project.__class__.under(project.root.parent, project.slug, faker_seed=11)).faker_seed == 11
    assert read_meta(project)["faker_seed"] == 11


def test_suggest_names_tool_runs_through_the_loop(make_ctx, project):
    ensure_seed(project.__class__.under(project.root.parent, project.slug, faker_seed=2024))
    chat = ScriptedChat(
        [
            tool_call("suggest_names", count=3, gender="female"),
            tool_call("suggest_names", count=2, gender="female"),
            tool_call("suggest_names", count=1, gender="male", adult=True),
            AIMessage(content="Беру первое имя."),
        ]
    )
    result = run_agent_loop("cast", "Подбери имена.", make_ctx(chat))

    outputs = [m.content for m in result.messages if isinstance(m, ToolMessage)]
    assert all(c.ok for c in result.tool_calls)
    expected = character_names(2024, 5, Gender.FEMALE)
    first_rows = outputs[0].splitlines()
    assert first_rows[0] == "name | gender | id | full name"
    assert first_rows[1:] == [f"{n.name} | female | {n.id} | {n.name}" for n in expected[:3]]
    assert [row.split(" | ")[0] for row in outputs[1].splitlines()[1:]] == [n.name for n in expected[3:]]
    male = character_names(2024, 1, Gender.MALE, adult=True)[0]
    assert outputs[2].splitlines()[1] == f"{male.name} | male | {male.id} | {male.full_name}"
    assert "suggest_names" in chat.calls[0]["tools"]
