# Evidence access (M4b)

A read-only layer over one built evidence pack (`evidence_pack.md`). It answers three kinds of question and nothing else.

Code: `backend/analysis/access.py` (`EvidenceAccess`). Tests: `tests/test_analysis_access.py`.

**What it is not, yet:**
- It is not an MCP server.
- It is not an agent sandbox.
- No agent uses it.

It is the plain Python code a future tool server would call. Its checks protect the data it hands out; they do not stop a program that can read files directly.

## 1. Service boundary

- **One pack, one run.** `EvidenceAccess(pack)` takes an `EvidencePack` that is already built and validated.
- **It refuses a bad pack.** Before using one, it recomputes `pack_sha256` and checks that each of the three views appears exactly once, and that every session in a view has a quality row and a severity row. A tampered or incomplete pack is refused.
- **Its hash is readable.** The read-only property `pack_sha256` gives the hash of the pack it holds, so a caller can check that a request names the same pack.
- **Nothing is opened.** No database, file, URL or outside service.
- **Import boundary.** `access.py` imports only the pack models, the tracking field types and `backend/analysis/hashing.py`, which holds `pack_hash` and uses only the standard library. It does not import the pack builder or the database reader, **even indirectly**. A test imports it in a fresh interpreter and checks that none of these are loaded: `sqlite3`, `sqlalchemy`, `backend.analysis.reader`, `backend.analysis.pack`, `backend.database`, `backend.config`, `backend.simulation`, `backend.evaluation`, `claude_agent_sdk`, `mcp`. (`pack_hash` can still be imported from `backend.analysis.pack` too; it is the same function.)
- **Nothing is changed.**
  - The service keeps a private deep copy of the pack.
  - Every response is a fresh copy, so changing a response cannot reach the pack or the service.
  - Changing the caller's own pack after loading has no effect on the service.
- **Strict requests.**
  - Requests are Pydantic models with `extra="forbid"` and strict types. A plain dictionary with the same fields is also accepted.
  - Unknown fields, wrong types, and out-of-range values are refused.
  - Every request names its `run_id`. A request for any other run is refused.
- **Fails closed.** Every refusal raises `AccessError` with a fixed code: `invalid_request`, `wrong_run`, `unknown_cluster`, `unknown_metric`, `unknown_session`, `invalid_offset` or `invalid_pack`.
- **Deterministic.** The same pack and request always give the same response.

## 2. The three capabilities

These carry the names of the planned agent tools in `agent_specifications.md` section 8.2. The other four planned tools are not built.

### `get_signal_clusters`

| | |
|---|---|
| Request | `run_id`, `view`, and optionally `cluster_id`, `rule_id` (S01-S12) and `page_id` (a page code or `multiple`); `offset`, `limit` (1-100, default 20) |
| Response | `run_id`, `view`, the matching clusters exactly as stored (hit and not-assessable counts, sessions by severity, results), each cluster's evidence IDs, and `page` |
| Rules | Nothing is recalculated. Severity is never recomputed. `component` stays `unknown` unless the pack holds an approved component. An unknown `cluster_id` is refused; filters that match nothing give an empty list. |

### `get_metric`

| | |
|---|---|
| Request | `run_id`, `view`, `metric_id` |
| Response | `run_id`, `view`, and the metric exactly as stored: definition, population, status, count, numerator, denominator, value, distribution, breakdown, eligible and excluded sessions, unknown sessions, `lower_bound`, `small_sample`, `direct_symptom`, evidence IDs |
| Rules | An `unknown` or `not_observed` metric stays exactly that. An unknown `metric_id` is refused. |

### `get_session_timeline`

| | |
|---|---|
| Request | `run_id`, `view`, `session_id`, `offset`, `limit` (1-100, default 50) |
| Response | `run_id`, `view`, `session_id`, `complete: false`, `completeness: "selected_evidence_only"`, a fixed `limitation`, `stored_event_count`, the records in sequence order, and `page` |
| Rules | A session that is not in the selected view is refused. A session in the view with no cited evidence gives an empty list, with the same limitation. |

**Pages:** `page` holds `total`, `offset`, `limit`, `returned` and `next_offset`. `next_offset` is null on the last page. An `offset` past the end is refused.

### `session_facts` (trusted code only, not an agent tool)

| | |
|---|---|
| Call | `session_facts(run_id, view)` |
| Returns | Every session in the view, sorted by session ID, with exactly four stored fields: `session_id`, `quality` (from the quality section), `severity` and `severity_status` (from the view's per-session severity) |
| Rules | A different or malformed `run_id`, or an unknown view, is refused. Nothing is derived or added: no events, signal types, devices or end reasons. |

This method is for the planned orchestrator, to choose which sessions an agent is given. **It must never be offered to an agent:** an agent sees only the tools in section 2.

## 3. Evidence isolation between views

All three views share one evidence list. To stop one view's evidence leaking into another, every request:

1. resolves the selected view;
2. builds the set of evidence IDs that this view's own metrics and clusters cite;
3. returns only records in that set.

A record is never returned just because its ID exists somewhere in the pack. For example:
- `state_loss` and `viewport_cover` records are in the shared list for `all_observed`, but never come back from `without_direct_symptoms`.
- An incomplete session's records are never returned from `valid_only`, where that session is not part of the view.

## 4. Why session timelines are partial

The pack holds only events that some metric or signal result cites (`evidence_pack.md`). It does not hold the full click stream, and this layer does not add it. So a timeline:
- shows **selected evidence events**, not the session's complete history;
- is **always** marked `complete: false`;
- reports `stored_event_count` (from the pack's quality section), so the gap is visible;
- cannot show that an event did not happen. Its absence here proves nothing.

## 5. Never returned

- Seeds or seed fingerprints, pair IDs, persona or scenario details, roles, run order.
- Friction codes, planted conditions, hidden family identifiers.
- True outcomes or any answer-key field.
- Another run's data.
- File paths, SQL, database connections, or unrestricted raw event collections.

The pack contains none of these, and the tests scan every response for such field names.

## 6. Limits

- **Not enforced on agents.** This is not yet a tool server, and nothing yet confines agents to it (milestone M5).
- **Only three of the seven planned tools.** `get_similar_sessions`, `get_exposure_comparison`, `get_component_observations` and `get_validated_finding` are not built.
- **Evidence properties come from the pack.** Records repeat the event-type fields stored in the pack, such as `cause_event_id` and click coordinates. No other fields are added.
- **No caching.** Each `EvidenceAccess` holds one pack in memory. There is no persistence.
