import sys

import pytest

from openhouse import cli


def test_cli_help_is_non_interactive(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["openhouse-bot", "--help"])

    with pytest.raises(SystemExit) as exit_info:
        cli.main()

    assert exit_info.value.code == 0
    assert "property-listing workflow" in capsys.readouterr().out
