# Changelog

All notable changes to marcus-toolkit are recorded here.
The format follows Keep a Changelog, and versions follow Semantic Versioning.

## [Unreleased]

### Changed
- CI's live check runs against the Marcus kernel release `v0.5.0` (kernel contract 2.21.0, tagged at `65ee6f1a`), moved from the commit `f536800d`, whose files are the same (`MARCUS_REF` in `.github/workflows/ci.yml`).

## [0.1.5] - 2026-12-27

Live-checked against Marcus `f536800d` (painted-porch/marcus `develop`, kernel contract 2.21.0), from which the kernel's 0.5.0 candidate is cut: 21 of 21 checks.
Use this release, or later, against any kernel from contract 2.0.0 on; what needs a newer one is asked for first and left out when the kernel does not have it.

### Added
- `validate_task_type_registrations` (`marcus_toolkit/seed.py`) checks the two declaration keys of Marcus kernel contract 2.7.0 (painted-porch/marcus#1115), `offered_to_roles` and `required_skills`, the way the kernel does: each, when present, must be a non-empty list of non-empty strings. A declaration the kernel would refuse is refused before the call.
- The live check (`marcus_toolkit/livecheck.py`) proves the role rule against a kernel that has it: a second project holds a card only majors may take and an ordinary card, a scripted minor is offered only the ordinary card, and a scripted major the other. The kernel is asked first with a declaration only a kernel that knows the rule refuses; an older kernel is named in the record and the step is not run.

- `BoardAgent.report(..., why=...)` and the Node helper's `report({..., why})` carry the agent's own reason for its work (kernel contract 2.3.0, painted-porch/marcus#1109; marcus-toolkit#17).
The kernel stores it as the `why` of the report's marker, so it is kept when the report names a `subject`.
It is sent trimmed and only when not blank, so a report without one is the call a kernel older than 2.3.0 already takes.
- `MarcusMCPClient.tool_arguments(name)` lists the argument names a tool takes, from the server's tool list, beside `tool_names()`; `None` when the server does not offer the tool or cannot be asked.
- The live check gives the probe's first report a reason and, when the kernel's `report_task_progress` takes `why`, checks the reason reads back as the `why` of the `position.start` marker.
An older kernel is named in the record and the check is not run, as for `report_cost`.
- `BoardAgent.decide(what, why)` and the Node helper's `decide({what, why})` send the reason as `log_decision`'s own `why` when the kernel takes it (kernel contract 2.4.0, painted-porch/marcus#1111).
The kernel stores it as given, so a what holding the word "because" stays whole; the sentence "what because why" is cut at its first "because".
Whether the kernel takes it is read from the tool list once per agent; a kernel older than 2.4.0 drops an argument it does not know, so it is sent the sentence, as is any kernel whose tool list cannot be read.
A blank reason now sends "DECISION: what." instead of "what because .".
- `McpHttpClient.toolArguments(name)` in Node, the same answer as the Python client's `tool_arguments`, and it never throws.
- The live check logs a decision whose what holds "because" and, when the kernel's `log_decision` takes `why`, checks the what and the why read back whole.

### Changed
- `BoardAgent`'s `role` and `skills` no longer say the kernel ignores them: from contract 2.7.0 a card type may declare which roles and skills may take it.
- CI's live check runs against Marcus `f536800d` (`MARCUS_REF` in `.github/workflows/ci.yml`), moved from `v0.4.3`. It moves to the kernel's `v0.5.0` tag once the kernel is tagged.
- Before that, CI's live check ran against the Marcus kernel release `v0.4.3` (kernel contract 2.6.0, tagged at `ade08860`), moved from the commit `e42e5263` it was pinned to before the kernel was tagged (`MARCUS_REF` in `.github/workflows/ci.yml`). The README said `v0.4.2` throughout 0.1.3 and 0.1.4; it now names `v0.4.3`.
The live check exercises `report_cost` against it.

## [0.1.4] - 2026-12-20

Live-checked against Marcus `e42e5263` (painted-porch/marcus `develop`, kernel contract 2.6.0), from which the kernel's next 0.4.3 candidate is cut: 15 of 15 checks.
A record built by `call_record` with one-hour cache writes was also sent to that kernel and read back from its ledger: accepted, stored, and priced at $15.3975, Claude Code's own figure for the same session to the cent (`~/marcus-experiments/toolkit-0.1.4/probe_one_hour.py`).
Use this release, or later, against any kernel from contract 2.0.0 on; the two new record fields need contract 2.6.0 (Marcus 0.4.3) and are sent only when they carry something.

### Added
- `call_record` passes on the one-hour cache writes (kernel contract 2.6.0, painted-porch/marcus #1131).
One-hour writes cost twice the input price, and Marcus priced every write at the five-minute rate, 1.25 times, until #1131, so a session that cached for an hour came out low (one Fable 5.2 session at $13.60 that Claude Code put at $15.40).
The count is read from the vendor's `cache_creation.ephemeral_1h_input_tokens` (Anthropic), or from `cache_creation_1h_tokens`; a count that is not a non-negative whole number, or is more than the writes it is part of, is refused.
- `call_record(..., aggregate=True)` marks a record that sums several model requests, such as a session's totals, so Marcus does not apply a price that depends on one request's prompt length (Claude Haiku 5.5 costs five times as much for a prompt over 100,000 tokens).
- Both fields appear in the record only when they say something, so a record that needs neither is one a 2.5 kernel still takes.

### Changed
- CI's live check runs against Marcus `e42e5263` (`MARCUS_REF` in `.github/workflows/ci.yml`), moved from `21934dba`; it moves to the kernel's `v0.4.3` tag once the kernel is tagged.

## [0.1.3] - 2026-12-19

Live-checked against Marcus `21934dba` (painted-porch/marcus `develop`, kernel contract 2.5.1), from which the kernel's 0.4.3 candidate is cut: 15 of 15 checks, including the two that read reported calls back from the kernel's ledger.
Use this release, or later, against any kernel from contract 2.0.0 on (Marcus 0.4.0 and later); `report_cost` needs contract 2.5.0 (Marcus 0.4.3) and answers `tool_not_offered` on an older kernel.

### Added
- `marcus_toolkit.cost`: hand Marcus the model calls an agent made, with or without a card, through the kernel's `report_cost` tool (kernel contract 2.5.0, painted-porch/marcus #1116; this is painted-porch/marcus #1119).
`call_record(seq, model, usage)` builds one call from the usage block a vendor returns, writing the kernel's field names (`cache_read_tokens`, `cache_creation_tokens`).
It refuses a usage block that lacks the input or the output count, or carries a count that is not a non-negative whole number, so a missing count is never recorded as zero; an absent or null cache count is zero.
`report_cost(client, agent_id, calls, task_id=None, controller=False)` sends them for a caller that is not an agent, such as a launcher.
`BoardAgent.cost(calls, about_task=False, task_id=None, controller=False)` sends them for an agent, registering first; `node/board.js` gains the same `cost`.
- `MarcusMCPClient.tool_names()` lists the tools a server offers.
A kernel older than contract 2.5.0 does not have `report_cost`; the Python functions then return a refusal with `error_code: "tool_not_offered"` that says which contract version is needed, instead of an unexplained missing reply.
- The live check exercises `report_cost` when the kernel under test offers it, and reads both reported calls back from the kernel's ledger.
CI's pinned kernel release, `v0.4.2`, is older than the tool, so in CI the step is not run and the run's record says so, until the pin moves to a release that has it.

### Changed
- CI's live check runs against the Marcus kernel release `v0.4.0` (kernel contract 2.2.1, tagged at `2c7797b0`), moved from the commit `4923069c` (`MARCUS_REF` in `.github/workflows/ci.yml`).
The kernel's release checklist moves this pin to each new kernel tag (painted-porch/marcus `docs/program/RELEASE-CHECKLIST.md`, step 6).
- CI's live check runs against the Marcus kernel release `v0.4.1` (kernel contract 2.2.3, tagged at `5f92c487`), moved from `v0.4.0` (`MARCUS_REF` in `.github/workflows/ci.yml`).
Both contract versions since `v0.4.0` are wording-only, so nothing in the toolkit changes.
- CI's live check runs against the Marcus kernel release `v0.4.2` (kernel contract 2.2.4, tagged at `d9adddd7`), moved from `v0.4.1` (`MARCUS_REF` in `.github/workflows/ci.yml`).
Contract 2.2.4 is a PATCH that changes no tool, argument or reply, so nothing in the toolkit changes.
- CI's live check runs against Marcus `21934dba` (`MARCUS_REF` in `.github/workflows/ci.yml`), moved from `v0.4.2`, so the `report_cost` step runs in CI.
It moves to the kernel's `v0.4.3` tag once the kernel is tagged.

## [0.1.2] - 2026-12-06

Live-checked against Marcus `4923069c` (painted-porch/marcus `develop`, kernel contract 2.2.0), the first kernel release's candidate.
Use this release, or later, against any kernel from contract 2.0.0 on (Marcus 0.4.0 and later).

### Fixed
- Every call that writes or reads one project's board names that project, as kernel contract 2.0.0 requires (painted-porch/marcus #1014; #6).
A 2.0.0 kernel refuses a `create_tasks` call that names no project (`error_code: "project_required"`), and its `get_project_status` answers for the caller's project.
`seed` and the pull-loop `agent` name the project on `create_tasks` and `get_project_status`; `tending` names it when it promotes a candidate through `create_tasks`; `node/board.js` does the same.
With 0.1.1, a deliberation layer on a 2.0.0 kernel never promoted a candidate: the war game's zero-spend rehearsal (`painted-porch/no-hand-on-the-table`, `plumbing/rehearsal.py`) failed its three promotion checks against the kernel release candidate and passed with this release.

### Changed
- CI's live check runs against Marcus `4923069c` (`MARCUS_REF` in `.github/workflows/ci.yml`), moved from `b33dad5f`.
It moves to the kernel's release tag once the kernel is tagged.

## [0.1.1] - 2026-11-18

### Added
- `seed` carries the typed-chain fields Marcus accepts since `b33dad5f` (ADR-0013 K2, the MCP-only write path, painted-porch/marcus #911): a spec may name its `task_type`, `inputs` and final `id`, `depends_on` may name a task by that id, and `seed_project(task_type_registrations=...)` sends the project's K2 task-type declaration in the same `create_project` call.
The kernel's rules for all of it (id charset and distinctness, a mapping for inputs, `injected_checks` only with `checks_injectable`) are applied before the call by `validate_specs` and the new `validate_task_type_registrations`.
The live check seeds its second card typed `echo` with an id and inputs, declares the type, and checks that the card comes back under that id, type and inputs and that the project record carries the declaration; CI's `MARCUS_REF` moves to `b33dad5f`.
- The first cut of the toolbox, lifted from the Minecraft plumbing (`painted-porch/marcus-minecraft`, `plumbing/`) and the Marcus experiment runners, with the defects their runs found fixed once (painted-porch/marcus #914).
`client` (the MCP-over-HTTP client, with `call()` raising when a reply cannot be read), `pricing` (one price table), `usage` (usage rows in pi's transcript layout and in a one-row-per-call layout any runtime can write), `watchdog` (the stop line re-read on every poll), `sampler` (the board read from outside, applying the drain verdict's rule), `integrity` (tree and committed-tree hashes, the version record), `server` (a server under test with every model-provider key stripped, the model off with an empty key, a port-held refusal, a readiness probe and an owner check), `seed` (`create_project(options.tasks)` with the known traps refused before the call), `record` (the run record), `measure` (pulls, the idle-poll ratio, the frontier series, board counts from a copy), `agent` (a pull-loop shell in Python), and `livecheck` (the toolbox's own live check against a real Marcus checkout).
- The deliberation layer, lifted from the Minecraft plumbing: `candidates` (the rules: two supporters with a majority promote, three declines evaporate, observers wait a veto window, a settling window for late objections), `views` (a decline needs an opportunity), `tending` (one pass over the board: promotion through `create_tasks` with the crew's words and a lineage line, closes on the candidate's own subject, a promoted task's status posted as it changes, proposals and corroborated observations turned into candidates, one event per change), `funnel` (the candidate funnel from the record), `gate` (the three-link PROVEN/PARTIAL/FAILED/NOT PROVEN check), and `tender` (the controller process, which can post candidates from a script in place of a planning model).
`node/candidates.js` reads candidates for an agent's bundle with the same marks.
The server config now switches the kernel's context feature on, because opinions and decisions are refused without it; and both clients register before any write, because the kernel records an opinion against the agent's registered project and refuses one from an agent it has not seen.
Proven live by the wargame's deliberation rehearsal on 2026-11-11: both chains PROVEN, one candidate per side ratified and worked to a closed task, two per side evaporated by declines, zero model calls.
- `node/`: the same client in Node, `mcp-http.js` and `board.js`, lifted from marcus-minecraft's `src/marcus/` and reduced to what a runtime without a game body needs.
- The admission rule is configurable, and its default is the rule as shipped (painted-porch/marcus-toolkit #4).
`decide()` takes `margin`, how far supporters must exceed contrary evidence, and `abstain_against`, whether a `NO EVIDENCE:` answer counts as contrary evidence for a promotion; `tend_candidates` and `Tender` pass both through, and `python -m marcus_toolkit.tender` gains `--margin`, `--abstain-against` and `--policy-e` (shorthand for `--margin 2 --abstain-against`, after Policy E in `guruswami-ai/flockinator`).
`--abstain-against` is a separate question from the existing `--no-evidence-neutral`: the first decides whether an abstention is contrary evidence for opening a card, the second whether it is a decline toward the card evaporating.
Raising the margin or counting silence can only ever refuse a candidate the defaults admitted, never admit one they refused; that subset property is swept over 5,832 vote shapes rather than asserted on a handful.
Closing a hole in it changed one default: the observation route now waits out the settling window instead of skipping it, which moves 90 of those 5,832 verdicts, every one with `settling_seconds` above zero and none of the 1,944 at `settling_seconds=0`, the CLI default and what every measured run used.
Why it exists: in a wargame study on this toolbox a planted false report became a card five times across four battles, each time on two supporters, no objectors and two or three abstentions, so the answer that would have stopped it was on the board and the arithmetic discarded it (`painted-porch/no-hand-on-the-table`, `RESULTS.md`).
- Publishing: a `publish.yml` workflow builds the package and publishes it to PyPI by trusted publishing when a `v*` tag is pushed; `pyproject.toml` gains classifiers and project URLs. (#pypi)
