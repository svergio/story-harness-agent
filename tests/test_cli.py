import pytest

from story_harness.cli import main


def test_help_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    assert "--plan" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [[], ["--plan", "лиса"], ["--run", "fox"], ["--auto", "лиса"], ["--print", "лиса"]])
def test_modes_are_placeholders(argv, capsys):
    assert main(argv) == 0
    assert "not implemented yet" in capsys.readouterr().out
