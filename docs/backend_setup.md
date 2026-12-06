# Backend Setup

This explains how to set up and start the backend (M0 and M1). It needs no Claude API key.

**For events, data quality, and the answer key, use [event_core_setup.md](event_core_setup.md). It is the main M1 guide.**

Run every command in PowerShell from the project folder.

## 1. Set up

Create the environment once, with Python 3.12:

```powershell
py -3.12 -m venv .venv
```

Activate it in each new PowerShell window:

```powershell
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, use `.\.venv\Scripts\python.exe` in place of `python` below.

Install the exact package versions:

```powershell
python -m pip install -r requirements.lock
```

Create the database tables, or update them after a code change:

```powershell
python -m alembic upgrade head
```

Back up `data/experienceiq.sqlite` before updating it. Updates can run twice safely. Downgrades are blocked because they would delete data.

Settings are optional. To change one, copy the example and edit the copy:

```powershell
Copy-Item .env.example .env
```

Git ignores `.env`. Keep it that way.

## 2. Start

```powershell
python -m backend
```

Press `Ctrl+C` to stop.

Use this command instead of running `uvicorn` directly. It keeps the server on `127.0.0.1` and keeps query text out of logs.

## 3. Check that it works

In a second window:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
```

Expect `data_class` = `simulated` and `status` = `ok`. The shorter `/health` path gives the same reply.

| Reply | Meaning |
|---|---|
| 200 | API and database work |
| 503 | Database cannot be read; see the server log |

Health does not check for tables. If health works but sending events gives 503, run the `alembic` command above.

API docs: <http://127.0.0.1:8000/api/v1/docs>. This page loads its styling from the internet. Offline, use `/api/v1/openapi.json`.

## 4. Run tests

```powershell
python -m pytest -W error
python -m compileall -q backend tests
```

Tests use temporary databases and make no Claude calls.

## 5. Where things are

| Path | Job |
|---|---|
| `backend/__main__.py` | Starts the server |
| `backend/main.py` | Builds the app |
| `backend/config.py` | Settings |
| `backend/logging_config.py` | JSON logs that hide secrets |
| `backend/api/` | Routes, errors, request handling |
| `backend/database/` | SQLite connection, tables, and migrations |
| `backend/tracking/` | Event rules, intake, and data quality |
| `backend/evaluation/` | Hidden answer-key storage; the API must not import it |
| `backend/schemas/` | Shared reply formats |
| `tests/` | Tests |

The main database has seven tables: `session`, `event`, `rejected_event`, `rejection_count`, `run`, `run_token`, and `issued_session`. Alembic adds `alembic_version` to track updates.

## 6. Settings

| Name | Default |
|---|---|
| `EIQ_ENVIRONMENT` | `development` |
| `EIQ_HOST` | `127.0.0.1` (only choice) |
| `EIQ_PORT` | `8000` |
| `EIQ_LOG_LEVEL` | `INFO` |
| `EIQ_DOCS_ENABLED` | `true` |
| `EIQ_DATABASE_PATH` | `data/experienceiq.sqlite` |
| `EIQ_MAX_BATCH_EVENTS` | `100` |
| `EIQ_MAX_BATCH_BYTES` | `262144` |
| `EIQ_MAX_EVENT_BYTES` | `8192` |
| `EIQ_MAX_REJECTED_DETAILS_PER_SESSION` | `100` |
| `EIQ_LATE_AFTER_SECONDS` | `30` |
| `EIQ_SESSION_IDLE_SECONDS` | `60` |
| `EIQ_ALLOWED_ORIGINS` | `["http://127.0.0.1:5174"]` |

Environment variables override `.env`. A bad value stops startup with a clear error. A misspelled setting name is ignored. The API refuses to start if any `EIQ_EVAL_*` environment variable is set.
