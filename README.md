# ExperienceIQ

ExperienceIQ is an independent educational project. It uses only simulated visitors and invented companies, and it is not connected with, sponsored by or endorsed by any company, exchange or organisation.

> Independent educational demonstration. Not affiliated with any real company or organisation. All companies, figures and visits are fictional.

ExperienceIQ shows, end to end, how website interaction signals can be turned into reviewed improvement proposals:

1. A fictional test website (**Veridane Markets**, with the invented company **Zorvalune Works**, `ZVQ7`) records browser interactions with a small tracker.
2. A local API checks every event and stores it in SQLite.
3. Simulated visitors, driven by Playwright from a seeded plan, use the site. Some sessions carry a planted fault.
4. An evidence pack summarises one run: data quality, metrics, rule-based struggle signals (S01–S12) and clusters.
5. A plain-Python orchestrator runs four specialist agent roles over the pack: behaviour detection, customer journey, root cause and recommendation. Every output is validated against the evidence.
6. Every recommendation stays **proposed**. A person reviews it. Nothing approves or deploys anything automatically.

This is a teaching and demonstration project for one invented website. It is **not** a ready-made analytics product (see [Using it with your own website](#using-it-with-your-own-website)).

## What is built and what is not

| Area | Status | Where |
|---|---|---|
| Event intake API, run tokens, data-quality tracking | Built | `backend/api/`, `backend/tracking/`, `backend/database/` |
| Fictional test site and browser tracker | Built | `frontend/site/` |
| Simulation catalogue, seeds and plan builder | Built | `backend/simulation/`, `data/` |
| 20-session smoke runner (real browser) | Built | `backend/simulation/runner.py`, [docs/smoke_runner.md](docs/smoke_runner.md) |
| Persona-like visitor behaviour, 500-session main run | Planned | [docs/simulation_plan.md](docs/simulation_plan.md) |
| Evidence pack and read-only evidence access | Built | `backend/analysis/`, [docs/evidence_pack.md](docs/evidence_pack.md) |
| Four-agent orchestrator (validation, one correction, budget) | Built | `backend/orchestration/` |
| Agent outputs | Precomputed only: written in interactive Claude Code sessions, then validated and replayed | `backend/precomputed/`, [docs/precomputed_agent_outputs.md](docs/precomputed_agent_outputs.md) |
| Live agent calls through an API | Not built (no API key, SDK or MCP is used anywhere) | — |
| Review dashboard and approvals | Planned | [docs/dashboard_specification.md](docs/dashboard_specification.md) |
| Evaluation against the hidden answer key | Planned: answer-key storage exists, the evaluator does not | `backend/evaluation/` |

The milestone plan is in [docs/implementation_roadmap.md](docs/implementation_roadmap.md). Some design documents describe planned behaviour; their status labels say which parts exist.

## Quick start 1: replay the stored demo (no browser, no model)

The repository contains one synthetic run (`RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V`), its evidence pack in `demo/evidence/`, and the stored outputs of all four agents in `demo/precomputed_outputs/`. Seven agent invocations are stored: four accepted outputs and three first attempts that the validator rejected, each followed by an accepted correction. Replaying runs the real orchestrator over them and writes nothing to the store.

Needs Python 3.12. On Windows (PowerShell):

> **Windows: clone into a short folder.** The stored demo files are nested up to 134 characters deep (for example `demo/precomputed_outputs/RUN-.../pending/<hash>.json`). Without Windows long-path support, a full path must stay under 260 characters, so keep the clone folder short, for example `C:\src\experienceiq` (at most about 120 characters). Otherwise Git cannot create those files, or `verify` and `replay` stop with `FileNotFoundError`. Linux and macOS are not affected.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
New-Item -ItemType Directory -Force output | Out-Null   # results go to the ignored output folder
.\.venv\Scripts\python.exe -m backend.precomputed verify --run RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V --view all_observed --pack demo\evidence\RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V-20261205T113204Z.json
.\.venv\Scripts\python.exe -m backend.precomputed replay --run RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V --view all_observed --pack demo\evidence\RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V-20261205T113204Z.json --result output\replay_result.json
```

On Linux or macOS, use `requirements.txt` instead of `requirements.lock` (the lock file was produced on Windows and pins Windows-only packages). This path has not been tested yet:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
mkdir -p output
.venv/bin/python -m backend.precomputed replay --run RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V --view all_observed --pack demo/evidence/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V-20261205T113204Z.json --result output/replay_result.json
```

Expected: workflow status `awaiting_review`, one issue, seven agent invocations, cost `not metered`, and the note that every recommendation is proposed only.

## Quick start 2: run the local pipeline

Tested on Windows with Python 3.12 and Node.js 24. Everything runs on `127.0.0.1` only.

```powershell
# Once
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m playwright install chromium
cd frontend\site; npm ci; npm run build; cd ..\..

# Use a new database for each experiment
$env:EIQ_DATABASE_PATH = "data\my_run.sqlite"
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Then, in three PowerShell windows, each with the same `EIQ_DATABASE_PATH`:

```powershell
.\.venv\Scripts\python.exe -m backend                       # 1. API on 127.0.0.1:8000
cd frontend\site; npm run preview                            # 2. site on 127.0.0.1:5174
.\.venv\Scripts\python.exe -m backend.simulation.runner     # 3. the 20-session smoke run
```

The runner prints the run ID. Stop the servers, then build the evidence pack:

```powershell
.\.venv\Scripts\python.exe -m backend.analysis.pack RUN-...
```

Details: [docs/backend_setup.md](docs/backend_setup.md), [docs/event_core_setup.md](docs/event_core_setup.md), [docs/smoke_runner.md](docs/smoke_runner.md). If the API and the runner use different databases, every event is refused with HTTP 401.

To produce new agent outputs for a pack, follow [docs/precomputed_agent_outputs.md](docs/precomputed_agent_outputs.md): the program writes one task bundle at a time, outside the repository; you open it in a fresh interactive Claude Code session; the answer is then validated and stored. Bundle permission settings reduce accidental access but are not a security sandbox.

## Demo V2: the full loop with planted problems

Demo V2 (branch `demo-v2`, local only) plants six negative interactions in the fictional site,
runs 70 matched synthetic visits, analyses the evidence with the four agents, ranks the
recommendations, records a human decision for each, and reruns the approved changes with the same
plan and seeds. The V1 demo above is unchanged. Start with:

```powershell
.\scripts\demo.ps1 check
.\scripts\demo.ps1 dashboard   # http://127.0.0.1:8765
```

See [docs/demo_guide.md](docs/demo_guide.md) for every step and `demo/v2/submission/` for the
report. All visitors are synthetic; results say nothing about real people.

## Demo V2 final results (measured, synthetic visitors only)

> Independent educational demonstration. Not affiliated with or endorsed by Nasdaq. Veridane Markets and Zorvalune Works are fictional; this is not a production deployment.

| Step | Result |
|---|---|
| Release 1.0 baseline | 70 of 70 synthetic visits valid; all 6 planted problems fired their rule in 4 of 4 problem visits and in 0 matched normal visits |
| Four-agent analysis | 5 issues, 13 recommendations; 5 of 6 planted problems found, **P2 missed** (its cluster was mixed with a harmless look-alike), precision 1.0 |
| Human review | 13 of 13 decided: 4 approved (T1-T4), 7 need more evidence, 2 rejected; hash-chained log verified |
| Release 1.1 | Same plan and seeds, T1-T4 only: P1, P3, P4, P5 signals 4/4 -> 0/4; P2 and P6 (no approved change) persisted; 0 regressions |
| Tests | pytest 1981 passed, 1 failed (pre-existing intermittent ordering race, reported); vitest 258 passed; typecheck and build OK |

Four visits per problem: counts, not statistically significant rates. The full write-up is
`demo/v2/submission/ExperienceIQ_Exhaustive_Final_Submission_Report.pdf`; the package index is
`demo/v2/submission/SUBMISSION_INDEX.md`. Reproduce with `.\scripts\demo.ps1` and
[docs/demo_guide.md](docs/demo_guide.md).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -W error
cd frontend\site; npm run typecheck; npm test; npm run build
```

The browser tests need Chromium (`python -m playwright install chromium`), `npm ci` in `frontend/site`, and a free port 5174. They are skipped, not failed, when port 5174 is busy, so stop any running site first. See [docs/testing_strategy.md](docs/testing_strategy.md).

## Configuration

All settings are optional `EIQ_` environment variables, listed with their defaults in [.env.example](.env.example) and checked in `backend/config.py`. The API accepts only `127.0.0.1` and only `http://127.0.0.1:<port>` origins.

## Using it with your own website

Not supported yet. Today the pipeline is tied to the demo site:

- the API only accepts local origins and listens on `127.0.0.1`;
- the tracker lives inside the demo site (`frontend/site/src/tracker/`), not in a reusable package;
- the event vocabulary (pages, elements, goals) is a fixed list in `frontend/site/src/tracker/contract.json` and `backend/tracking/vocabulary.py`;
- sessions must be issued in advance, and the run token reaches the page only from the test browser;
- the detection rules, metrics and agent instructions are written for the demo's events;
- there is no consent handling for real visitors and no review dashboard.

The design documents in `docs/` explain how each part works, which is a starting point for anyone adapting the ideas.

## Hidden simulation data

`data/hidden/roles_v1.json` says which scenarios carry a planted fault. It is readable by people, by design, so the public demo is not a blind test for human readers. Agents never read it: task bundles are written outside the repository and scanned for hidden field names and catalogue identifiers before they are written.

## Documentation

- Product and design: [product_requirements](docs/product_requirements.md), [system_architecture](docs/system_architecture.md), [component_architecture](docs/component_architecture.md), [database_design](docs/database_design.md)
- Events and API: [event_dictionary](docs/event_dictionary.md), [api_specification](docs/api_specification.md)
- Simulation: [persona_and_scenario_design](docs/persona_and_scenario_design.md), [simulation_plan](docs/simulation_plan.md), [smoke_runner](docs/smoke_runner.md)
- Evidence and agents: [evidence_pack](docs/evidence_pack.md), [evidence_access](docs/evidence_access.md), [agent_specifications](docs/agent_specifications.md), [precomputed_agent_outputs](docs/precomputed_agent_outputs.md)
- Security and risks: [security_and_privacy](docs/security_and_privacy.md), [technical_risks](docs/technical_risks.md)

## Contributing, security and licence

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). ExperienceIQ is licensed under the [Apache License 2.0](LICENSE). Veridane Markets, Zorvalune Works and `ZVQ7` are invented names used only for this demonstration.
