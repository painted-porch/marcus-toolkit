"""Unit tests for marcus_toolkit.agent."""

import json
from pathlib import Path

import pytest

from marcus_toolkit import agent

pytestmark = pytest.mark.unit

ASSIGNED = {
    "success": True,
    "task": {"id": "t1", "name": "Hold the north ford"},
    "lease_epoch": 7,
}
RETRY = {"success": False, "retry_after_seconds": 1, "drain": {"tasks_claimable": 0}}
DRAINED = {"success": False, "status": "BOARD_DRAINED", "reason": "complete"}


class FakeClient:
    """Answers from a script and records every call."""

    def __init__(self, script):
        self.script = script
        self.calls = []

    def call_tool(self, name, arguments=None):
        self.calls.append((name, arguments))
        nxt = self.script.get(name)
        if isinstance(nxt, list):
            return nxt.pop(0) if len(nxt) > 1 else nxt[0]
        return nxt if nxt is not None else {"success": True}


def test_outcomes_follow_the_minecraft_classification():
    """Assigned, retry, drained, ok, failed, transport_error."""
    assert agent.outcome_of("request_next_task", ASSIGNED) == "assigned"
    assert agent.outcome_of("request_next_task", RETRY) == "retry"
    assert agent.outcome_of("request_next_task", DRAINED) == "drained"
    assert agent.outcome_of("report_task_progress", {"success": True}) == "ok"
    assert agent.outcome_of("report_task_progress", {"success": False}) == "failed"
    assert (
        agent.outcome_of("x", {"success": False, "transport_error": True})
        == "transport_error"
    )


def test_registration_carries_the_project_and_reads_the_objective():
    """Marcus hands work only to a registered agent; the primer is read once."""
    client = FakeClient(
        {
            "register_agent": {"success": True},
            "query_project_history": {
                "success": True,
                "data": [
                    {"subject": "objective", "opinions": [{"what": "Hold the line."}]}
                ],
            },
        }
    )
    a = agent.BoardAgent(
        client, "blue-1", "p-blue", role="commander", skills=["command"]
    )
    a.register()
    assert client.calls[0] == (
        "register_agent",
        {
            "agent_id": "blue-1",
            "name": "blue-1",
            "role": "commander",
            "skills": ["command"],
            "project_id": "p-blue",
        },
    )
    assert a.objective == "Hold the line."


def test_pull_absorbs_retries_then_holds_the_task_and_epoch(tmp_path):
    """Each ask is one logged call; the hold persists to disk."""
    client = FakeClient(
        {
            "register_agent": {"success": True},
            "request_next_task": [RETRY, RETRY, ASSIGNED],
            "query_project_history": {"success": True, "data": []},
            "get_task_context": {"success": True},
        }
    )
    log = []
    sleeps = []
    hold = tmp_path / "hold.json"
    a = agent.BoardAgent(
        client, "blue-1", "p", log=log.append, hold_path=hold, sleep=sleeps.append
    )
    r = a.pull(absorb=True)
    assert r["status"] == "assigned"
    assert r["lease_epoch"] == 7
    assert a.task == {"id": "t1", "name": "Hold the north ford"}
    assert sleeps == [1.0, 1.0]
    assert json.loads(hold.read_text()) == {"task": a.task, "lease_epoch": 7}
    pulls = [x["outcome"] for x in log if x["tool"] == "request_next_task"]
    assert pulls == ["retry", "retry", "assigned"]
    for k in ("at", "agent", "tool", "args", "outcome", "ms", "reply"):
        assert k in log[0]


def test_pull_without_absorb_returns_the_retry_and_a_drain_ends_it():
    """A turn-based world asks once per turn."""
    client = FakeClient(
        {
            "register_agent": {"success": True},
            "request_next_task": [RETRY],
            "query_project_history": {"success": True, "data": []},
        }
    )
    assert agent.BoardAgent(client, "a", "p").pull()["status"] == "retry"
    client2 = FakeClient(
        {
            "register_agent": {"success": True},
            "request_next_task": [DRAINED],
            "query_project_history": {"success": True, "data": []},
        }
    )
    assert agent.BoardAgent(client2, "a", "p").pull()["status"] == "drained"


def test_report_carries_epoch_and_evidence_and_a_close_clears_the_hold(tmp_path):
    """A restarted agent reads its hold back; a completed report clears it."""
    hold = tmp_path / "hold.json"
    hold.write_text(json.dumps({"task": {"id": "t1", "name": "n"}, "lease_epoch": 7}))
    client = FakeClient({"report_task_progress": {"success": True}})
    a = agent.BoardAgent(client, "blue-1", "p", hold_path=hold)
    assert a.task == {"id": "t1", "name": "n"}
    a.report("in_progress", "moving", progress=30, subject="ford.north")
    assert client.calls[0][1]["lease_epoch"] == 7
    assert client.calls[0][1]["subject"] == "ford.north"
    assert a.task is not None
    a.report("completed", "held", evidence={"check": "no_enemy_within", "ok": True})
    assert client.calls[1][1]["evidence"] == {"check": "no_enemy_within", "ok": True}
    assert client.calls[1][1]["progress"] == 100
    assert a.task is None
    assert not hold.exists()


def test_report_carries_the_reason_trimmed_when_given():
    """A reason goes to the kernel as why (contract 2.3.0), trimmed."""
    client = FakeClient({"report_task_progress": {"success": True}})
    a = agent.BoardAgent(client, "blue-1", "p")
    a.task, a.lease_epoch = {"id": "t1", "name": "n"}, 7
    a.report("in_progress", "moving", subject="ford.north", why="  the ford is open  ")
    assert client.calls[0][1]["why"] == "the ford is open"


def test_report_without_a_reason_sends_no_why():
    """No reason, or a blank one, sends no why key, so an older kernel sees today's call."""
    client = FakeClient({"report_task_progress": {"success": True}})
    a = agent.BoardAgent(client, "blue-1", "p")
    a.task, a.lease_epoch = {"id": "t1", "name": "n"}, 7
    a.report("in_progress", "moving", subject="ford.north")
    a.report("in_progress", "moving", subject="ford.north", why="   ")
    assert all("why" not in args for _, args in client.calls)


def test_decide_and_opinion_shapes():
    """A decision reads 'what because why.'; an opinion about the task names it."""
    client = FakeClient(
        {"log_decision": {"success": True}, "give_opinion": {"success": True}}
    )
    a = agent.BoardAgent(client, "blue-1", "p")
    a.decide("withdrew block 3", "losses passed 15%", subject="ford.north")
    assert client.calls[0][0] == "register_agent"
    decision = next(args for name, args in client.calls if name == "log_decision")
    assert decision == {
        "agent_id": "blue-1",
        "decision": "DECISION: withdrew block 3 because losses passed 15%.",
        "task_id": "",
        "subject": "ford.north",
    }
    a.task = {"id": "t1", "name": "n"}
    a.opinion("enemy.north", "red density rising", "umpire", about_task=True)
    opinion = next(args for name, args in client.calls if name == "give_opinion")
    assert opinion["task_id"] == "t1"


class ListingClient(FakeClient):
    """A fake client that also answers ``tool_arguments``, as MarcusMCPClient does."""

    def __init__(self, script, log_decision_arguments):
        super().__init__(script)
        self.log_decision_arguments = log_decision_arguments
        self.listings = 0

    def tool_arguments(self, name):
        self.listings += 1
        assert name == "log_decision"
        answer = self.log_decision_arguments
        return answer.pop(0) if isinstance(answer, list) else answer


TAKES_WHY = {"agent_id", "task_id", "decision", "subject", "why"}
NO_WHY = {"agent_id", "task_id", "decision", "subject"}


def _decision(client):
    return [args for name, args in client.calls if name == "log_decision"][-1]


def test_decide_sends_the_reason_as_why_when_the_kernel_takes_it():
    """Kernel contract 2.4.0: the reason goes as why, so a what holding "because" stays whole."""
    client = ListingClient({"log_decision": {"success": True}}, TAKES_WHY)
    a = agent.BoardAgent(client, "blue-1", "p")
    a.decide("withdrew block 3 because the ford flooded", "  losses passed 15%.  ")
    assert (_decision(client)["decision"], _decision(client)["why"]) == (
        "DECISION: withdrew block 3 because the ford flooded.",
        "losses passed 15%",
    )


def test_decide_keeps_the_sentence_on_a_kernel_without_why():
    """A kernel below contract 2.4.0 drops an unknown why, so it gets today's sentence."""
    client = ListingClient({"log_decision": {"success": True}}, NO_WHY)
    a = agent.BoardAgent(client, "blue-1", "p")
    a.decide("withdrew block 3", "losses passed 15%")
    assert _decision(client) == {
        "agent_id": "blue-1",
        "decision": "DECISION: withdrew block 3 because losses passed 15%.",
        "task_id": "",
    }


def test_decide_asks_the_kernel_once():
    """Whether log_decision takes why is read from the tool list once per agent."""
    client = ListingClient({"log_decision": {"success": True}}, TAKES_WHY)
    a = agent.BoardAgent(client, "blue-1", "p")
    a.decide("held", "ordered")
    a.decide("held again", "still ordered")
    assert client.listings == 1


def test_decide_with_an_unreadable_tool_list_keeps_the_sentence_and_asks_again():
    """An unreadable list is not an answer: the sentence works on every kernel, and the next decision asks again."""
    client = ListingClient({"log_decision": {"success": True}}, [None, TAKES_WHY])
    a = agent.BoardAgent(client, "blue-1", "p")
    a.decide("held", "ordered")
    first = dict(_decision(client))
    a.decide("held again", "still ordered")
    assert ("why" in first, first["decision"], _decision(client)["why"]) == (
        False,
        "DECISION: held because ordered.",
        "still ordered",
    )


def test_decide_with_a_blank_reason_sends_no_why():
    """A blank reason is no reason: no why key, and no dangling "because"."""
    client = ListingClient({"log_decision": {"success": True}}, TAKES_WHY)
    a = agent.BoardAgent(client, "blue-1", "p")
    a.decide("held", "   ")
    assert ("why" in _decision(client), _decision(client)["decision"]) == (
        False,
        "DECISION: held.",
    )


def test_a_missing_reply_is_a_transport_error_not_a_crash(tmp_path):
    """The shell never raises on the wire; the record says what happened."""
    client = FakeClient({"register_agent": None})
    client.script = {"register_agent": None}
    client.call_tool = lambda name, arguments=None: None
    log = []
    a = agent.BoardAgent(client, "a", "p", log=log.append)
    assert a.pull()["status"] == "error"
    assert log[0]["outcome"] == "transport_error"
    assert agent.jsonl_logger(tmp_path / "x" / "calls.jsonl")({"a": 1}) is None
    assert Path(tmp_path / "x" / "calls.jsonl").read_text() == '{"a": 1}\n'


def test_an_opinion_before_any_pull_registers_first():
    """The kernel records an opinion against the agent's registered project; so register first."""
    client = FakeClient(
        {
            "register_agent": {"success": True},
            "give_opinion": {"success": True},
            "log_decision": {"success": True},
            "query_project_history": {"success": True, "data": []},
        }
    )
    a = agent.BoardAgent(client, "blue-1", "p-blue")
    a.opinion("candidate.x", "support")
    assert client.calls[0][0] == "register_agent"
    assert [n for n, _ in client.calls if n == "give_opinion"] == ["give_opinion"]
    a.decide("held", "ordered")
    assert [n for n, _ in client.calls if n == "register_agent"] == ["register_agent"]


def test_status_names_the_agents_project():
    """Marcus #1014: get_project_status describes the project the caller
    names; with none it describes the server's active project."""
    client = FakeClient({})
    shell = agent.BoardAgent(client, "blue-1", "p-blue")
    shell.status()
    assert client.calls[-1] == ("get_project_status", {"project_id": "p-blue"})


def test_cost_registers_first_and_sends_the_calls():
    """The kernel refuses an agent it has not seen, so registration comes first."""
    client = FakeClient({"report_cost": {"success": True, "cost": {"recorded": True}}})
    a = agent.BoardAgent(client, "blue-1", "p-blue")
    calls = [{"seq": 1, "model": "claude-haiku-4-5"}]

    reply = a.cost(calls)

    assert [name for name, _ in client.calls][0] == "register_agent"
    assert client.calls[-1] == ("report_cost", {"agent_id": "blue-1", "cost": calls})
    assert reply["cost"]["recorded"] is True


def test_cost_about_the_task_names_the_card_the_agent_holds():
    """about_task is the same switch opinion() has."""
    client = FakeClient({"request_next_task": ASSIGNED})
    a = agent.BoardAgent(client, "blue-1", "p-blue")
    a.pull()

    a.cost([], about_task=True)
    a.cost([], task_id="t-finished")
    a.cost([], controller=True)

    sent = [args for name, args in client.calls if name == "report_cost"]
    assert sent[0] == {"agent_id": "blue-1", "cost": [], "task_id": "t1"}
    assert sent[1] == {"agent_id": "blue-1", "cost": [], "task_id": "t-finished"}
    assert sent[2] == {"agent_id": "blue-1", "cost": [], "controller": True}


def test_cost_about_the_task_with_no_task_held_names_no_card():
    """Nothing is held between tasks, and that is what the kernel is told."""
    client = FakeClient({})
    a = agent.BoardAgent(client, "blue-1", "p-blue")

    a.cost([], about_task=True)

    assert client.calls[-1] == ("report_cost", {"agent_id": "blue-1", "cost": []})


def test_cost_is_logged_like_every_other_board_call():
    """One record per board call, cost included."""
    seen = []
    client = FakeClient({})
    a = agent.BoardAgent(client, "blue-1", "p-blue", log=seen.append)

    a.cost([])

    assert seen[-1]["tool"] == "report_cost" and seen[-1]["outcome"] == "ok"


def test_cost_from_a_kernel_without_the_tool_says_so():
    """The refusal names the tool and the contract version it needs."""

    class OldKernel(FakeClient):
        last_error = "report_cost: no structured result in the reply"

        def call_tool(self, name, arguments=None):
            self.calls.append((name, arguments))
            return None if name == "report_cost" else {"success": True}

        def tool_names(self):
            return {"ping", "register_agent", "report_task_progress"}

    a = agent.BoardAgent(OldKernel({}), "blue-1", "p-blue")

    reply = a.cost([])

    assert reply["error_code"] == "tool_not_offered"
    assert "2.5.0" in reply["error"]
