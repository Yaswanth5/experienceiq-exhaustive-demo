# 6. API Specification

Base path: `/api/v1`. Replies use JSON, except progress streams and Markdown reports.

## 6.1 Shared rules

- Data replies include `"data_class": "simulated"`.
- Lists use `limit` (maximum 100) and `cursor`.
- Reads and changes require a signed-in role, except where marked public.
- Event intake requires a run token.
- Job-creating requests accept `Idempotency-Key`, so retrying does not create a second job.
- Errors use one format:

```json
{"error": {"code": "INVALID_STATE", "message": "Run is already frozen.", "request_id": "REQ-91"}}
```

| Code | Meaning |
|---|---|
| 400 | Broken JSON |
| 401 / 403 | Not signed in / not allowed |
| 404 | Not found |
| 409 | Wrong state or old version |
| 413 | Too large |
| 422 | Invalid field |
| 429 | Too many requests |
| 503 | Service unavailable |

## 6.2 Endpoints

| Method and path | Role | Purpose |
|---|---|---|
| GET `/health` | public, local | Status |
| POST `/auth/session` | public, local | Sign in |
| DELETE `/auth/session` | signed in | Sign out |
| POST `/events:batch` | run token | Add up to 100 events, 256 KB total |
| POST `/runs` | operator | Create run |
| GET `/runs`, `/runs/{id}` | viewer | Read runs |
| POST `/runs/{id}/start` | operator | Start simulation |
| POST `/runs/{id}/analyze` | operator | Start live or replay analysis |
| POST `/runs/{id}/cancel` | operator | Stop safely |
| POST `/runs/{id}/resume` | operator | Resume from last finished step |
| GET `/runs/{id}/stream` | viewer | Progress updates |
| GET `/runs/{id}/metrics` | viewer | Funnel and signal metrics |
| GET `/runs/{id}/sessions` | viewer | Filter sessions |
| GET `/sessions/{id}/timeline` | viewer | Ordered events |
| GET `/runs/{id}/issues`, `/issues/{id}` | viewer | Findings |
| GET `/issues/{id}/journeys` | viewer | Reconstructed journeys |
| GET `/issues/{id}/hypotheses` | viewer | Possible causes |
| GET `/evidence/{id}` | viewer | Source and hash |
| POST `/hypotheses/{id}/comparisons` | approver | Request comparison |
| GET `/comparisons/{id}` | viewer | Plan and result |
| POST `/comparisons/{id}/confirm` | approver | Confirm a passing result |
| GET `/recommendations`, `/recommendations/{id}` | viewer | Recommendations |
| POST `/recommendations/{id}/versions` | analyst | Create a revision |
| POST `/recommendations/{id}/submit` | analyst | Send revision for review |
| POST `/recommendations/{id}/decisions` | approver | Record decision |
| GET `/recommendations/{id}/history` | viewer | Decision history |
| GET `/runs/{id}/evaluation` | viewer | Scores after freeze |
| GET `/runs/{id}/agent-calls` | analyst | Model, cost, status |
| GET `/audit` | analyst | Audit log |
| GET `/runs/{id}/report` | viewer | Markdown or JSON report |

All signed-in roles can read viewer endpoints. An assessor uses a read-only account that also has analyst reads.

There is **no** endpoint to deploy a fix or read the answer key.

## 6.3 Create a run

```json
{
  "name": "Main demonstration run",
  "plan": "standard-500-v3"
}
```

- **The plan version fixes the rest.** `standard-500-v3` means a main run of 500 sessions, so the caller sends no purpose or session count.
- **The caller never sends a seed.** The server makes a new random seed for each run.
- **The main database never stores the seed, plan version or purpose.** Its `run` row holds only the run ID, data class and time. The seed, plan version and purpose go only to the answer key. See `database_design.md` section 4.3 and `simulation_plan.md` section 2.

Reply `201`:

```json
{
  "data_class": "simulated",
  "run_id": "RUN-MAIN-001",
  "state": "created",
  "config_hash": "sha256:example",
  "created_at": "2027-01-15T10:00:00Z"
}
```

## 6.4 Start analysis

```json
{"mode": "replay", "recording_id": "REC-MAIN-001", "max_cost_usd": 0}
```

Reply `202`:

```json
{"data_class": "simulated", "job_id": "JOB-008", "run_id": "RUN-MAIN-001", "state": "queued", "mode": "replay"}
```

## 6.5 Send events

```json
{
  "run_id": "RUN-MAIN-001",
  "session_id": "SES-000142",
  "events": ["Put 1–100 full event objects from Section 5.3 here"]
}
```

The example string marks where objects go; it is not valid event content. Reply `202`:

```json
{
  "data_class": "simulated",
  "accepted": 18,
  "duplicates": 1,
  "rejected": [{"index": 4, "reason_code": "UNKNOWN_FIELD"}]
}
```

Valid events are kept even if another event fails. Sending twice is safe. Every batch puts the run token in the `X-Run-Token` header. The last batch uses `fetch` with `keepalive`, because `sendBeacon` cannot set headers. A token in the body is refused.

## 6.6 Read an issue

```json
{
  "data_class": "simulated",
  "illustrative": true,
  "issue_id": "ISS-003",
  "title": "Financial tabs often need another click",
  "severity": "high",
  "sessions_with_signal": 14,
  "sessions_in_scope": 40,
  "evidence_ids": ["EV-000101", "EV-000102"]
}
```

`illustrative: true` means the numbers are examples, not results.

## 6.7 Record a decision

```json
{
  "recommendation_version": 2,
  "expected_state": "pending_review",
  "decision": "approve",
  "reason": "Clear evidence and low risk."
}
```

Reply `201`:

```json
{
  "data_class": "simulated",
  "recommendation_id": "REC-003",
  "version": 2,
  "state": "approved",
  "approval_event_id": "APR-011",
  "deployed": false
}
```

If someone already decided, the reply is `409`. No decision gets overwritten.

## 6.8 Progress message

```text
event: run.progress
data: {"data_class":"simulated","run_id":"RUN-MAIN-001","state":"investigating","done":4,"total":12,"mode":"live"}
```
