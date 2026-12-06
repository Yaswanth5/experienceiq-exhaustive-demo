# Demo V2 guide

Demo V2 shows the full ExperienceIQ loop on the fictional Veridane Markets site with synthetic
visitors only: planted negative interactions, privacy-safe events, an evidence pack, four agents,
a transparent ranking, a human decision for every recommendation, and a before/after rerun of the
approved changes. Everything runs on `127.0.0.1`. The frozen V1 demo (`demo/precomputed_outputs`)
is not touched; `tests/test_demo_integrity.py` guards it.

## Requirements

Windows, the project's `.venv` (Python 3.12), Node.js 24 with `frontend/site/node_modules`, and
Playwright's Chromium (already used by the browser tests). Ports 8000 and 5174 must be free for a
run; the dashboard uses 8765.

## Steps

| Step | Command | Writes |
|---|---|---|
| 1. Check | `.\scripts\demo.ps1 check` | nothing |
| 2. Release 1.0 run | `.\scripts\demo.ps1 release10` | `demo/v2/simulation/runs`, `demo/v2/evidence`, `demo/v2/evaluation` |
| 3. Four agents | `.\scripts\demo.ps1 agents` | `demo/v2/precomputed_outputs`, `demo/v2/agents/sessions.jsonl` |
| 4. Replay | see `demo/v2/agents/README.md` | `demo/v2/review/workflow_result.json` |
| 5. Review | `.\scripts\demo.ps1 dashboard`, open http://127.0.0.1:8765/recommendations | `demo/v2/review/decisions.jsonl` |
| 6. Release 1.1 | `.\scripts\demo.ps1 release11` (approved changes only) | as step 2 |
| 7. Compare | `.\scripts\demo.ps1 compare` | `demo/v2/comparison` |
| 8. Report | `.\scripts\demo.ps1 report` | `demo/v2/submission` |

Each run creates a new SQLite database under `output/demo_v2/` (ignored by Git); a label can be
used only once. The baseline database is never opened.

## What is hidden and what the agents see

The plan (`demo/v2/simulation/plan_demo_v1.json`), the run reports, the scores and the comparison
name the planted problems: they are hidden data. Agents receive only the evidence pack (event codes,
metrics, rule hits, clusters) through the existing bundle mechanism, outside the repository. The
site behaves as release 1.0 for every ordinary visitor; the stressor and the candidate changes can
only be switched on by the automated runner (`navigator.webdriver`), never by a URL or an input.

## Reviewing

Each recommendation page shows its ranking factors, the hypothesis it depends on and its status,
the cited evidence and session timelines. Choose Approve (with the prepared change it maps to, or
"no prepared change"), Reject, or Needs more evidence, and give a reason. The decision log is
hash-chained; an edited log is refused everywhere. Only approvals for the current workflow result
switch a change on, and only in a release 1.1 run.

## Honest limits

Synthetic visitors on one computer, four pairs per problem, Chromium only, no keyboard or assistive
technology journeys, and agent outputs precomputed in Claude Code sessions (subscription login, no
API key) and replayed. See section N of the submission report.
