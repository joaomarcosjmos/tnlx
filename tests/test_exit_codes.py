"""Parametric matrix that pins the exit-code contract (Tier 1 — T1.9).

Each command exposes a stable set of exit codes so LLM consumers can branch
without parsing stderr text.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from tnlx import cli, state

REPO_ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = None  # Set by the isolated test profile.


def _ns(**kwargs):
    return argparse.Namespace(**kwargs)


# (description, fn, args_dict, monkeypatches, expected_exit)
EXIT_MATRIX = [
    (
        "up missing target",
        cli.cmd_up,
        dict(json_output=True, target="DEV/nonexistent"),
        {"list_running_tunnels": lambda: []},
        cli.EXIT_NOT_FOUND,
    ),
    (
        "up invalid target",
        cli.cmd_up,
        dict(json_output=True, target=""),
        {"list_running_tunnels": lambda: []},
        cli.EXIT_CONFIG,
    ),
    (
        "down missing target",
        cli.cmd_down,
        dict(json_output=True, target="DEV/nonexistent"),
        {"list_running_tunnels": lambda: []},
        cli.EXIT_NOT_FOUND,
    ),
    (
        "down invalid target",
        cli.cmd_down,
        dict(json_output=True, target=""),
        {"list_running_tunnels": lambda: []},
        cli.EXIT_CONFIG,
    ),
    (
        "which port not mapped",
        cli.cmd_which,
        dict(json_output=True, port=63999),
        {"list_running_tunnels": lambda: []},
        cli.EXIT_NOT_FOUND,
    ),
    (
        "check missing target",
        cli.cmd_check,
        dict(json_output=True, target="DEV/nonexistent"),
        {"list_running_tunnels": lambda: []},
        cli.EXIT_NOT_FOUND,
    ),
    (
        "check invalid target",
        cli.cmd_check,
        dict(json_output=True, target=""),
        {"list_running_tunnels": lambda: []},
        cli.EXIT_CONFIG,
    ),
]


@pytest.mark.parametrize(
    "desc,fn,args,patches,expected_exit",
    EXIT_MATRIX,
    ids=[m[0] for m in EXIT_MATRIX],
)
def test_exit_code(desc, fn, args, patches, expected_exit, monkeypatch, capsys):
    for name, value in patches.items():
        monkeypatch.setattr(state, name, value)
    with pytest.raises(SystemExit) as exc:
        fn(_ns(file=str(CSV_PATH), **args))
    assert exc.value.code == expected_exit, (
        f"{desc}: expected exit {expected_exit}, got {exc.value.code}"
    )
    # Stdout must still be machine-readable on error (JSON mode).
    out = capsys.readouterr().out
    if out.strip():
        json.loads(out)
