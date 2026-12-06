# Demo V2 agent sessions

## Authentication check (recorded 2026-12-06, before any agent work)

`claude auth status` reported: logged in, `authMethod: claude.ai`, `apiProvider: firstParty`,
`subscriptionType: pro`. No `ANTHROPIC_*` variable, no `apiKeyHelper` and no other provider
setting was present. `backend/demo_v2/agent_sessions.py` checks this again before every loop and
refuses to start if any API key or provider variable appears, so it cannot fall back to separately
billed API use. Claude Code `2.1.337`.

## How the sessions are run

Each pending task is a bundle written by `python -m backend.precomputed next` outside the
repository (`~/eiq-bundles/v2/`). For each bundle, one fresh, non-interactive Claude Code session
(`claude -p`) is started inside the bundle folder with a fixed prompt ("Read INSTRUCTIONS.md in
this folder and follow it exactly...") and `--permission-mode acceptEdits`: file edits inside the
bundle folder are accepted without a prompt (non-interactive mode cannot show prompts); the
bundle's own settings deny Bash, WebFetch and WebSearch. Sessions run strictly one at a time.

This differs from the documented M4d procedure in one way: the operator did not open each bundle
in an interactive session by hand; the sessions were started by the coding session that built
demo V2. They are still separate, fresh Claude Code sessions on the same subscription login, with
no access to this session's context. Every answer is validated by the unchanged orchestrator,
stored write-once, and replayed. `sessions.jsonl` lists each session (bundle, session ID, model,
turns, seconds). Its `notional_cost_usd_not_billed` field is Claude Code's own usage estimate; it
is not a charge: the login is a Pro subscription and no API key is used.

## Commands

```powershell
.\.venv\Scripts\python.exe -m backend.demo_v2.agent_sessions --run RUN-ID --pack demo\v2\evidence\RUN-ID-....json
.\.venv\Scripts\python.exe -m backend.precomputed status --run RUN-ID --view all_observed --pack <pack> --store demo\v2\precomputed_outputs
.\.venv\Scripts\python.exe -m backend.precomputed replay --run RUN-ID --view all_observed --pack <pack> --store demo\v2\precomputed_outputs --result demo\v2\review\workflow_result.json
```

If a usage limit stops the loop, run the first command again later: stored outputs are kept and
only pending tasks get new sessions.

## Store version 1: failed (kept unchanged)

Store `demo/v2/precomputed_outputs/RUN-YGXW4TC32GOAXT2MD7KPHTXWNS/f4c7706f454a39c9-all_observed-v1`
holds two genuine detection sessions (2026-12-06 09:39 and 09:40 UTC, `claude-opus-5-5`). The
unchanged validator rejected both with `unsupported_number_format`: the answers used the number
word "one" ("in one visit", "one cluster"), which the instructions forbid. After the one allowed
correction the workflow stopped with status `failed`. Nothing in that store was edited or removed.

## Store version 2

A fresh store (`...-v2`) for the same pack. The only change is the operator prompt: from version 2
on it adds `NUMBER_RULE` (see `backend/demo_v2/agent_sessions.py`), which restates the existing
no-number-words rule with examples. It adds nothing about the evidence, the scenarios or the
expected answer. The instructions, schemas and validator are unchanged (their hashes are bound in
every stored output and checked by `verify`).

### Store version 2 result (stopped, incomplete)

Eight genuine sessions (09:42 to 09:57 UTC). Detection was **accepted** (five issues). All seven
journey answers that were judged (ISS-001 to ISS-003, each with its correction, and ISS-004) were
rejected with `invalid_output`. A read-only re-run of the validator's checks showed the same cause
every time: the top-level `claim_ids` (the claims behind the shared pattern) also listed claims
about contrast sessions, but the instructions require each of those claims to cite primary
evidence. `correction.json` names only the code, so the corrections repeated the mistake.

The loop was then stopped by Claude Code because the computer was low on memory (not by an error
or a usage limit). The ISS-004 correction and ISS-005 journey bundles were written but no session
was started for them. No usage limit was reported by any session.

### Store version 3 (prepared, not started)

`prompt_for(3)` adds `CLAIM_RULE`, restating that journey rule. To run it:

```powershell
.\.venv\Scripts\python.exe -m backend.demo_v2.agent_sessions --version 3 --run RUN-YGXW4TC32GOAXT2MD7KPHTXWNS --pack demo\v2\evidence\RUN-YGXW4TC32GOAXT2MD7KPHTXWNS-20261206T093749Z.json
```

### Store version 3 result (stopped by the usage limit)

Five genuine sessions. Detection accepted. ISS-001 journey rejected twice (`forbidden_content`: the
answers named the site's "Income statement" tab and wrote "not matched"; `income` and `matched` are
on the validator's restricted lists, which INSTRUCTIONS.md does not show). ISS-002 journey
rejected (`invalid_output`: `shared_pattern` over the schema's 500 characters). The ISS-002
correction session hit the Claude Pro 5-hour limit; the loop stopped itself.

### Store version 4 (approved by the user)

`prompt_for(4)` adds `STYLE_RULES`: the validator's full restricted vocabulary (a test keeps it in
step with the validator), the 500-character `shared_pattern` limit, primary-only support for the
shared pattern, citation of every factual claim, and schema compliance before detail. For a
correction bundle it also adds `correction_note()`: what a local reading of the rejected answer
against the same unchanged rules found. Detection runs again: store versions are separate and the
contracts do not carry outputs between them.
