"""Unit tests for the live check's reading of a report's reason back from its marker.

From kernel contract 2.3.0 (painted-porch/marcus#1109) ``report_task_progress``
takes ``why``, stored as the ``why`` of the report's marker. The live check
gives the probe's first report a reason and reads it back from the
``position.start`` marker (marcus-toolkit#17).

From contract 2.4.0 (painted-porch/marcus#1111) ``log_decision`` takes ``why``
too. The probe logs a decision whose what holds the word "because" and reads
the what and the why back whole.
"""

from typing import Any

import pytest

from marcus_toolkit import livecheck

pytestmark = pytest.mark.unit


class _Client:
    """A client whose ``call_tool`` returns one prepared reply and keeps the call."""

    def __init__(self, reply: Any) -> None:
        self.reply = reply
        self.calls: list[tuple[str, Any]] = []

    def call_tool(self, name: str, arguments: Any = None) -> Any:
        self.calls.append((name, arguments))
        return self.reply


def _opinions(*rows: dict[str, Any]) -> dict[str, Any]:
    return {
        "success": True,
        "data": [{"subject": "position.start", "opinions": list(rows)}],
    }


def test_the_agents_reason_is_read_back_from_its_marker():
    """The probe's own marker on the subject carries the reason."""
    client = _Client(
        _opinions(
            {"agent_id": "other", "why": "x"},
            {"agent_id": "probe-1", "why": "the reason"},
        )
    )
    assert (
        livecheck._marker_why(client, "p1", "position.start", "probe-1") == "the reason"
    )
    assert client.calls[0][1] == {
        "project_id": "p1",
        "query_type": "opinions",
        "subject": "position.start",
    }


@pytest.mark.parametrize(
    "reply",
    [
        _opinions({"agent_id": "other", "why": "x"}),
        {"success": True, "data": []},
        None,
        {"success": False},
    ],
)
def test_no_marker_from_the_agent_reads_as_none(reply):
    """No marker from the agent, an empty board, or no reply: no reason."""
    assert (
        livecheck._marker_why(_Client(reply), "p1", "position.start", "probe-1") is None
    )


def test_a_reason_that_is_not_text_reads_as_none():
    """Only text counts as a reason."""
    client = _Client(_opinions({"agent_id": "probe-1", "why": 7}))
    assert livecheck._marker_why(client, "p1", "position.start", "probe-1") is None


class _Lister:
    """A client whose ``tool_arguments`` returns one prepared answer and keeps the tool asked about."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.asked: list[str] = []

    def tool_arguments(self, name: str) -> Any:
        self.asked.append(name)
        return self.answer


@pytest.mark.parametrize(
    "answer, expected",
    [
        ({"agent_id", "status", "why"}, "takes"),
        ({"agent_id", "status"}, "not_taken"),
        (None, "unknown"),
    ],
)
def test_the_kernels_support_for_why_has_three_answers(answer, expected):
    """A schema with why, a schema without it, or no schema at all (Codex P2 on #18): not one but three."""
    assert livecheck._why_support(_Lister(answer), "report_task_progress") == expected


def test_support_for_why_is_asked_of_the_named_tool():
    """The decision step asks about log_decision, not report_task_progress."""
    lister = _Lister({"why"})
    livecheck._why_support(lister, "log_decision")
    assert lister.asked == ["log_decision"]


def _decisions(*rows: dict[str, Any]) -> dict[str, Any]:
    return {"success": True, "data": list(rows)}


def test_the_agents_decision_is_read_back_with_its_what_and_why():
    """The probe's own latest decision row gives what and why, asked by agent and kind."""
    client = _Client(
        _decisions(
            {"agent_id": "probe-1", "what": "old", "why": "x"},
            {"agent_id": "other", "what": "theirs", "why": "y"},
            {"agent_id": "probe-1", "what": "DECISION: stayed.", "why": "the reason"},
        )
    )
    read = livecheck._decision_read_back(client, "p1", "probe-1")
    assert (read, client.calls[0][1]) == (
        {"what": "DECISION: stayed.", "why": "the reason"},
        {
            "project_id": "p1",
            "query_type": "decisions",
            "agent_id": "probe-1",
            "kind": "decision",
        },
    )


@pytest.mark.parametrize(
    "reply",
    [
        _decisions({"agent_id": "other", "what": "w", "why": "y"}),
        {"success": True, "data": []},
        None,
        {"success": False},
    ],
)
def test_no_decision_from_the_agent_reads_as_none(reply):
    """No decision from the agent, an empty board, or no reply: nothing read back."""
    assert livecheck._decision_read_back(_Client(reply), "p1", "probe-1") is None


def test_the_probes_decision_holds_because_in_its_what():
    """The step proves the what stays whole, so the what must hold the word the old split cut at."""
    assert " because " in livecheck.DECISION_WHAT
