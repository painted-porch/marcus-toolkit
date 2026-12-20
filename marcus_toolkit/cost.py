"""
Hand Marcus the model calls an agent made, with or without a card.

Marcus keeps a cost ledger: one row per model call, which it prices itself. A
call reaches that ledger when someone tells Marcus about it. The kernel's
``report_cost`` tool (kernel contract 2.5.0, painted-porch/marcus#1116) takes a
list of calls for a registered agent, and the card is optional: a session that
asked for work and got none, an agent that only posts opinions and a planner
all made calls that belong to no card.

Three things are here.

:func:`call_record`
    One model call in the shape the tool takes, built from the usage block a
    vendor returns. The vendors and the kernel use different field names
    (``cache_read_input_tokens`` against ``cache_read_tokens``), and the kernel
    refuses a record with a field it does not know.
:func:`report_cost`
    The call itself, for a caller that is not an agent: a launcher reporting
    what a worker session spent.
:meth:`marcus_toolkit.agent.BoardAgent.cost`
    The same call on the agent shell, which registers first and logs it.

Marcus stamps the project, the run and the card; a caller never sets them.
Sending a record again is safe: the kernel counts a call once, by run, agent
and ``seq``.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from .usage import normalize_usage

#: The kernel tool this module calls.
TOOL = "report_cost"
#: The first kernel contract version that has it.
SINCE_CONTRACT = "2.5.0"


def call_record(
    seq: str | int,
    model: str,
    usage: Any,
    *,
    at: str | datetime | None = None,
    provider: str = "anthropic",
    usd: float | None = None,
    priced_by: str | None = None,
    api: str | None = None,
    reported_by: str | None = None,
    basis: str = "vendor_usage_block",
) -> dict[str, Any]:
    """
    Build one model call in the shape ``report_cost`` takes.

    Parameters
    ----------
    seq : Union[str, int]
        The call's id, the same every time this call is sent. Marcus counts a
        call once by run, agent and ``seq``, so a stable ``seq`` makes a resend
        safe.
    model : str
        The model that was called, as the vendor names it.
    usage : Any
        The usage block the vendor returned: a mapping with ``input_tokens``
        and ``output_tokens`` (and ``cache_read_input_tokens``,
        ``cache_creation_input_tokens``), or with ``input``, ``output``,
        ``cacheRead`` and ``cacheWrite``.
    at : Optional[Union[str, datetime]]
        When the call was made, as ISO 8601 text or a datetime; now when
        omitted.
    provider : str
        The vendor, for example ``anthropic`` or ``openai``.
    usd : Optional[float]
        The caller's own price for the call. Marcus keeps it beside its own
        price and never uses it instead.
    priced_by : Optional[str]
        Whose price table produced ``usd``.
    api : Optional[str]
        The endpoint's label.
    reported_by : Optional[str]
        ``agent`` or ``harness``; the kernel's default applies when omitted.
    basis : str
        ``vendor_usage_block`` (the default: these are the vendor's numbers,
        relayed untouched) or ``attested``.

    Returns
    -------
    Dict[str, Any]
        The record. Optional fields appear only when given.

    Raises
    ------
    ValueError
        When ``usage`` is not a usage block. A record with invented zeros
        would be a false entry in the ledger.
    """
    counts = normalize_usage(usage)
    if counts is None:
        raise ValueError(
            "usage must be the vendor's usage block: a mapping with input and"
            f" output token counts, got {type(usage).__name__}"
        )
    if at is None:
        at = datetime.now(UTC)
    record: dict[str, Any] = {
        "seq": seq,
        "at": at.isoformat() if isinstance(at, datetime) else at,
        "provider": provider,
        "model": model,
        "input_tokens": counts["input"],
        "output_tokens": counts["output"],
        "cache_read_tokens": counts["cacheRead"],
        "cache_creation_tokens": counts["cacheWrite"],
        "basis": basis,
    }
    for key, value in (
        ("usd", usd),
        ("priced_by", priced_by),
        ("api", api),
        ("reported_by", reported_by),
    ):
        if value is not None:
            record[key] = value
    return record


def arguments(
    agent_id: str,
    calls: Iterable[dict[str, Any]],
    task_id: str | None = None,
    controller: bool = False,
) -> dict[str, Any]:
    """
    Build the tool's arguments, leaving out what was not asked for.

    Parameters
    ----------
    agent_id : str
        The registered agent the calls belong to.
    calls : Iterable[Dict[str, Any]]
        The call records.
    task_id : Optional[str]
        The card the calls were spent on.
    controller : bool
        True when the caller is a controlling process such as a planner.

    Returns
    -------
    Dict[str, Any]
        ``agent_id`` and ``cost``, plus ``task_id`` and ``controller`` only
        when given.
    """
    args: dict[str, Any] = {"agent_id": agent_id, "cost": list(calls)}
    if task_id:
        args["task_id"] = task_id
    if controller:
        args["controller"] = True
    return args


def unanswered(client: Any) -> dict[str, Any]:
    """
    Say why a ``report_cost`` call got no readable reply.

    A kernel older than contract 2.5.0 does not have the tool, and answers a
    call to it with nothing a client can read. When the client can list the
    server's tools and ``report_cost`` is not among them, that is the reason.

    Parameters
    ----------
    client : Any
        The client the call went through. ``tool_names`` and ``last_error``
        are used when it has them.

    Returns
    -------
    Dict[str, Any]
        A refusal: ``error_code: "tool_not_offered"`` when the server does not
        offer the tool, otherwise a transport error carrying the client's own
        last error.
    """
    lister = getattr(client, "tool_names", None)
    offered = lister() if callable(lister) else None
    if offered is not None and TOOL not in offered:
        return {
            "success": False,
            "error_code": "tool_not_offered",
            "error": (
                f"this Marcus server does not offer {TOOL}; the tool needs"
                f" kernel contract {SINCE_CONTRACT} or later, so nothing was"
                " recorded"
            ),
        }
    detail = str(getattr(client, "last_error", "") or "no reply")
    return {"success": False, "error": detail, "transport_error": True}


def report_cost(
    client: Any,
    agent_id: str,
    calls: Iterable[dict[str, Any]],
    *,
    task_id: str | None = None,
    controller: bool = False,
) -> dict[str, Any]:
    """
    Hand Marcus the model calls an agent made.

    For a caller that is not itself an agent, such as a launcher reporting
    what a worker session spent. An agent uses
    :meth:`marcus_toolkit.agent.BoardAgent.cost`.

    Parameters
    ----------
    client : Any
        A connected client with ``call_tool``.
    agent_id : str
        The registered agent the calls belong to.
    calls : Iterable[Dict[str, Any]]
        The call records; see :func:`call_record`.
    task_id : Optional[str]
        The card the calls were spent on. It must be assigned to the agent;
        leave it out for calls that belong to no card.
    controller : bool
        True when the calls are a controlling process's, such as a planner's.
        They are never charged to a card.

    Returns
    -------
    Dict[str, Any]
        The kernel's reply: ``success`` and ``cost``, the receipt
        (``recorded``, ``run_id``, ``batch_id``, ``accepted``,
        ``already_present``, ``rejected``), with ``error`` when nothing was
        recorded. A call that got no reply returns the refusal of
        :func:`unanswered`.
    """
    reply = client.call_tool(TOOL, arguments(agent_id, calls, task_id, controller))
    if reply is None:
        return unanswered(client)
    return dict(reply)
