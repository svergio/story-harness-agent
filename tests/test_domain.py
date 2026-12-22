import pytest

from story_harness.domain import ReviewVerdict, Stage, StoryProject, Verdict

PLAN_PASS = ReviewVerdict(Stage.PLAN, Verdict.PASS)
PLAN_FAIL = ReviewVerdict(Stage.PLAN, Verdict.FAIL, reasons=("hole in act 2",))
DRAFT_PASS = ReviewVerdict(Stage.DRAFT, Verdict.PASS)


def test_cannot_write_until_plan_passes(tmp_path):
    project = StoryProject.under(tmp_path, "fox")
    assert not project.can_write()
    assert not project.with_verdict(PLAN_FAIL).can_write()
    assert project.with_verdict(PLAN_PASS).can_write()


def test_draft_verdict_requires_passed_plan(tmp_path):
    project = StoryProject.under(tmp_path, "fox")
    with pytest.raises(ValueError):
        project.with_verdict(DRAFT_PASS)
    with pytest.raises(ValueError):
        StoryProject.under(tmp_path, "fox", plan_verdict=DRAFT_PASS)


def test_new_plan_verdict_clears_draft_verdict(tmp_path):
    project = StoryProject.under(tmp_path, "fox").with_verdict(PLAN_PASS).with_verdict(DRAFT_PASS)
    assert project.with_verdict(PLAN_PASS).draft_verdict is None


def test_illustrate_needs_visual_lock_and_passed_draft(tmp_path):
    project = StoryProject.under(tmp_path, "fox").with_verdict(PLAN_PASS).with_verdict(DRAFT_PASS)
    assert not project.can_illustrate()
    project.visual_lock.parent.mkdir(parents=True)
    project.visual_lock.write_text("fox: red coat", encoding="utf-8")
    assert project.can_illustrate()


def test_slug_is_validated(tmp_path):
    with pytest.raises(ValueError):
        StoryProject.under(tmp_path, "../escape")
