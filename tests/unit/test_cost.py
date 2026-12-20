"""Unit tests for marcus_toolkit.cost."""

from datetime import UTC, datetime

import pytest

from marcus_toolkit import cost

pytestmark = pytest.mark.unit

ANTHROPIC_USAGE = {
    "input_tokens": 3012,
    "output_tokens": 410,
    "cache_read_input_tokens": 9000,
    "cache_creation_input_tokens": 120,
}
RECEIPT = {
    "success": True,
    "cost": {"recorded": True, "accepted": 1, "already_present": 0, "rejected": []},
}


class FakeClient:
    """Answers one scripted reply and records every call."""

    def __init__(self, reply, offered=None):
        self.reply = reply
        self.offered = offered
        self.calls = []
        self.last_error = "report_cost: no structured result in the reply"

    def call_tool(self, name, arguments=None):
        self.calls.append((name, arguments))
        return self.reply

    def tool_names(self):
        return self.offered


class BareClient:
    """A client that can only call a tool: the least the toolkit asks of one."""

    def __init__(self, reply):
        self.reply = reply

    def call_tool(self, name, arguments=None):
        return self.reply


def test_call_record_writes_the_kernels_field_names_from_a_vendors_usage_block():
    """The vendor says cache_read_input_tokens; the kernel takes cache_read_tokens."""
    record = cost.call_record(
        "turn-1", "claude-haiku-4-5", ANTHROPIC_USAGE, at="2026-12-19T18:04:11Z"
    )

    assert record == {
        "seq": "turn-1",
        "at": "2026-12-19T18:04:11Z",
        "provider": "anthropic",
        "model": "claude-haiku-4-5",
        "input_tokens": 3012,
        "output_tokens": 410,
        "cache_read_tokens": 9000,
        "cache_creation_tokens": 120,
        "basis": "vendor_usage_block",
    }


def test_call_record_reads_the_short_names_too():
    """The pi agent writes input, output, cacheRead and cacheWrite."""
    record = cost.call_record(
        7,
        "claude-sonnet-5",
        {"input": 5, "output": 2, "cacheRead": 40, "cacheWrite": 3},
    )

    assert (
        record["seq"],
        record["input_tokens"],
        record["output_tokens"],
        record["cache_read_tokens"],
        record["cache_creation_tokens"],
    ) == (7, 5, 2, 40, 3)


def test_call_record_stamps_now_when_no_time_is_given():
    """A caller that reports at once need not carry a clock."""
    before = datetime.now(UTC)

    record = cost.call_record("a", "claude-haiku-4-5", ANTHROPIC_USAGE)

    assert before <= datetime.fromisoformat(record["at"]) <= datetime.now(UTC)


def test_call_record_takes_a_datetime():
    """A datetime is written as ISO 8601 with its offset."""
    at = datetime(2026, 12, 19, 18, 4, 11, tzinfo=UTC)

    record = cost.call_record("a", "claude-haiku-4-5", ANTHROPIC_USAGE, at=at)

    assert record["at"] == "2026-12-19T18:04:11+00:00"


def test_call_record_carries_only_the_optional_fields_it_was_given():
    """The kernel refuses a field it does not know, so nothing is invented."""
    record = cost.call_record(
        "a",
        "gpt-4o",
        {"input": 1, "output": 1},
        provider="openai",
        usd=0.0004,
        priced_by="my-table",
        api="responses",
        reported_by="harness",
        basis="attested",
    )

    assert (
        record["provider"],
        record["usd"],
        record["priced_by"],
        record["api"],
        record["reported_by"],
        record["basis"],
    ) == ("openai", 0.0004, "my-table", "responses", "harness", "attested")
    plain = cost.call_record("b", "gpt-4o", {"input": 1, "output": 1})
    assert not {"usd", "priced_by", "api", "reported_by"} & set(plain)


@pytest.mark.parametrize("usage", [None, {}, {"tokens": 5}, "3012", [1, 2]])
def test_call_record_refuses_what_is_not_a_usage_block(usage):
    """A record with made-up zeros would be a false entry in the ledger."""
    with pytest.raises(ValueError, match="usage"):
        cost.call_record("a", "claude-haiku-4-5", usage)


@pytest.mark.parametrize(
    "usage",
    [
        {"input_tokens": 3012, "output_tokens": None},
        {"input_tokens": 3012},
        {"output_tokens": 410},
        {"input_tokens": "3012", "output_tokens": 410},
        {"input_tokens": -1, "output_tokens": 410},
        {"input_tokens": True, "output_tokens": 410},
        {"input_tokens": 3012.0, "output_tokens": 410},
        {"input_tokens": 1, "output_tokens": 1, "cache_read_input_tokens": "9"},
        {"input_tokens": 1, "output_tokens": 1, "cache_creation_input_tokens": -3},
        {"input": 5, "output": 2, "cacheRead": [40]},
    ],
)
def test_call_record_refuses_a_usage_block_with_a_missing_or_invalid_count(usage):
    """A count turned into zero would understate what the call cost."""
    with pytest.raises(ValueError, match="usage"):
        cost.call_record("a", "claude-haiku-4-5", usage)


def test_call_record_reads_an_absent_or_null_cache_count_as_zero():
    """A vendor leaves the cache counts out, or sends null, when nothing was cached."""
    record = cost.call_record(
        "a",
        "claude-haiku-4-5",
        {
            "input_tokens": 0,
            "output_tokens": 7,
            "cache_read_input_tokens": None,
        },
    )

    assert (
        record["input_tokens"],
        record["output_tokens"],
        record["cache_read_tokens"],
        record["cache_creation_tokens"],
    ) == (0, 7, 0, 0)


def test_report_cost_sends_the_agent_and_the_calls_and_nothing_else():
    """A call with no card names no card."""
    client = FakeClient(RECEIPT)
    calls = [cost.call_record("a", "claude-haiku-4-5", ANTHROPIC_USAGE)]

    reply = cost.report_cost(client, "worker-2", calls)

    assert client.calls == [("report_cost", {"agent_id": "worker-2", "cost": calls})]
    assert reply == RECEIPT


def test_report_cost_names_the_card_or_the_controller_only_when_asked():
    """The kernel reads a present key, so an absent one must stay absent."""
    client = FakeClient(RECEIPT)

    cost.report_cost(client, "worker-2", [], task_id="card-1")
    cost.report_cost(client, "planner", [], controller=True)

    assert client.calls[0][1] == {
        "agent_id": "worker-2",
        "cost": [],
        "task_id": "card-1",
    }
    assert client.calls[1][1] == {"agent_id": "planner", "cost": [], "controller": True}


def test_report_cost_copies_the_calls_it_is_given():
    """A generator or a tuple is sent as a list."""
    client = FakeClient(RECEIPT)

    cost.report_cost(client, "worker-2", (c for c in [{"seq": 1}]))

    assert client.calls[0][1]["cost"] == [{"seq": 1}]


def test_a_kernel_that_does_not_offer_the_tool_is_named_as_the_reason():
    """An older kernel answers with nothing readable; the caller is told why."""
    client = FakeClient(None, offered={"ping", "report_task_progress"})

    reply = cost.report_cost(client, "worker-2", [])

    assert reply["success"] is False
    assert reply["error_code"] == "tool_not_offered"
    assert "report_cost" in reply["error"] and "2.5.0" in reply["error"]
    assert "transport_error" not in reply


def test_a_lost_reply_from_a_kernel_that_offers_the_tool_is_a_transport_error():
    """The tool is there, so the reason is the client's last error."""
    client = FakeClient(None, offered={"ping", "report_cost"})

    reply = cost.report_cost(client, "worker-2", [])

    assert reply["success"] is False
    assert reply["transport_error"] is True
    assert "no structured result" in reply["error"]


def test_a_client_that_cannot_list_tools_gets_the_plain_transport_error():
    """The toolkit asks a client only for call_tool."""
    reply = cost.report_cost(BareClient(None), "worker-2", [])

    assert (reply["success"], reply["transport_error"]) == (False, True)


def test_call_record_passes_on_the_one_hour_cache_writes():
    """The vendor's one-hour write count reaches the record (kernel contract 2.6.0).

    One-hour writes cost twice the input price; without the count Marcus prices
    them at the five-minute rate, 1.25 times (painted-porch/marcus #1131).
    """
    usage = dict(
        ANTHROPIC_USAGE,
        cache_creation={
            "ephemeral_5m_input_tokens": 20,
            "ephemeral_1h_input_tokens": 100,
        },
    )
    record = cost.call_record(
        "turn-1", "claude-fable-5-2", usage, at="2026-12-19T18:04:11Z"
    )

    assert (record["cache_creation_tokens"], record["cache_creation_1h_tokens"]) == (
        120,
        100,
    )


def test_call_record_leaves_the_new_fields_out_when_they_say_nothing():
    """No one-hour writes and a single call: the record is what a 2.5 kernel takes."""
    record = cost.call_record(
        "turn-1", "claude-haiku-4-5", ANTHROPIC_USAGE, at="2026-12-19T18:04:11Z"
    )

    assert {"cache_creation_1h_tokens", "aggregate"} & set(record) == set()


def test_call_record_marks_a_sum_of_several_calls_when_asked():
    """``aggregate=True`` says the record sums several requests."""
    record = cost.call_record(
        "session-1",
        "claude-haiku-5-5",
        ANTHROPIC_USAGE,
        at="2026-12-19T18:04:11Z",
        aggregate=True,
    )

    assert record["aggregate"] is True


@pytest.mark.parametrize(
    "cache_creation",
    [
        {"ephemeral_1h_input_tokens": 121},
        {"ephemeral_1h_input_tokens": -1},
        {"ephemeral_1h_input_tokens": 1.5},
        "not a mapping",
    ],
)
def test_call_record_refuses_an_impossible_one_hour_count(cache_creation):
    """More one-hour writes than writes, a negative or fractional count, or junk."""
    with pytest.raises(ValueError):
        cost.call_record(
            "turn-1",
            "claude-fable-5-2",
            dict(ANTHROPIC_USAGE, cache_creation=cache_creation),
        )
