"""Tests for the `ocv ui` CLI registration and argument parsing."""
import argparse

import pytest

from opencourtvision.cli.ocv import COMMANDS
from opencourtvision.cli.ui import add_arguments, main


def test_ui_registered():
    assert COMMANDS["ui"] == "ui"


def test_help_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    assert "ocv ui" in capsys.readouterr().out


def test_bad_host_refused():
    with pytest.raises(SystemExit) as exc:
        main(["--host", "0.0.0.0"])
    assert exc.value.code == 2


def test_arguments_parsed():
    ap = argparse.ArgumentParser()
    add_arguments(ap)
    a = ap.parse_args(["--port", "0", "--engine", "stub", "--data", "/tmp/x",
                       "--allow-root", "/tmp/y", "--no-open"])
    assert a.port == 0
    assert a.engine == "stub"
    assert a.data == "/tmp/x"
    assert a.allow_root == ["/tmp/y"]
    assert a.no_open is True
    with pytest.raises(SystemExit):
        ap.parse_args(["--engine", "bogus"])
