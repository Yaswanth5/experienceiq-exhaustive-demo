# 4. Database Design

This page separates what is **built** (created by a migration today) from what is **planned**. A planned table does not exist yet.

## 4.1 Three databases

| File | Contains | Status | Who opens it |
|---|---|---|---|
| `data/experienceiq.sqlite` | Runs, sessions, events, rejections | **Built.** Migrations `0001` to `0003` in `backend/database/migrations/versions/` | API and event intake today; workers and evaluator later |
| `data/answer_key.sqlite` | Planted faults and true results | **Schema built, no file yet.** Migration `0001_answer_key.py` in `backend/evaluation/migrations/versions/`. No answer-key file has been created. | Simulator and comparison service; evaluator reads only |
| `data/evaluation.sqlite` | Scores | **Planned** | Evaluator writes; API reads |

**Intended restriction, not yet enforced:** the API and the analysis worker should never receive the answer-key path, and only comparison summaries should enter the main database. The analysis worker and the runtime isolation that would enforce this do not exist yet.

## 4.2 Relationships

**Built today:**

```mermaid
erDiagram
  RUN ||--o{ RUN_TOKEN : has
  RUN ||--o{ ISSUED_SESSION : issues
  SESSION ||--o{ EVENT : records
```

`session.run_id` names a run but is not a foreign key. The `session` table (migration `0001`) is older than the `run` table (migration `0003`). `rejected_event` and `rejection_count` hold run and session IDs without foreign keys, because a rejected event may name a run or session that does not exist.

**Planned:**

```mermaid
erDiagram
  SESSION ||--o{ SIGNAL : has
  RUN ||--o{ METRIC : calculates
  RUN ||--o{ ISSUE : finds
  ISSUE ||--o{ ISSUE_SIGNAL : groups
  SIGNAL ||--o{ ISSUE_SIGNAL : belongs
  ISSUE ||--o{ JOURNEY : has
  SESSION ||--o{ JOURNEY : explained_by
  ISSUE ||--o{ HYPOTHESIS : has
  EVIDENCE ||--o{ CLAIM_EVIDENCE : supports
  CLAIM ||--o{ CLAIM_EVIDENCE : cites
  ISSUE ||--o{ CLAIM : makes
  HYPOTHESIS ||--o{ COMPARISON : tested_by
  HYPOTHESIS ||--o{ HYPOTHESIS_EVENT : changes
  ISSUE ||--o{ RECOMMENDATION : leads_to
  RECOMMENDATION ||--o{ APPROVAL_EVENT : history
  RUN ||--o{ AGENT_CALL : makes
```

## 4.3 Main database tables

Times are UTC, stored as text. JSON is stored as text and checked by Pydantic.

### Built (migrations `0001` to `0003`)

| Table | Columns | Keys and rules |
|---|---|---|
| `session` | `session_id`, `run_id`, `data_class`, `first_received_at`, `duplicate_count`, `last_activity_at`, `timed_out_at` | Primary key `session_id`. Index `ix_session_run_id` on `run_id`. `data_class` must be `simulated`. `last_activity_at` and `timed_out_at` were added in `0003` and may be empty. No device, persona, scenario, family, goal, pair, seed or run position. |
| `event` | `ingest_id`, `event_id`, `session_id`, `seq`, `type`, `schema_version`, `source`, `mono_ms`, `occurred_at`, `received_at`, `request_id`, `page_id`, `page_load_id`, `element_id`, `device`, `viewport_json`, `payload_json`, `content_sha256` | Primary key `ingest_id` (auto-increment). `event_id` is unique. `session_id` + `seq` is unique. `session_id` is a foreign key to `session`. `seq` is 1 or more. `mono_ms` is 0 or more. `device` must be `desktop` or `mobile`. `element_id` may be empty. |
| `rejected_event` | `id`, `run_id`, `session_id`, `reason_code`, `sequence_error`, `safe_detail`, `event_id`, `seq`, `request_id`, `received_at` | Primary key `id`. `sequence_error` is 0 or 1. `event_id` and `seq` may be empty. No raw rejected content. |
| `rejection_count` | `session_id`, `run_id`, `reason_code`, `count`, `sequence_error_count` | Rejections added up per session, run and reason. Primary key is all three of `session_id`, `run_id` and `reason_code`. `count` is 1 or more. `sequence_error_count` is between 0 and `count`. |
| `run` | `run_id`, `data_class`, `created_at` | Primary key `run_id`. `data_class` must be `simulated`. No seed, plan version or purpose: these could help reveal the answer key. |
| `run_token` | `token_sha256`, `run_id`, `created_at`, `expires_at` | Meant to store only the SHA-256 hash of a token, never the token. The application hashes the token before saving it. The database only checks the format: primary key `token_sha256` must be 64 lower-case hex characters. That stops a plain token being saved by mistake, but a format check alone cannot prove a value is a hash. `run_id` is a foreign key to `run`. `expires_at` must be later than `created_at`. |
| `issued_session` | `session_id`, `run_id`, `created_at` | The session IDs issued for a run. Primary key `session_id`. `run_id` is a foreign key to `run`. |

**Where device is stored today:** on every `event` row. The `session` table has no device column.

### Planned (not built)

None of these tables exist. Each needs its own reviewed migration.

| Table | Planned fields | Planned rule |
|---|---|---|
| `run` (extra columns) | `name`, `state`, `config_hash`, `code_version` | Still no seed, plan version or purpose |
| `session` (extra columns) | `device`, `quality`, `observed_outcome` | `quality` and `observed_outcome` are not approved agent inputs. Whether agents may ever see them is not decided. |
| `signal` | `signal_id`, `session_id`, `rule_id`, `rule_version`, `severity`, `event_ids_json` | Can be rebuilt from events |
| `metric` | `metric_id`, `run_id`, `name`, `version`, `filters_json`, `value`, `n`, `ci_low`, `ci_high` | Count is required |
| `issue` | `issue_id`, `run_id`, `title`, `family_id`, `component`, `severity`, `status` | Frozen with run. `family_id` is for internal use only: see the rule on family fields below. |
| `issue_signal` | `issue_id` + `signal_id` | Two-field primary key |
| `journey` | `journey_id`, `issue_id`, `session_id`, `summary`, `steps_json`, `breakpoint_event_id` | Same run as issue |
| `hypothesis` | `hypothesis_id`, `issue_id`, `rank`, `cause_category`, `component`, `statement`, `initial_status`, `confidence`, `would_disprove` | Frozen; an agent cannot write `verified` |
| `hypothesis_event` | `event_id`, `hypothesis_id`, `from_status`, `to_status`, `comparison_id`, `actor_id`, `reason`, `created_at` | Add-only status history |
| `claim` | `claim_id`, `issue_id`, `call_id`, `owner_type`, `owner_id`, `text` | Issue may be empty only for dismissed clusters |
| `evidence` | `evidence_id`, `run_id`, `kind`, `source_ids_json`, `content_json`, `content_sha256`, `created_at` | Add-only |
| `claim_evidence` | `claim_id` + `evidence_id`, `role` | Supports, opposes, or context |
| `comparison` | `comparison_id`, `hypothesis_id`, `requested_by`, `state`, `plan_json`, `result_json` | Plan fixed before run |
| `recommendation` | `recommendation_id` + `version`, `issue_id`, `hypothesis_id`, `created_by`, `status`, `title`, `body_json`, `score` | Edit creates a version |
| `approval_event` | `approval_event_id`, `recommendation_id`, `version`, `from_state`, `to_state`, `actor_id`, `reason`, `created_at` | Add-only |
| `agent_call` | `call_id`, `run_id`, `issue_id`, `agent`, `attempt`, `model`, `prompt_hash`, `input_hash`, `output_json`, `status`, `usage_json`, `cost_usd`, `mode` | Mode is live or replay |
| `actor` | `actor_id`, `role`, `password_hash` | Generated demo accounts |
| `job` | `job_id`, `kind`, `state`, `lease_until`, `attempt`, `payload_json` | One active lease. Job leases, lease expiry and worker recovery are all planned; none is built or tested. |
| `audit_event` | `audit_id`, `actor_id`, `action`, `object_id`, `detail_json`, `prev_hash`, `hash` | Add-only hash chain |

**Family fields stay hidden.** Which journey family a session belongs to is answer-key data. If a future table uses an issue-family field internally, that field must never enter agent prompts or anything the evidence reader returns to agents.

Personas and scenarios are **not** database tables. The JSON files in `data/personas` and `data/scenarios` are the source of truth, and each plan records a hash of them. See `simulation_plan.md`.

### What agents may know about a session

- **The contract:** session ID, run ID and device. Nothing else, including the planned `quality` and `observed_outcome` fields. Persona, scenario, goal, journey steps, scenario and run codes, family, role, pair, seeds and run order stay hidden.
- **Where it is built:** `backend/simulation/visible.py` makes records with exactly those three fields.
- **What is not built yet:** the agent runtime and the evidence reader that would hold agents to that contract. They come in M5. Today nothing technically stops a program from reading any database field. Agents are not isolated until M5 is built and tested.

## 4.4 Answer key and evaluation tables

### Built: answer-key schema (`0001_answer_key.py`)

The migration exists, but no answer-key file has been created.

| Table | Columns | Keys and rules |
|---|---|---|
| `assignment` | `session_id`, `pair_id`, `raw_seed`, `friction_code`, `is_decoy` | Primary key `session_id`. Index `ix_assignment_pair_id` on `pair_id`. `is_decoy` is 0 or 1. `pair_id` and `friction_code` may be empty. |
| `true_outcome` | `session_id`, `goal_met`, `exit_reason` | Primary key `session_id`. `goal_met` is 0 or 1. |
| `planted_condition` | `friction_code`, `family_id`, `component`, `cause_category`, `expected_signals_json` | Primary key `friction_code`. `family_id` is hidden answer-key data and must never be shown to agents. |

### Planned

| Database | Table | Fields |
|---|---|---|
| Answer key | `seed_use` | `seed_fingerprint` (unique), `run_id` (unique), `purpose`, `plan_version`, `created_at` |
| Answer key | Plan rows | The rest of each session's hidden plan: scenario, run code, role, strength, persona, device |
| Evaluation | `evaluation` | `evaluation_id`, `run_id`, `metric`, `numerator`, `denominator`, `value`, `detail_json` |

`seed_use` and the plan rows are still planned. They will come through a reviewed migration. The smoke runner does not save the seed yet (see `smoke_runner.md`).

**How the plan maps to `assignment`.** Some plan fields already have a home in `assignment`, under older names:

| Plan field (`simulation_plan.md`) | `assignment` column | Notes |
|---|---|---|
| `pair_id` | `pair_id` | Same name. Empty for single visits. |
| `behaviour_seed` | `raw_seed` | Same value: 64 hex characters, stored as text |
| `fault_code` | `friction_code` | Same value, such as `F03`. Empty for every session except fault sessions. |
| `role` | `is_decoy` | `true` only for `look_alike`. `false` for `fault`, `control`, `chose_to_leave` and `baseline`, so `is_decoy` cannot tell those four apart. The full role must be stored elsewhere. |

The migration will decide whether the other plan fields extend `assignment` or go in a new table. Either way, they stay in the answer key.

**Seed-use rules:**

- **One seed, one run.** A master seed may be used for one real run only, whatever its purpose. The database will enforce this with a unique fingerprint column.
- **One run, one seed.** A run gets one master seed only. The database will enforce this with a unique `run_id` column.
- **Reserved inside one transaction.** The seed is reserved in the same transaction that records the run, so two runs can never claim one seed.
- **Only new random seeds create runs.** Test seeds are never recorded. A seed read back from the answer key can rebuild its old plan but cannot create a new run.
- **Rules tested first, in memory.** Today the same rules exist as tested code in `backend/simulation/seeds.py`. The `seed_use` table and its migration are still planned. The smoke runner does not save the seed yet.

IDs that cross database files are checked by code, because SQLite cannot enforce foreign keys between files.

## 4.5 Indexes

**Built:**

| Index | Table and columns |
|---|---|
| `ix_session_run_id` | `session(run_id)` |
| `uq_event_session_id_seq` | `event(session_id, seq)`, unique |
| `uq_event_event_id` | `event(event_id)`, unique |
| `ix_event_type_page_id` | `event(type, page_id)` |
| `ix_rejected_event_session_id_reason_code` | `rejected_event(session_id, reason_code)` |
| `ix_run_token_run_id` | `run_token(run_id)` |
| `ix_issued_session_run_id` | `issued_session(run_id)` |
| `ix_assignment_pair_id` | `assignment(pair_id)`, in the answer-key schema |

**Planned:** `signal(session_id, rule_id)`, `issue(run_id, severity)`, `recommendation(status, score)`, `job(state, lease_until)`.

## 4.6 SQLite settings

- **Built:** every main-database connection sets WAL mode, `foreign_keys=ON` and `busy_timeout=5000` (`backend/database/engine.py`). Schema changes go through Alembic (`alembic.ini` for the main database, `alembic_evaluation.ini` for the answer key). The only implemented event-writing path is event intake.
- **Planned:** triggers that block edits and deletes on `evidence`, `hypothesis_event`, `approval_event` and `audit_event`. A database owner could still bypass triggers. The hash chain helps reveal tampering but cannot prevent it.

## 4.7 Size estimate

500 sessions x an assumed 80 events = 40,000 events. At 1-2 KB each, expect 40-80 MB before indexes. Measure this in Milestone 3.

## 4.8 Retention

Delete whole runs only, through a controlled maintenance command. First export the audit summary. Never remove evidence while keeping the claims that depend on it.
