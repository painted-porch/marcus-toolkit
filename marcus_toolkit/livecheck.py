"""
The toolbox's own live check: a real server, a scripted agent, every reply read back.

What it proves, the way every extension's free rehearsal proves it: a server
under test starts with no key and its model off; a project is seeded with
two tasks, the second depending on the first; one scripted agent registers,
pulls the first, reports with evidence, pulls the second (now claimable),
closes it, and hears the drain; the sampler read the board from outside
before and after; the server log carries no model-provider host.

When the server offers ``report_cost`` (kernel contract 2.5.0), the agent also
hands Marcus two model calls, one before it holds a card and one on the card
it holds, and the kernel's ledger is read back for both. A kernel that does
not offer the tool is named in the record and the step is not run.

When the kernel enforces a card type's declared roles (kernel contract 2.7.0,
painted-porch/marcus#1115), a second project is seeded with a card only majors
may take and an ordinary card; a scripted minor is offered only the ordinary
card and a scripted major the other. The kernel is asked first, with a
declaration it refuses only if it knows the rule; an older kernel is named in
the record and the step is not run.

Usage::

    python -m marcus_toolkit.livecheck --checkout ~/dev/marcus --out livecheck-runs
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from . import cost, integrity, measure, record, sampler, seed, server
from .agent import BoardAgent, jsonl_logger
from .client import MarcusMCPClient

TASKS: list[dict[str, Any]] = [
    {
        "name": "Say where you are",
        "description": "Report your position on the board; nothing else to do.",
        "labels": ["livecheck", "seeded"],
        "completion_criteria": ["The completion report says where the agent is"],
        "estimated_hours": 0.1,
        "priority": "high",
    },
    {
        # Marcus b33dad5f (#911): a typed card with its own id and inputs,
        # declared on the project record in the same call.
        "name": "Say it again, now that the first report is in",
        "id": "livecheck-echo",
        "task_type": "echo",
        "inputs": {"repeat": "position"},
        "description": "Only claimable once the first task is done.",
        "labels": ["livecheck", "seeded"],
        "depends_on": ["Say where you are"],
        "completion_criteria": ["The completion report repeats the position"],
        "estimated_hours": 0.1,
        "priority": "medium",
    },
]

#: The cards of the role step (kernel contract 2.7.0): one only majors may take.
CASTE_TASKS: list[dict[str, Any]] = [
    {
        "name": "Repair the wall",
        "id": "caste-heavy",
        "task_type": "heavy",
        "description": "Heavy work, declared for majors only.",
        "estimated_hours": 0.1,
        "priority": "high",
    },
    {
        "name": "Sweep the floor",
        "id": "caste-open",
        "description": "Light work any agent may take.",
        "estimated_hours": 0.1,
        "priority": "low",
    },
]

#: The role step's declaration: ``heavy`` cards are offered only to majors.
CASTE_REGISTRATIONS: dict[str, dict[str, Any]] = {
    "heavy": {"offered_to_roles": ["major"]},
}

#: The reason the probe gives on its first report, read back from the marker.
REPORT_WHY = "the task asks only for a report from the start line"

#: The first kernel contract version whose report_task_progress takes why.
WHY_SINCE_CONTRACT = "2.3.0"

#: The probe's decision. Its what holds "because", where a kernel reading the
#: sentence "what because why" cuts; sent with why apart, it stays whole.
DECISION_WHAT = "stayed at the start line because the card named it"

#: The reason the probe gives for its decision, read back as the decision's why.
DECISION_WHY = "the task asks only for a report"

#: The first kernel contract version whose log_decision takes why.
DECISION_WHY_SINCE_CONTRACT = "2.4.0"

#: The first kernel contract version that enforces declared roles and skills.
ROLES_SINCE_CONTRACT = "2.7.0"

#: The K2 declaration for the typed card: its close must carry ``position``.
TASK_TYPE_REGISTRATIONS: dict[str, dict[str, Any]] = {
    "echo": {
        "evidence_schema": {"type": "object", "required": ["position"]},
        "checks_injectable": False,
    },
}


def run(checkout: Path, out: Path, python: str = sys.executable) -> dict[str, Any]:
    """
    Run the live check and return its verdict.

    Parameters
    ----------
    checkout : Path
        A Marcus checkout to serve from.
    out : Path
        The ``runs`` root; a ``<stamp>/`` directory is created under it.
    python : str
        The interpreter that runs the server.

    Returns
    -------
    Dict[str, Any]
        ``{"PASS": bool, "checks": {...}, "record": str}``.
    """
    rec = record.RunRecord(out)
    data_dir = rec.dir / "data"
    port = server.free_port()
    config_path = rec.dir / "config_marcus.json"
    server.write_config(
        config_path,
        port=port,
        project_name="runner-livecheck",
        sqlite_db_path=data_dir / "kanban.db",
    )
    version = integrity.git_version(checkout)
    rec.write("marcus-version.txt", integrity.format_version(version))
    for key, value in [
        ("run_at", rec.stamp),
        ("kind", "marcus-toolkit live check"),
        ("port", port),
        ("checkout", f"{checkout} @ {version['commit']} ({version['dirty']} dirty)"),
        ("ai", "off, keys stripped"),
    ]:
        rec.config_line(key, value)

    srv = server.ServerUnderTest(
        checkout, data_dir, config_path, port, rec.dir / "server.log", python=python
    )
    checks: dict[str, bool] = {}
    detail: dict[str, Any] = {}
    try:
        srv.start(wait_seconds=120)
        client = MarcusMCPClient(srv.url, timeout=120)
        if not client.connect():
            raise RuntimeError(
                f"could not connect to the server under test: {client.last_error}"
            )
        seeded = seed.seed_project(
            client,
            name="runner-livecheck",
            description="the toolbox's own live check",
            tasks=TASKS,
            project_root=rec.dir / "project-root",
            objective="Say where you are; the board is the only channel.",
            task_type_registrations=TASK_TYPE_REGISTRATIONS,
        )
        rec.config_line("project_id", seeded.project_id)
        board_db = data_dir / "kanban.db"
        before = sampler.sample(board_db, seeded.project_id)

        state_dir = rec.dir / "state"
        agent = BoardAgent(
            client,
            "probe-1",
            seeded.project_id,
            role="probe",
            skills=["probe"],
            log=jsonl_logger(state_dir / "probe-1" / "board-calls.jsonl"),
            hold_path=state_dir / "probe-1" / "board-hold.json",
        )
        offers_cost = cost.TOOL in (client.tool_names() or set())
        detail["report_cost"] = (
            "exercised"
            if offers_cost
            else "not offered by this kernel (kernel contract below "
            f"{cost.SINCE_CONTRACT}); step not run"
        )
        if offers_cost:
            detail["cost_no_card"] = agent.cost([_probe_call("no-card", 3012, 410)])
        first = agent.pull()
        detail["first_pull"] = first.get("status")
        if first.get("status") == "assigned":
            why_support = _why_support(client, "report_task_progress")
            takes_why = why_support == "takes"
            agent.report(
                "in_progress",
                "at the start line",
                progress=30,
                subject="position.start",
                why=REPORT_WHY if takes_why else None,
            )
            detail["report_why"] = {
                "takes": "exercised",
                "not_taken": "report_task_progress takes no why on this kernel"
                f" (kernel contract below {WHY_SINCE_CONTRACT}); step not run",
                "unknown": "the kernel's tool list could not be read, so whether"
                " it takes why is unknown",
            }[why_support]
            if takes_why:
                detail["report_why_read_back"] = _marker_why(
                    client, seeded.project_id, "position.start", "probe-1"
                )
            if offers_cost:
                detail["cost_on_card"] = agent.cost(
                    [_probe_call("on-card", 100, 20)], about_task=True
                )
            decision_support = _why_support(client, "log_decision")
            agent.decide(DECISION_WHAT, DECISION_WHY, subject="position.start")
            detail["decision_why"] = {
                "takes": "exercised",
                "not_taken": "log_decision takes no why on this kernel"
                f" (kernel contract below {DECISION_WHY_SINCE_CONTRACT});"
                " step not run",
                "unknown": "the kernel's tool list could not be read, so whether"
                " log_decision takes why is unknown",
            }[decision_support]
            if decision_support == "takes":
                detail["decision_read_back"] = _decision_read_back(
                    client, seeded.project_id, "probe-1"
                )
            agent.opinion(
                "position.start",
                "the start line is where the board says it is",
                "I looked",
            )
            r1 = agent.report(
                "completed",
                "I am at the start line",
                evidence={"position": "start line", "task": first["task"].get("name")},
            )
            detail["first_close"] = r1.get("success")
        second = agent.pull()
        detail["second_pull"] = second.get("status")
        if second.get("status") == "assigned":
            r2 = agent.report(
                "completed",
                "Still at the start line",
                evidence={"position": "start line", "task": second["task"].get("name")},
            )
            detail["second_close"] = r2.get("success")
        third = agent.pull()
        detail["third_pull"] = third.get("status")
        after = sampler.sample(board_db, seeded.project_id)

        calls = measure.read_calls(state_dir)
        pulls = measure.pulls(calls)
        board = measure.board_from_db(board_db, seeded.project_id)
        model_calls = srv.model_calls()
        second_task = (second.get("task") or {}) if isinstance(second, dict) else {}
        declaration = _project_declaration(data_dir, seeded.project_id)
        measurements = {
            "project_id": seeded.project_id,
            "board": board,
            "board_calls": measure.board_calls(calls),
            "pulls": pulls,
            "sampler_before": before,
            "sampler_after": after,
            "model_calls_in_server_log": model_calls,
            "detail": detail,
        }
        rec.write("measurements.json", json.dumps(measurements, indent=2) + "\n")
        checks = {
            "board holds 3 cards (2 seeded + About)": board["total_tasks"] == 3,
            "the sampler saw 1 claimable and 1 unclaimable before": before[
                "tasks_claimable"
            ]
            == 1
            and before["tasks_unclaimable"] == 1,
            "first pull assigned the first task": first.get("status") == "assigned"
            and (first.get("task") or {}).get("name") == TASKS[0]["name"],
            "the first close was accepted": detail.get("first_close") is True,
            "second pull assigned the dependent task": second.get("status")
            == "assigned"
            and (second.get("task") or {}).get("name") == TASKS[1]["name"],
            "the second close was accepted": detail.get("second_close") is True,
            "the typed card came back under its own id, type and inputs": (
                second_task.get("id") == TASKS[1]["id"]
                and second_task.get("task_type") == TASKS[1]["task_type"]
                and second_task.get("inputs") == TASKS[1]["inputs"]
            ),
            "the project record carries the K2 declaration": declaration
            == TASK_TYPE_REGISTRATIONS,
            "the third pull heard the drain": third.get("status") == "drained",
            "both seeded cards are done on the board": board["completed"] == 3,
            "the sampler saw nothing claimable after": after["tasks_claimable"] == 0,
            "every board call was read back": bool(calls)
            and all("reply" in c for c in calls),
            "the server made zero model calls": model_calls == 0,
        }
        if detail.get("report_why") == "exercised":
            checks["the report's reason is the why of its marker"] = (
                detail.get("report_why_read_back") == REPORT_WHY
            )
        elif "unknown" in str(detail.get("report_why", "")):
            # Codex P2 on #18: an unreadable tool list is not "an older kernel".
            checks["the kernel's tool list said whether it takes why"] = False
        if detail.get("decision_why") == "exercised":
            checks["the decision's what and reason read back whole"] = detail.get(
                "decision_read_back"
            ) == {"what": f"DECISION: {DECISION_WHAT}.", "why": DECISION_WHY}
        elif "unknown" in str(detail.get("decision_why", "")):
            checks["the kernel's tool list said whether log_decision takes why"] = False
        if offers_cost:
            first_id = (first.get("task") or {}).get("id")
            ledger = _ledger_rows(data_dir, "probe-1")
            detail["ledger"] = ledger
            checks[
                "the reported calls are in the kernel's ledger, one with no card"
                " and one on the card held"
            ] = ledger == {
                "3012": {"task_id": None, "attribution": "between_tasks"},
                "100": {"task_id": first_id, "attribution": "held"},
            }
            resent = agent.cost([_probe_call("no-card", 3012, 410)])
            receipt = resent.get("cost") or {}
            detail["cost_resent"] = resent
            checks["a call sent again is counted once"] = (
                receipt.get("accepted"),
                receipt.get("already_present"),
            ) == (0, 1) and len(_ledger_rows(data_dir, "probe-1")) == 2
            rec.write("measurements.json", json.dumps(measurements, indent=2) + "\n")
        roles = _kernel_enforces_roles(client, rec.dir)
        detail["roles"] = {
            "enforced": "exercised",
            "not_enforced": "not enforced by this kernel (kernel contract below "
            f"{ROLES_SINCE_CONTRACT}); step not run",
            "unknown": "the kernel gave no usable answer to the role probe",
        }[roles]
        if roles == "enforced":
            checks.update(_role_step(client, rec.dir, state_dir, detail))
        elif roles == "unknown":
            # Codex P2 on #16: no answer is not "an older kernel".
            checks["the kernel answered the role probe"] = False
        rec.write("measurements.json", json.dumps(measurements, indent=2) + "\n")
    finally:
        srv.stop()
        rec.copy_in(data_dir / "kanban.db", "kanban.db")
    verdict = {
        "PASS": all(checks.values()) and bool(checks),
        "checks": checks,
        "record": str(rec.dir),
    }
    rec.write("VERDICT.json", json.dumps(verdict, indent=2) + "\n")
    return verdict


def _why_support(client: Any, tool: str) -> str:
    """
    Say whether one of the kernel's tools takes ``why``.

    Parameters
    ----------
    client : Any
        A connected client with ``tool_arguments``.
    tool : str
        ``report_task_progress`` (``why`` since kernel contract 2.3.0) or
        ``log_decision`` (since 2.4.0).

    Returns
    -------
    str
        ``"takes"``, ``"not_taken"`` (an older kernel), or ``"unknown"`` when
        the tool list could not be read; an unknown answer is not read as an
        older kernel (Codex P2 on marcus-toolkit#18).
    """
    arguments = client.tool_arguments(tool)
    if arguments is None:
        return "unknown"
    return "takes" if "why" in arguments else "not_taken"


def _decision_read_back(
    client: MarcusMCPClient, project_id: str, agent_id: str
) -> dict[str, Any] | None:
    """
    Read back the what and why of an agent's latest decision.

    Parameters
    ----------
    client : MarcusMCPClient
        A connected client.
    project_id : str
        The project the decision is on.
    agent_id : str
        The agent that logged it.

    Returns
    -------
    Optional[Dict[str, Any]]
        ``{"what": ..., "why": ...}`` of the agent's last decision row, or
        ``None`` when no decision of the agent is on the board.
    """
    reply = client.call_tool(
        "query_project_history",
        {
            "project_id": project_id,
            "query_type": "decisions",
            "agent_id": agent_id,
            "kind": "decision",
        },
    )
    rows = [
        row
        for row in (reply or {}).get("data") or []
        if isinstance(row, dict) and row.get("agent_id") == agent_id
    ]
    if not rows:
        return None
    return {"what": rows[-1].get("what"), "why": rows[-1].get("why")}


def _marker_why(
    client: MarcusMCPClient, project_id: str, subject: str, agent_id: str
) -> str | None:
    """
    Read back the reason an agent's marker on a subject carries.

    Parameters
    ----------
    client : MarcusMCPClient
        A connected client.
    project_id : str
        The project the marker is on.
    subject : str
        The marker's subject.
    agent_id : str
        The agent that left it.

    Returns
    -------
    Optional[str]
        The marker's ``why``, or ``None`` when no such marker is on the board.
    """
    reply = client.call_tool(
        "query_project_history",
        {"project_id": project_id, "query_type": "opinions", "subject": subject},
    )
    for entry in (reply or {}).get("data") or []:
        for opinion in entry.get("opinions") or []:
            if opinion.get("agent_id") == agent_id:
                why = opinion.get("why")
                return why if isinstance(why, str) else None
    return None


def _kernel_enforces_roles(client: MarcusMCPClient, run_dir: Path) -> str:
    """
    Ask the kernel whether it knows declared roles, without the toolkit's check.

    A kernel from contract 2.7.0 refuses a declaration that names
    ``offered_to_roles`` as a single string; an older kernel does not read the
    key and creates the project. The call goes straight to the client, past
    :func:`seed.validate_task_type_registrations`, which would refuse it first.

    Parameters
    ----------
    client : MarcusMCPClient
        A connected client.
    run_dir : Path
        The run's directory, for the probe project's root.

    Returns
    -------
    str
        ``"enforced"`` when the kernel refused the probe and named
        ``offered_to_roles``; ``"not_enforced"`` when it created the project;
        ``"unknown"`` for no reply or any other refusal, which the caller
        treats as a failure, never as an older kernel.
    """
    reply = client.call_tool(
        "create_project",
        {
            "project_name": "runner-livecheck-role-probe",
            "description": "Does this kernel read offered_to_roles?",
            "options": {
                "mode": "new_project",
                "provider": "sqlite",
                "project_root": str((run_dir / "role-probe-root").resolve()),
                "tasks": [{"name": "Probe", "task_type": "probe"}],
                "task_type_registrations": {"probe": {"offered_to_roles": "major"}},
            },
        },
    )
    if isinstance(reply, dict) and reply.get("success") is True:
        return "not_enforced"
    if (
        isinstance(reply, dict)
        and reply.get("success") is False
        and "offered_to_roles" in json.dumps(reply)
    ):
        return "enforced"
    error = getattr(client, "last_error", None)
    print(
        f"role probe: no usable answer: reply {json.dumps(reply)[:500]};"
        f" client error {error}",
        file=sys.stderr,
    )
    return "unknown"


def _role_step(
    client: MarcusMCPClient, run_dir: Path, state_dir: Path, detail: dict[str, Any]
) -> dict[str, bool]:
    """
    Seed a card only majors may take and prove who is offered what.

    Parameters
    ----------
    client : MarcusMCPClient
        A connected client.
    run_dir : Path
        The run's directory, for the project's root.
    state_dir : Path
        Where the scripted agents keep their call logs and holds.
    detail : Dict[str, Any]
        Filled with each pull's status and card, for the record.

    Returns
    -------
    Dict[str, bool]
        The step's checks, by name.
    """
    seeded = seed.seed_project(
        client,
        name="runner-livecheck-castes",
        description="the toolbox's live check of declared roles",
        tasks=CASTE_TASKS,
        project_root=run_dir / "castes-root",
        task_type_registrations=CASTE_REGISTRATIONS,
    )
    agents = {
        role: BoardAgent(
            client,
            f"{role}-1",
            seeded.project_id,
            role=role,
            skills=[role],
            log=jsonl_logger(state_dir / f"{role}-1" / "board-calls.jsonl"),
            hold_path=state_dir / f"{role}-1" / "board-hold.json",
        )
        for role in ("minor", "major")
    }
    minor_first = agents["minor"].pull()
    if minor_first.get("status") == "assigned":
        agents["minor"].report("completed", "swept")
    minor_second = agents["minor"].pull()
    major_first = agents["major"].pull()
    if major_first.get("status") == "assigned":
        agents["major"].report("completed", "repaired", evidence={"repaired": True})
    major_second = agents["major"].pull()
    pulls = {
        "minor_first": minor_first,
        "minor_second": minor_second,
        "major_first": major_first,
        "major_second": major_second,
    }
    detail["role_pulls"] = {
        name: [reply.get("status"), (reply.get("task") or {}).get("id")]
        for name, reply in pulls.items()
    }

    def card(reply: dict[str, Any]) -> Any:
        return (reply.get("task") or {}).get("id")

    return {
        "the role rule: the minor is offered the ordinary card first": (
            minor_first.get("status") == "assigned"
            and card(minor_first) == "caste-open"
        ),
        "the role rule: with only the majors' card left, the minor gets nothing": (
            # Codex P2 on #16: the kernel's no-task answer, not any failure.
            minor_second.get("status")
            == "retry"
        ),
        "the role rule: the major is offered the majors' card": (
            major_first.get("status") == "assigned"
            and card(major_first) == "caste-heavy"
        ),
        "the role rule: the board drains once both cards are done": (
            major_second.get("status") == "drained"
        ),
    }


def _probe_call(seq: str, input_tokens: int, output_tokens: int) -> dict[str, Any]:
    """Build one model call for the probe to report; no model is called."""
    return cost.call_record(
        f"livecheck-{seq}",
        "claude-haiku-4-5",
        {"input_tokens": input_tokens, "output_tokens": output_tokens},
        reported_by="harness",
    )


def _ledger_rows(data_dir: Path, agent_id: str) -> dict[str, dict[str, Any]]:
    """
    Read what the kernel recorded for an agent, straight from its ledger file.

    Parameters
    ----------
    data_dir : Path
        The server's data directory.
    agent_id : str
        The agent whose rows to read.

    Returns
    -------
    Dict[str, Dict[str, Any]]
        Input tokens (as text) to the row's ``task_id`` and ``attribution``;
        empty when there is no ledger.
    """
    ledger = data_dir / "costs.db"
    if not ledger.is_file():
        return {}
    with sqlite3.connect(f"file:{ledger}?mode=ro", uri=True) as conn:
        rows = conn.execute(
            "SELECT input_tokens, task_id, attribution FROM token_events"
            " WHERE agent_id = ?",
            (agent_id,),
        ).fetchall()
    return {
        str(tokens): {"task_id": task_id, "attribution": attribution}
        for tokens, task_id, attribution in rows
    }


def _project_declaration(data_dir: Path, project_id: str) -> dict[str, Any]:
    """
    Read a project's ``task_type_registrations`` from the registry file.

    Parameters
    ----------
    data_dir : Path
        The server under test's data directory.
    project_id : str
        The registry id ``create_project`` returned.

    Returns
    -------
    Dict[str, Any]
        The declaration, or ``{}`` when the file or the project is absent.
    """
    path = data_dir / "marcus_state" / "projects.json"
    try:
        projects = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    entry = projects.get(project_id) if isinstance(projects, dict) else None
    declaration = (entry or {}).get("task_type_registrations")
    return dict(declaration) if isinstance(declaration, dict) else {}


def main(argv: list[str] | None = None) -> int:
    """CLI entry point; exit 0 on PASS."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--checkout", required=True, help="a Marcus checkout to serve from"
    )
    parser.add_argument("--out", default="livecheck-runs", help="where the record goes")
    parser.add_argument("--python", default=sys.executable)
    args = parser.parse_args(argv)
    verdict = run(Path(args.checkout).resolve(), Path(args.out), args.python)
    print(json.dumps(verdict, indent=2))
    return 0 if verdict["PASS"] else 1


if __name__ == "__main__":
    sys.exit(main())
