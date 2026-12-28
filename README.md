# marcus-toolkit

The run-side toolbox that Marcus extensions share.

## What this is, briefly

[Marcus](https://github.com/painted-porch/marcus) coordinates AI agents through a shared task board: agents pull work from the board over MCP (the Model Context Protocol, the wire protocol for Marcus's tools), do it, and report back with evidence.
An *extension* is a separate program that seeds a board and runs agents against it for one purpose: verifying citations, verifying a numerical report, coordinating Minecraft agents, refereeing a wargame.

Every extension needs the same scaffolding around a run, and every extension so far rebuilt it.
This package is that scaffolding, built once (the inventory and the reasoning are in painted-porch/marcus issue #914):

| Module | What it does |
| --- | --- |
| `marcus_toolkit.server` | a **server under test**: a private Marcus started for one run with every model-provider key stripped from its environment and the model switched off with an empty key, so the run can spend nothing by construction; refuses a port someone else holds and proves the port's owner is this run's server |
| `marcus_toolkit.seed` | seeds a project with exactly the tasks named, through `create_project(options.tasks)`, each card with its `task_type`, `inputs` and `id` where given, plus the project's task-type declaration (`task_type_registrations`, ADR-0013 K2), and refuses before the call what the board would mis-handle: an unknown spec key, a `build`-family label, a dependency naming no task, a bad id, a malformed declaration, a project name containing "test" |
| `marcus_toolkit.watchdog` | stops a run the moment its spend reaches the approved line; the line is re-read on every poll when it comes from a file |
| `marcus_toolkit.pricing`, `marcus_toolkit.usage` | one price table; usage rows read from pi's transcripts or from `<state>/<agent>/usage.jsonl`, one row per model call, which any runtime can write |
| `marcus_toolkit.sampler` | reads the board from outside every few seconds and applies the drain verdict's claimability rule, so frontier width has a time series |
| `marcus_toolkit.integrity` | hashes the files that execute, hashes the same files as committed, records a checkout's version |
| `marcus_toolkit.record` | the run record: `runs/<stamp>/`, `run-config.txt`, JSONL streams, copies |
| `marcus_toolkit.measure` | pulls and the idle-poll ratio, the kernel's frontier series, the sampler's series, board counts from a copy of `kanban.db` |
| `marcus_toolkit.client`, `marcus_toolkit.agent` | the MCP client and a pull-loop agent shell in Python; `BoardAgent.report(..., why=...)` puts the agent's reason for its work on the board as the `why` of the report's marker (kernel contract 2.3.0), `BoardAgent.decide(what, why)` sends a decision's reason as its own `why` when the kernel takes it (contract 2.4.0), and `MarcusMCPClient.tool_arguments` says whether a tool takes an argument, so a caller can tell an older kernel |
| `marcus_toolkit.cost` | hand Marcus the model calls an agent made, with or without a card: `call_record` builds one call from a vendor's usage block, `report_cost` sends them for a launcher, and `BoardAgent.cost` sends them for an agent (kernel contract 2.5.0) |
| `node/` | the same client in Node: `mcp-http.js` and `board.js`, whose `report({..., why})` and `decide({what, why})` carry the reason the same way, and whose `McpHttpClient.toolArguments` tells an older kernel as the Python client does |
| `marcus_toolkit.livecheck` | the toolbox's own live check against a real Marcus checkout |

Nothing in this package imports Marcus's own code.
It talks to a server over MCP and reads the files a run leaves behind, which is all an extension may do (`docs/architecture/extension-contract.md` in the Marcus repository).

## Install

```bash
pip install -e .            # from a checkout
pip install -e ".[dev]"     # with the test and lint tools
```

For the Node client, import `node/board.js` and `node/mcp-http.js` directly; they have no dependencies.

## The live check

```bash
python -m marcus_toolkit.livecheck --checkout ~/dev/marcus --out livecheck-runs
```

Starts a server under test from that checkout, seeds two tasks (the second depending on the first, typed `echo` with its own id and inputs, and declared on the project record), runs one scripted agent through register, pull, report, pull, report, drain, reads the board from outside before and after, and writes `livecheck-runs/<stamp>/VERDICT.json`.
It passes only when every card closed, the agent heard the drain, every reply was read back, and the server log carries no model-provider host.
When the server offers `report_cost` (kernel contract 2.5.0), the agent also reports two model calls, one before it holds a card and one on the card it holds, and the check reads both back from the kernel's ledger.
Against an older kernel that step is not run, and the run's record says so.
CI runs it against the Marcus commit pinned in `.github/workflows/ci.yml`.

## Where it came from

The Minecraft harness's plumbing (`painted-porch/marcus-minecraft`, `plumbing/`), the Marcus experiment runners (`dev-tools/experiments/runners/marcus_client.py`), and the AI-citation verifier's free rehearsal.
The defects those runs found are fixed here once: a stop line read only at process start, a placeholder key that fired one real call on startup, a task spec whose extra key broke every promotion, a blocked task counted as claimable.

## Versioning

Each release states the Marcus commit it was live-checked against.
CI's live check runs against the Marcus kernel release `v0.5.0` (kernel contract 2.21.0).
The toolbox depends on Marcus's MCP tool names and reply shapes, not on its code; when those change, this package gets a release, not a patch to the kernel.
