# Precomputed Agent Outputs (M4d)

This educational demo makes no live model calls: no API key, no API billing, no SDK, no MCP. The
four agent outputs are written beforehand by an operator in interactive Claude Code sessions,
stored locally, and then replayed through the unchanged M4c workflow (`backend/orchestration`).

Code: `backend/precomputed/`. Tests: `tests/test_precomputed_*.py`.

## What is honest about it

- A replay is **not** a live run. Results carry the `precomputed_outputs` limitation and the cost
  source `not_metered`: every amount is null, never zero.
- The sessions count against the operator's Claude subscription. This program cannot see or
  measure that usage.
- Passing validation checks structure and references, not reasoning. Stored outputs are marked
  `independently_verified: false`. A person reviews every result, and recommendations always
  stay `proposed`. Nothing here can approve or deploy anything.

## The loop

```text
python -m backend.precomputed next   --run RUN-ID --view all_observed
# open each bundle folder printed, in a fresh interactive `claude` session, and ask it to
# follow INSTRUCTIONS.md. It writes output.json (and optionally requests.json first).
python -m backend.precomputed fetch  <bundle>            # only if the session wrote requests.json
python -m backend.precomputed ingest <bundle> --model <model ID from /status>
# ...repeat for every new bundle that ingest prints...
python -m backend.precomputed status --run RUN-ID --view all_observed
python -m backend.precomputed verify --run RUN-ID --view all_observed
python -m backend.precomputed replay --run RUN-ID --view all_observed --result <file outside the store>
```

- `next` runs one not-metered workflow pass. Stored outputs are returned and validated as usual.
  For each output that does not exist yet, the agent reports **pending** (never retried, never
  corrected, not a failure), and a bundle is written.
- Order is automatic: Agent 1 first; then, per admitted issue, Agents 2, 3 and 4. A later task
  exists only after the earlier output passed validation.
- `ingest` stores `output.json` (write-once) and runs `next` again. If the workflow rejects it, a
  correction bundle is written with `rejected_output.json` and `correction.json` (the codes).
  One correction only; if it fails too, the issue shows a gap. To retry, use a new `--version`.
- `replay` runs the same workflow over the complete store and writes nothing to it.

Without `--pack FILE`, the evidence pack is rebuilt read-only from the local database.

Exit codes: `0` done, `1` refused input, `2` incomplete (still pending), `3` integrity failure,
`4` the workflow failed or was aborted.

## Evidence

Every evidence call goes through the role-restricted `EvidenceTools` facade, with its limit of
**40 calls per agent invocation** (each normal or correction call gets its own facade).

1. Fixed fetch: detection gets every cluster page; journey gets every timeline page of its task
   sessions; root cause gets every timeline page of its journeys' sessions; recommendation gets
   none.
2. Optional requests, written once by the session to `requests.json` and checked as a whole
   before any call: only `get_metric` (all roles) and `get_session_timeline` (not
   recommendation; journey and root cause only within their task sessions). A malformed,
   duplicate, disallowed, out-of-scope, unknown or over-limit request refuses the whole file and
   nothing is written. Fixed and requested calls share the 40.
3. Once accepted, the request list is fixed: a different list is refused. Replay reissues exactly
   those calls, in that order, and checks the evidence hash. It never asks for new evidence.

References in an output are accepted only if they were served in that call (M4c's
`unserved_reference` check). Detection's fixed fetch leaves 39 calls, so detection can fetch at
most 39 of a view's 41 metrics in one call.

## Store and integrity

Default store: `demo/precomputed_outputs/<run>/<pack16>-<view>-v<N>/`. It is not ignored by Git,
but **nothing is committed** by this code; whether to commit any generated outputs is decided
after inspecting them.

The store is **not portable on its own**: replay rebuilds the evidence pack from the local
database, which Git ignores, and the full pack hash binds every stored output.

Each task key is the SHA-256 of a canonical preimage: role, agent ID, run, full pack hash, view,
task, correction codes, instruction hash, output-schema hash and evidence-rules version. A stored
output can never be reused for a different run, pack, view, role, instruction version, schema or
correction. Four other hashes are kept apart from it: the evidence hash (what was served), the
output hash, each record file's hash, and the manifest's hash of its file list.

Records are write-once. The manifest is regenerated after every write; `verify` and every
command check it first. A mismatch of identity, requests or evidence during a run is a distinct
**integrity** failure: no new call starts, the result is `failed`, validated partial results are
kept, and the command exits `3`. It is never reported as an ordinary agent failure.

These hashes detect accidents, corruption and stale files. They do not stop someone on this
machine from rewriting files and hashes together: the operator and the machine are part of the
trust boundary.

## Bundles and session settings

Bundles are written outside the repository (default `~/eiq-bundles`; a folder inside the
repository is refused). They hold only the task, facade-served responses, the output schema and
fixed text, contain no local paths, and are scanned for hidden simulation field names and
catalogue identifiers before anything is written.

Each bundle has `.claude/settings.json`: Bash, WebFetch and WebSearch are denied; reading is
allowed in the bundle folder, writing only to `output.json` and `requests.json`. These are
Claude Code permission settings that reduce accidental access.
**They are not a security sandbox.** Decline any prompt to read or write elsewhere, and use one
fresh session per bundle.

Optional: start sessions with a separate `CLAUDE_CONFIG_DIR` so your own global settings and
memory are not loaded. That needs its own sign-in, so it is never required.
