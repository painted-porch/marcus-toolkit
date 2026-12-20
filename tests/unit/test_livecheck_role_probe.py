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


class _Seeded:
    project_id = "castes"


def _role_step_with(monkeypatch, tmp_path, minor_second):
    """Run the role step with scripted pulls; the minor's second pull is given."""
    pulls = {
        "minor": [
            {"status": "assigned", "task": {"id": "caste-open"}},
            minor_second,
        ],
        "major": [
            {"status": "assigned", "task": {"id": "caste-heavy"}},
            {"status": "drained"},
        ],
    }

    class _Agent:
        def __init__(self, client, agent_id, project_id, *, role, **kwargs):
            self.queue = list(pulls[role])

        def pull(self):
            return self.queue.pop(0)

        def report(self, *args, **kwargs):
            return {"success": True}

    monkeypatch.setattr(livecheck.seed, "seed_project", lambda *a, **k: _Seeded())
    monkeypatch.setattr(livecheck, "BoardAgent", _Agent)
    return livecheck._role_step(object(), tmp_path, tmp_path / "state", {})


def test_the_minor_refused_the_last_card_passes(monkeypatch, tmp_path):
    """The kernel's no-task answer is a retry."""
    checks = _role_step_with(monkeypatch, tmp_path, {"status": "retry"})

    assert all(checks.values())


def test_a_failed_second_pull_is_not_taken_for_a_refusal(monkeypatch, tmp_path):
    """Codex P2 on #16: an error proves nothing about the role rule."""
    checks = _role_step_with(monkeypatch, tmp_path, {"status": "error", "reply": None})

    assert not all(checks.values())


def test_the_probe_sends_an_absolute_project_root(tmp_path, monkeypatch):
    """CI passes a relative ``--out``; the kernel refuses a relative project root."""
    sent = {}

    class _Recording:
        def call_tool(self, name, arguments=None):
            sent.update(arguments or {})
            return {"success": True}

    monkeypatch.chdir(tmp_path)
    livecheck._kernel_enforces_roles(_Recording(), livecheck.Path("runs/stamp"))

    assert livecheck.Path(sent["options"]["project_root"]).is_absolute()
