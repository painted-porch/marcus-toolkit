"""Unit tests for the live check's question to the kernel about declared roles.

The live check asks the kernel whether it enforces ``offered_to_roles``
(painted-porch/marcus#1115, kernel contract 2.7.0) by sending a declaration
only such a kernel refuses. Codex P2 on marcus-toolkit#16: a probe that got
no reply, or failed for another reason, must not be read as "an older
kernel", or the role step is skipped and the run still passes.
"""

from typing import Any

import pytest

from marcus_toolkit import livecheck

pytestmark = pytest.mark.unit


class _Client:
    """A client whose ``call_tool`` returns one prepared reply."""

    def __init__(self, reply: Any) -> None:
        self.reply = reply

    def call_tool(self, name: str, arguments: Any = None) -> Any:
        return self.reply


@pytest.mark.parametrize(
    "reply, expected",
    [
        (
            {
                "success": False,
                "error": "task_type_registrations.probe.offered_to_roles must be a"
                " non-empty list of non-empty strings",
            },
            "enforced",
        ),
        ({"success": True, "project_id": "p1"}, "not_enforced"),
        (None, "unknown"),
        ({"success": False, "error": "the board is unavailable"}, "unknown"),
        ("not a reply", "unknown"),
    ],
)
def test_the_probe_tells_three_answers_apart(tmp_path, reply, expected):
    """A refusal naming the key, a created project, or anything else."""
    assert livecheck._kernel_enforces_roles(_Client(reply), tmp_path) == expected
