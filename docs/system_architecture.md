# 2. System Architecture

## 2.1 The big picture

```mermaid
flowchart LR
  subgraph TEST["Test environment"]
    SIM["Simulator<br/>(Playwright)"] --> SITE["Veridane Markets<br/>fictional website"]
    SITE --> TRK["Event tracker"]
  end
  TRK --> API["FastAPI"]
  API --> DB[("Main database")]
  SIM --> KEY[("Answer key<br/>separate database")]
  DB --> WORK["Analysis worker<br/>metrics and signals"]
  WORK --> ORCH["Main Orchestrator"]
  ORCH --> A1["1 Detect"] --> A2["2 Journey"] --> A3["3 Root cause"] --> A4["4 Recommend"]
  A4 --> GATE["Evidence checks"]
  GATE --> DB
  DB --> UI["React dashboard"]
  UI --> HUMAN["Human decision"] --> API
  KEY --> EVAL["Evaluator<br/>runs after analysis"]
  DB --> EVAL
  EVAL --> RES[("Evaluation database")] --> API
  API --> UI
```

The diagram shows agent order. In the code, every agent returns to the orchestrator and is checked before the next one starts. Agents never call each other. The dashboard reads all data through FastAPI.

## 2.2 Five rules

1. **Code counts; agents interpret.** A model never produces a metric.
2. **Agents cannot see the answer key.** It is in a separate file they never receive.
3. **No evidence, no claim.** Broken citations are rejected.
4. **A hypothesis is not a fact.** Agents cannot set `verified`.
5. **People decide.** Approval records a choice. It deploys nothing.

## 2.3 Processes

| Process | Address | Job |
|---|---|---|
| Test site | `127.0.0.1:5174` | Fictional React website |
| Dashboard | `127.0.0.1:5173` | Review screens |
| API | `127.0.0.1:8000` | Data, jobs, and decisions |
| Simulation worker | none | Runs Playwright |
| Analysis worker | none | Metrics, orchestrator, agents |
| Evaluator | none | Opens the answer key after findings freeze |

Workers are separate, so a crash or slow model call cannot freeze the API.

There is also a Windows reason. In reload or multi-worker mode, the installed Uvicorn 0.55.0 uses `SelectorEventLoop`. On Windows that loop cannot start subprocesses, and the Agent SDK must start one. Our workers run directly on Python's Proactor loop instead.

## 2.4 One run, start to finish

| Step | State | Result |
|---|---|---|
| 1 | `created` | Seed, configuration, and version saved |
| 2 | `simulating` | Sessions and events collected |
| 3 | `checking_data` | Bad sessions excluded, with reasons |
| 4 | `computing` | Metrics and signals saved |
| 5 | `detecting` | Agent 1 groups signals into issues |
| 6 | `reconstructing` | Agent 2 explains journeys |
| 7 | `investigating` | Agent 3 proposes causes |
| 8 | `recommending` | Agent 4 proposes fixes |
| 9 | `frozen` | Findings can no longer change |
| 10 | `evaluating` | Findings scored against the answer key |
| 11 | `completed` | Scores available |

Steps 6–8 run per issue. The run state shows the earliest unfinished stage.

Other end states are `completed_with_gaps`, `failed`, and `cancelled`. A run with gaps is still frozen and scored, then ends as `completed_with_gaps`.

Human review and controlled comparisons happen **after** freeze. They add linked records. They never change frozen findings or scores.

## 2.5 Where trust could fail

| Boundary | Risk | Control |
|---|---|---|
| Browser → API | Bad or fake events | Run token, schema, size limits |
| Event text → agent | Hidden instructions | Treat as data; no powerful tools |
| Agent → database | Invented claims | No write tools; output checked first |
| Answer key → agent | Cheating | Separate file; isolation test |
| Person → decision | Wrong person approves | Role check and audit entry |

The answer key is protected by process settings, not a separate Windows account. This stops accidental leaks and agent access. It does not stop someone who controls the laptop.

## 2.6 Main decisions

| ID | Decision | Why | Downside |
|---|---|---|---|
| D01 | Python orchestrator, not a fifth model | Predictable order, retries, and cost | Less flexible |
| D02 | Rules detect; Agent 1 judges and groups | Repeatable numbers | Rules need tuning |
| D03 | Separate answer key | Fair scoring | Extra database |
| D04 | Same-seed pairs | Cleaner comparison | 200 of 500 sessions are matched controls |
| D05 | SQLite | Simple local demo | One writer at a time |
| D06 | Job table, not Redis or Celery | Nothing extra to install | One worker of each type |
| D07 | Our tracker, not Playwright, records events | More like real analytics | More code |
| D08 | Recorded replay | Reliable offline demo | Must be labelled as replay |
| D09 | Pin `claude-opus-5-5` in configuration | Strong reasoning, clear record | Costs more than smaller models |

## 2.7 Repository fit

All existing folders are empty and will be kept.

| Existing folder | Planned use |
|---|---|
| `backend/api` | FastAPI routes |
| `backend/database` | Database models and queries |
| `backend/simulation` | Personas, scenarios, runner |
| `backend/tracking` | Event schemas and intake |
| `backend/analysis` | Metrics, signals, comparisons |
| `backend/agents` | Orchestrator, four agents, checks |
| `backend/approvals` | Decision rules |
| `frontend` | Add `site/`, `dashboard/`, and `shared/` |
| `data/*` | Seed files and generated data |
| `output/*` | Charts, reports, screenshots |
| `tests` | All tests |

Add `backend/evaluation` later. It is the only code that joins findings to the answer key.

## 2.8 Growing later

| When this happens | Move to |
|---|---|
| Many writers | PostgreSQL |
| Many jobs | Durable queue and worker pool |
| Millions of events | Partitioned Parquet or a column database |
| Many teams | Single sign-on and tenant IDs |
| Real visitor data | New privacy review, consent, and retention plan |

For now, keep stable IDs, versioned events, and a clean database layer. Do not build the larger system yet.
