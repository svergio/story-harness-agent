import gc
from unittest.mock import patch

from qwen_skazki.infrastructure import release_memory


def test_release_memory_runs_without_error():
    release_memory()


def test_release_memory_calls_gc_collect():
    with patch.object(gc, "collect", wraps=gc.collect) as mock_collect:
        release_memory()
        assert mock_collect.call_count >= 1
        mock_collect.assert_any_call(generation=0)
