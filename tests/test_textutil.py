from story_harness.textutil import extract_json, reading_time_minutes, strip_think, word_count


def test_strip_think_closed_and_unclosed():
    text, blocks = strip_think("<think>plan it</think>Жила-была лиса.<THINK>cut off")
    assert text == "Жила-была лиса."
    assert len(blocks) == 2


def test_extract_json_from_fence_after_think():
    raw = '<think>{"draft": 1}</think>Here:\n```json\n{"verdict": "pass", "score": 8}\n```'
    assert extract_json(raw) == {"verdict": "pass", "score": 8}


def test_extract_json_bare_object_and_garbage():
    assert extract_json('ok {"a": [1, 2]} done') == {"a": [1, 2]}
    assert extract_json("no json here") is None
    assert extract_json("{broken") is None
    doubled = '{"verdict": "fail", "score": 7.5},\n{"verdict": "fail", "score": 7.5}'
    assert extract_json(doubled) == {"verdict": "fail", "score": 7.5}


def test_word_count_and_reading_time():
    text = "Лиса — хитрая! Ёжик, да."
    assert word_count(text) == 4
    assert reading_time_minutes("слово " * 300) == 2.0
    assert reading_time_minutes("слово " * 160, age=6) == 2.0
