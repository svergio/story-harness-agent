import sys
from pathlib import Path

import pytest

_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_root / "src"))
sys.path.insert(0, str(_root))


@pytest.fixture
def mock_review_json():
    def _make(score=8, pass_ok=True, reasons="ok", feedback="ok"):
        import json
        return json.dumps({"score": score, "pass": pass_ok, "reasons": reasons, "feedback": feedback})
    return _make
