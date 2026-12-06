# Event Core (M1 and M2a)

This is the main guide to M1 and M2a. They receive simulated browser events, check them, and store them. They need no Claude API key.

## 1. Set up

Run these in PowerShell from the project folder:

```powershell
python -m pip install -r requirements.lock
python -m alembic upgrade head
python -m backend
```

Run the `alembic` line once, and again after any database change. Until then, the event API replies 503.

Back up the database before each upgrade. Downgrades are blocked because they would delete data.

### Create a run

Events are accepted only for runs and sessions that the server made:

```powershell
python -m backend.create_run --sessions 20
```

This prints a run ID, session IDs, and a run token. **The token is shown once.** Only its hash is stored. It lasts 2 hours; `--hours` can set up to 24. Do not save the output in the project folder. No web address creates runs.

## 2. Send events

Every request needs the header `X-Run-Token`. Use the run and session IDs you were given, not the example ones below.


`POST /api/v1/events` takes 1 to 100 events from one session. `/api/v1/events:batch` does the same thing.

```json
{
  "run_id": "RUN-MAIN-001",
  "session_id": "SES-000142",
  "events": [{
    "event_id": "018f0a4c-7a11-7cc2-9f10-000000000001",
    "schema_version": "1.0",
    "data_class": "simulated",
    "source": "veridane_tracker",
    "run_id": "RUN-MAIN-001",
    "session_id": "SES-000142",
    "sequence_number": 1,
    "event_type": "session_start",
    "mono_ms": 0,
    "occurred_at": "2027-01-15T10:14:24.310Z",
    "page_path": "/home",
    "page_load_id": "018f0a4c-7a11-7cc2-9f10-000000000002",
    "element_id": null,
    "device": "desktop",
    "viewport": {"width": 1440, "height": 900},
    "event_properties": {"entry_page": "home"}
  }]
}
```

Reply `202`:

```json
{
  "data_class": "simulated",
  "accepted": 1,
  "duplicates": 0,
  "rejected": [],
  "session_quality": {
    "session_id": "SES-000142",
    "quality": "valid",
    "event_count": 1,
    "highest_sequence": 1,
    "has_start": true,
    "has_end": false,
    "dropped_count": 0,
    "missing_ranges": [],
    "out_of_order_sequences": [],
    "late_sequences": [],
    "clock_backward_sequences": [],
    "duplicate_count": 0,
    "rejected_count": 0,
    "rejected_reasons": {},
    "rejected_details_truncated": false,
    "invalid_sequence_count": 0,
    "sequence_conflicts": [],
    "event_id_conflicts": [],
    "after_end_sequences": [],
    "duplicate_start_sequences": [],
    "timed_out": false,
    "after_timeout_sequences": []
  }
}
```

**Always read `rejected`.** Good events are stored even when others in the batch fail, so the reply is still 202. If *every* event fails, it is also 202. `session_quality` is null until the session has a stored event.

Each refused event has `reason_code`, `field`, and `sequence_error`. `sequence_error` is true for a bad or absent sequence number, even if another error is listed first.

| Reply | Meaning |
|---|---|
| 202 | Batch checked; read the counts |
| 400 | Not JSON, wrong content type, or wrong host |
| 401 | Token missing, wrong, or expired |
| 403 | Token is for another run, the session was not issued, or the web page is not approved |
| 409 | Session belongs to another run; nothing stored or revealed about its quality |
| 413 | Too many events, or over 256 KB |
| 422 | Batch fields are wrong |
| 500 | Unexpected fault; nothing stored |
| 503 | Database unavailable; nothing stored; safe to retry |

## 3. Event fields

Each field is required, except `element_id`. Unknown fields are rejected.

| API field | Database column | Rule |
|---|---|---|
| `event_id` | `event_id` | UUID |
| `schema_version` | `schema_version` | `1.0` |
| `data_class` | on `session` | `simulated` |
| `source` | `source` | `veridane_tracker` |
| `run_id` | on `session` | `RUN-` + capitals, digits, hyphens |
| `session_id` | `session_id` | `SES-` + 6 to 32 capitals or digits |
| `sequence_number` | `seq` | 1 to 1,000,000 |
| `event_type` | `type` | One of 24 types |
| `mono_ms` | `mono_ms` | 0 to one day |
| `occurred_at` | `occurred_at` | ISO time with time zone; saved as UTC |
| `page_path` | `page_id` | One of 18 fixed paths; no query text |
| `page_load_id` | `page_load_id` | UUID |
| `element_id` | `element_id` | Word from `vocabulary.py`, or null |
| `device` | `device` | `desktop` or `mobile` |
| `viewport` | `viewport_json` | Width and height |
| `event_properties` | `payload_json` | Only the fields allowed for its type |

Only the server sets `received_at`.

## 4. Event types

The 24 types and their properties match `event_dictionary.md`, section 5.2. The exact rules are in `backend/tracking/schemas.py`. Code words must be listed in `backend/tracking/vocabulary.py`. Today the lists are:

| List | Words |
|---|---|
| Elements | `nav.home`, `nav.search`, `nav.financials`, `nav.help`, `fin.tab.income_statement`, `fin.tab.balance_sheet`, `fin.tab.cash_flow`, `fin.period.annual`, `fin.period.quarterly`, `fin.table`, `fin.next`, `notice.banner`, `home.cta.financials`, `home.search.submit`, `home.search.result`, `fin.download` |
| Filters | `sector`, `period` |
| Tabs | `income_statement`, `balance_sheet`, `cash_flow` |
| Fields | `pass_rule` |
| Errors | `render_failed`, `request_failed`, `too_short`, `no_file`, `script_error` |
| Routes | `quote.get`, `financials.get`, `export.get` |
| Components | `app`, `chart`, `financial_tabs`, `financial_table` |
| States | `filters` |
| Goals | `statement_opened`, `period_changed`, `periods_compared`, `alert_saved` |

Other event names map to these types:

| Idea | Use |
|---|---|
| `registration_submitted` | `form_submit` with `form_id: register` |
| `validation_error` | `field_error` |
| `search_submitted` | `search_submit` |
| `watchlist_add_attempted` | `click` on the watchlist button |
| `chart_load_failed` | `client_error` with `component: chart` |

## 5. Repeated events

| What arrives | Result |
|---|---|
| Same ID, same content | Duplicate; not stored again |
| Same ID, different content | `EVENT_ID_CONFLICT`; first copy kept |
| Same session and sequence, different ID | `SEQUENCE_CONFLICT`; first copy kept |

Two times that mean the same moment count as the same content. Database rules enforce uniqueness, even when requests arrive together.

A conflict is reported only if the conflicting event is really in the database. If an insert fails for an unknown reason, the whole batch fails with 500.

Each batch is one transaction. If the database fails, nothing from that batch is stored. The server checks the run before it checks any event.

## 6. Sequence and refusal checks

| Term | Meaning |
|---|---|
| `sequence_number` | Order in the browser |
| `occurred_at` | When it happened |
| `received_at` | When the server got it |
| Gap | A missing number below the highest one |
| Out of order | Arrived after a higher number; it fills a gap |
| Late | Arrived over 30 seconds after it happened (configurable) |

Out-of-order and late events are accepted. Quality is calculated again each time, so a late event can remove a gap.

**Missing or refused events mean our recording is incomplete. They do not mean the visitor gave up.** Visitor abandonment is a separate question for later milestones, and these fields must not be used as proof of it.

| Problem | Where it shows |
|---|---|
| Number never arrived | `missing_ranges` |
| Event arrived but was refused | `rejected_count`, `rejected_reasons` |
| Bad or absent sequence number | `invalid_sequence_count` |
| Browser says it dropped events | `dropped_count` |

Every refused attempt counts, including conflicts. The session stays `incomplete` even if a corrected event arrives later. Exact duplicates are not refusals.

An event is counted under the session named by its **batch**. These cannot be counted: unreadable JSON, a whole batch that is too large or badly formed, and a batch refused with 409.

| Arrival order | Result |
|---|---|
| 1, 2, 3 | Valid |
| 1, 3 | Missing 2 |
| 3, 1, 2 | Valid; 1 and 2 out of order |
| 1, 3, then 2 | Gap closed |
| 1, 2, another 2 | Conflict at 2 |

| Quality | Meaning |
|---|---|
| `valid` | No problem found so far |
| `incomplete` | Gap, drop, refused event, timeout, event after the end, or second start |
| `invalid` | No `session_start` yet |

The result can change until every event arrives. Events lost after the highest number cannot be seen. Check `has_end` too.

### Timeouts

A session with no end event times out after 60 silent seconds. Change this with `EIQ_SESSION_IDLE_SECONDS`. Only a newly stored event counts as activity.

**Arrival time decides, not save order.** `received_at` is when the server received an event. Events can be saved in a different order if one waits for the database.

| Time | Example |
|---|---|
| Last stored event arrived | 0 s |
| Timeout | 60 s |
| In time | Arrived before 60 s |
| Late | Arrived at 60 s or later |

**A timeout is provisional.** The server works it out again, from arrival times, whenever a batch stores a new event.

| What comes in | Effect on the timeout |
|---|---|
| New event that arrived **before** the timeout, even if saved later | Can clear it, or move it to a later time |
| New event that arrived **at or after** the timeout | Stored and flagged; does not clear it |
| Late `session_end` | Stored and flagged; does not clear it |
| Refused event | Cannot clear it |
| Exact duplicate | Cannot clear it |

An in-time event clears the timeout only if no other silence of 60 seconds or more remains.

While the API runs, a sweep looks for silent sessions. It waits 5 seconds before the first sweep and between sweeps, so a timeout can appear a few seconds late. If a timeout moves, it can be empty until the next sweep.

Read the final result after all batches are saved and one more sweep has finished.

## 7. Database

| Table | Purpose | Key rules |
|---|---|---|
| `session` | Session and run | One run per session; simulated only |
| `event` | Accepted events | Unique event ID; unique session + sequence |
| `rejected_event` | Details of refused events | Never contains the event; limited per session |
| `rejection_count` | Exact refused totals | One row per session, run, and reason |
| `run` | Runs the server made | Simulated only; no seed or plan |
| `run_token` | Token hash and expiry | Never the token itself |
| `issued_session` | Session IDs the server made | Each belongs to one run |

Times are UTC text. `ingest_id` records save order; `received_at` records arrival time. `content_sha256` helps spot changed content. `request_id` links an event to its request.

### Limit on refused events

The server keeps at most 100 detail rows per session and run. Change this with `EIQ_MAX_REJECTED_DETAILS_PER_SESSION` (0 to 1,000). Totals stay exact after that, with at most 14 small rows per session and run. If `rejected_details_truncated` is true, the two conflict lists are partial.

Only issued sessions are accepted, at most 1,000 per run. Delete old runs on the schedule in `security_and_privacy.md`, section 10.5; that is manual for now.

Persona and scenario tables belong to later milestones.

## 8. Privacy

- Each type has an allowlist of properties.
- Names such as `password`, `email`, and `card_number` are refused at any depth.
- Search text is never accepted. `query_token` holds only a code such as `q_001`, or `unlisted`.
- Text values are fixed choices. Code words must be on an approved list.
- Names such as `persona`, `scenario`, `seed`, and `friction_code` are refused.
- Event replies and our logs do not repeat refused values or made-up field names.
- Logs name the matched route, such as `/events`, never the raw address. Unknown addresses are logged as `unmatched`.
- If a caller hangs up early, that is logged as information, not as a server error.

**Limits:**

- A changed tracker could still hide a message in numbers or UUIDs.
- `session_id` and `run_id` can still contain long numbers.
- Error traces could include private text if future code puts it in an error message. Secret masking is only a backup.

Server-issued IDs and the approved element list are now in place.

## 9. Hidden answer key

The answer key is a separate database. M1 creates only its storage. It contains no answers, and there is no scoring.

To create it, use a **separate** PowerShell window:

```powershell
$env:EIQ_EVAL_ANSWER_KEY_PATH = "data/answer_key.sqlite"
python -m alembic -c alembic_evaluation.ini upgrade head
Remove-Item Env:EIQ_EVAL_ANSWER_KEY_PATH
```

| Control | Effect |
|---|---|
| Separate file, tables, and migrations | No shared storage |
| No default path | It must be set on purpose |
| Separate settings | The API's `.env` is not used |
| API refuses to start if it sees `EIQ_EVAL_*` variables | Path stays out of that process |
| API refuses a database named `answer_key` | Prevents a mix-up |
| `ATTACH` blocked on event connections | Event queries cannot open another database |
| Writer class only adds answers | Prevents accidental reads and changes through that class |
| Reader opens the file read-only, with a second write block | Prevents accidental changes through that connection |
| Main migrations refuse the file by name | Prevents a mix-up |
| Import and route tests | API code cannot quietly use it |

### What this does not protect against

**This is not strong security isolation.** Two SQLite files are not a security wall.

- The writer's database connection can read. Only its class lacks a read method.
- Code can undo the `ATTACH` block.
- Code inside the API process could import the reader. Tests only check that our code does not.
- The API and evaluator run as the same Windows user.
- Code added on purpose could open the file directly.
- Renaming the file would defeat the name check.
- Anyone who controls the laptop can read it.
- The file is not encrypted.
- Process separation is only a rule until the workers exist.

Stronger protection would use a separate Windows account with its own file permissions, or another machine. Until then, future agents must have no file or shell tools.

## 10. Known limits

- **One token covers a whole run.** A page can send events for any session in its own run.
- The page holds the token, so any script on that page can read it.
- A token cannot be cancelled or renewed. It only expires.
- Origin and CORS checks only bind browsers. The token decides who may send events.
- A page has gone before it can read the reply to its last batch. The runner in M2c must check the result.
- A quiet visitor and a crashed browser look the same: both time out.
- Sessions from before migration 0003 cannot receive events.
- A device change and far-future times are not flagged yet.
- Quality reads the whole session each time. This is fine for about 80 events.
- There is no separate API for reading quality. It comes back with each batch.

## 11. Tests

```powershell
python -m pytest -W error
```

Tests use temporary databases.
