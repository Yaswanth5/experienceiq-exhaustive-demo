# 12. Implementation Roadmap

Time estimates assume one person working full time.

| Milestone | Build | Finish check | Days |
|---|---|---|---:|
| M0 Setup | Git ignore, version locks, settings, test command | Clean setup works | 1–2 |
| M1 Event core | Schemas, databases, event intake | T03, T04, and database isolation pass | 4–5 |
| M2 One thin path | J03 page, F03, tracker, P06, 20-session smoke run | T01, T02, T05, T06 pass | 5–6 |
| M3 Full simulation | 16 families, 12 personas, 10 conditions, 112 scenarios | Pilot passes; plan checks total 500 | 10–14 |
| M4 Analysis | Metrics, S01–S12, evidence | Hand checks match | 5–6 |
| M5 Agents | Orchestrator, four agents, output checks | T07–T11 and T15 pass; one live issue | 8–10 |
| M6 Review | Dashboard, approvals, comparisons | T12, T13, T17 pass | 9–12 |
| M7 Evaluation | Locked main run, evaluator, baselines, reserve run | T18 passes; scores published | 4–5 |
| M8 Demo | Replay, report, rehearsals | T14, T16, and two offline rehearsals pass | 3–4 |

Total: **49–64 working days**.

If time is short, cut report styling and live progress first. Keep evidence, evaluation, and approval history.

## 12.1 Do this next: M0 + M1

Start with the event core because every later part depends on it.

1. Add `.gitignore` **before the first commit**. The untracked `.venv` contains a roughly 403 MB executable.
2. Choose `main` or `master`.
3. Lock Python package versions.
4. Define Pydantic events and database models.
5. Build event intake with duplicate and gap checks.
6. Create the separate answer key and isolation tests.

**Finished when:** a small sample can be sent twice, stored once, and checked for missing events.

## 12.2 Current setup

| Item | Found |
|---|---|
| Python | 3.12.10 in `.venv` |
| Node / npm | 24.20.0 / 11.19.0 |
| Claude Agent SDK | 0.2.189; bundled CLI 2.1.332 |
| FastAPI / Uvicorn | 0.165.0 / 0.55.0 |
| SQLAlchemy / Pydantic | 2.1.9 / 2.14.4 |
| Playwright | 1.65.3; matching Chromium 1255 installed |
| Pandas / NumPy | 3.1.2 / 2.5.5 |
| Pytest | 9.2.0 |
| Git | No commits |
| Project folders | Empty before these documents |

Still needed: Alembic, React/Vite, and an accessibility checker. Git does not save empty folders; add a small file to any that must be kept.

## 12.3 Gates

| Before | Require |
|---|---|
| M3 | Thin path works; event format locked |
| M5 | Metrics match hand checks; answer isolation passes |
| Main run | Tuning ends; plan and thresholds locked |
| Live run | Credential, current price, and budget approved |
| Submission | Labels, misses, and naming review complete |

## 12.4 If three people work together

After sharing M1, split the work:

- Person 1: site and simulation.
- Person 2: API, analysis, and agents.
- Person 3: dashboard and tests.

If possible, someone who did not tune the system should set and hide the reserve run.
