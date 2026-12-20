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

from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any

#: The kernel tool this module calls.
TOOL = "report_cost"
#: The first kernel contract version that has it.
SINCE_CONTRACT = "2.5.0"

#: The kernel's name for each count, and the names a usage block may give it:
#: Anthropic's, the pi agent's short ones, and the kernel's own.
_COUNT_NAMES: dict[str, tuple[str, ...]] = {
    "input_tokens": ("input_tokens", "input"),
    "output_tokens": ("output_tokens", "output"),
    "cache_read_tokens": ("cache_read_input_tokens", "cacheRead", "cache_read_tokens"),
    "cache_creation_tokens": (
        "cache_creation_input_tokens",
        "cacheWrite",
        "cache_creation_tokens",
    ),
}
#: A call always has these two; a vendor leaves the cache counts out, or sends
#: null, when nothing was cached.
_REQUIRED_COUNTS = ("input_tokens", "output_tokens")


def _counts(usage: Any) -> dict[str, int]:
    """
    Read the four token counts out of a usage block, strictly.

    Parameters
    ----------
    usage : Any
        The usage block as the vendor returned it.

    Returns
    -------
    Dict[str, int]
        The kernel's four count names, each a non-negative whole number.

    Raises
    ------
    ValueError
        When ``usage`` is not a mapping, lacks the input or the output count,
        or carries a count that is not a non-negative whole number. A count
        quietly read as zero would understate what the call cost.
    """
    if not isinstance(usage, Mapping):
        raise ValueError(
            "usage must be the vendor's usage block: a mapping with input and"
            f" output token counts, got {type(usage).__name__}"
        )
    counts: dict[str, int] = {}
    for kernel_name, names in _COUNT_NAMES.items():
        given = next((name for name in names if name in usage), None)
        required = kernel_name in _REQUIRED_COUNTS
        if given is None or (usage[given] is None and not required):
            if required:
                raise ValueError(
                    f"usage has no {names[0]}: a call record needs both the"
                    " input and the output token count"
                )
            counts[kernel_name] = 0
            continue
        value = usage[given]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(
                f"usage.{given} must be a non-negative whole number, got {value!r}"
            )
        counts[kernel_name] = value
    return counts


def _one_hour_writes(usage: Mapping[str, Any], writes: int) -> int:
    """
    Read how many of the cache writes went to the one-hour cache.

    Parameters
    ----------
    usage : Mapping[str, Any]
        The vendor's usage block.
    writes : int
        The call's cache writes, already read.

    Returns
    -------
    int
        ``cache_creation.ephemeral_1h_input_tokens`` (Anthropic), or
        ``cache_creation_1h_tokens``, or 0 when the block names neither.

    Raises
    ------
    ValueError
        When the count is not a non-negative whole number, or is more than
        the writes it is part of. One-hour writes cost twice the input price,
        so a wrong count is a wrong price (painted-porch/marcus #1131).
    """
    split = usage.get("cache_creation")
    if split is not None and not isinstance(split, Mapping):
        raise ValueError(
            f"usage.cache_creation must be a mapping, got {type(split).__name__}"
        )
    if split is not None and split.get("ephemeral_1h_input_tokens") is not None:
        name, value = (
            "cache_creation.ephemeral_1h_input_tokens",
            split["ephemeral_1h_input_tokens"],
        )
    elif usage.get("cache_creation_1h_tokens") is not None:
        name, value = "cache_creation_1h_tokens", usage["cache_creation_1h_tokens"]
    else:
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(
            f"usage.{name} must be a non-negative whole number, got {value!r}"
        )
    if value > writes:
        raise ValueError(
            f"usage.{name} ({value}) is more than the cache writes ({writes});"
            " the one-hour writes are part of them"
        )
    return int(value)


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
    aggregate: bool = False,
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
    aggregate : bool
        ``True`` when ``usage`` sums several model requests (a session's
        totals), so Marcus does not apply a price that depends on one
        request's prompt length (kernel contract 2.6.0).

    Returns
    -------
    Dict[str, Any]
        The record. Optional fields appear only when given. The one-hour
        cache writes (``cache_creation_1h_tokens``, kernel contract 2.6.0)
        appear only when there are some, and ``aggregate`` only when true, so
        a record that needs neither is one a 2.5 kernel takes.

    Raises
    ------
    ValueError
        When ``usage`` is not a usage block, lacks the input or the output
        count, or carries a count that is not a non-negative whole number. A
        count read as zero would be a false entry in the ledger. An absent or
        null cache count is zero: a vendor sends that when nothing was cached.
    """
    counts = _counts(usage)
    one_hour = _one_hour_writes(usage, counts["cache_creation_tokens"])
    if at is None:
        at = datetime.now(UTC)
    record: dict[str, Any] = {
        "seq": seq,
        "at": at.isoformat() if isinstance(at, datetime) else at,
        "provider": provider,
        "model": model,
        **counts,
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
    if one_hour:
        record["cache_creation_1h_tokens"] = one_hour
    if aggregate:
        record["aggregate"] = True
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
