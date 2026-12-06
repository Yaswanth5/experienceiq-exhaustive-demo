# Smoke runner: 20 real browser visits

The smoke runner plays the 20-session test plan (`smoke-20-v3`) in a real Chromium browser, on the local Veridane Markets site. Events go through the real tracker and API into the main database. Then it checks the database and writes a private report.

Code: `backend/simulation/runner.py`. Tests: `tests/test_runner.py` (no browser).

## 1. Install once

From the project folder:

```powershell
python -m pip install -r requirements.lock
python -m playwright install chromium
```

- **Python packages** come from `requirements.lock`. It already pins `playwright==1.65.3`.
- **The browser** is a separate download. The second command installs Chromium for Playwright.

The site also needs its packages: run `npm ci` in `frontend/site` once.

## 2. Run it

You need three windows, all started in the project folder.

**Window 1: the API.** It uses the database in `EIQ_DATABASE_PATH`, or `data/experienceiq.sqlite` if that is not set.

```powershell
python -m backend
```

**Window 2: the site.** Build it, then serve the build:

```powershell
cd frontend/site
npm run build
npm run preview
```

**Window 3: the runner.** It must use the same database as the API:

```powershell
python -m backend.simulation.runner
```

- Add `--headed` to watch the browser.
- Add `--report-dir <folder>` to save the report somewhere else.
- **The runner writes to the database the API uses.** It adds one run, 20 sessions and their events. To keep the real database untouched, point both the API and the runner at a copy first, for example with `$env:EIQ_DATABASE_PATH = "data/smoke_copy.sqlite"`. Migrate the copy before you start.

## 3. What it does

1. **Checks before creating anything.** The database file must exist and be at the newest migration. The API must answer `/health`, and the site must serve its page. If any check fails, it stops and creates nothing.
2. **Makes the plan.** A new random master seed, then the smoke plan, then the gate that refuses scenarios the site cannot run yet.
3. **Creates the run** with `create_run()`: one run, one token, 20 session IDs. Then it links the plan to them with `bind()`.
4. **Plays each session in order,** each in its own browser context, so storage and screen size never carry over:
   - Desktop: 1440 x 900, mouse clicks.
   - Mobile: 390 x 844, touch taps.
5. **Checks the database:** 20 issued sessions, each with one `session_start` and one `session_end`, no gaps, no refused events, quality `valid`. The number of stored events must equal what the tracker says the server accepted.
6. **Writes the report** to `output/smoke_runs/<run ID>-<time>.json`.

The exit code is 0 only if every session and every check passed.

## 4. What the page receives

Only these, set before the page loads:

- the run ID, the session ID and the run token;
- a `ready` callback, so the runner can call the tracker's `finish()`;
- on F03 fault sessions only, the exact F03 switch `{version: 1, first_tab_click: "ignore"}`.

The page never receives the scenario, persona, family, pair, role, plan or seed. The token is never printed, logged or written to the report.

## 5. How each step is checked

The runner follows each scenario's `steps` and checks what the page actually shows.

| Step | What the runner does | What it checks |
|---|---|---|
| `go_to` | Opens the menu on a phone, then clicks or taps the menu link | The address and the page |
| `choose_statement` | Clicks or taps the statement tab | The tab is selected, and the status text and table caption match |
| `choose_period` | Clicks or taps Annual or Quarterly | The button is pressed, and the caption matches |
| `find_figure` | Scrolls the figure into view | The row exists, and the latest or previous column holds an amount |
| `compare_periods` | Scrolls both figures into view | Both columns hold amounts |

"Latest" and "previous" are checked against the dates in the table itself. The runner never reads expected values from hidden files.

**F03.** In a fault session, the runner really clicks the tab. It checks that nothing changes, then clicks again and checks that the tab is now selected. The site decides to ignore the click; the runner only watches. In every other session, the first click must work. What the runner saw goes in the private report, never in events.

## 6. The report

The report holds hidden plan data (roles and pairs). It is for people only. Never give it to agents. The `output/` folder is ignored by Git.

| Part | Holds |
|---|---|
| `run_id`, `plan_version`, `plan_sha256` | Which run and plan |
| `sessions_total`, `sessions_completed`, `devices`, `pairs` | Counts |
| `sessions` | Per session: device, role, pair, status, clicks, figures seen, tracker report, failure |
| `delivery` | Events accepted, duplicated, unconfirmed, dropped and refused, as the tracker reported them |
| `database` | The database checks |
| `failures` | Every failure, with its reason |

## 7. Known limits

- **The seed is not saved.** The answer key and the `seed_use` table do not exist yet, so the seed is thrown away after the run. The plan cannot be rebuilt later. The report keeps the plan hash.
- **Keyboard personas use the mouse.** P06 and P11 use "Tab then Enter" on desktop, but the site takes inactive tabs out of the Tab order (a common tab pattern), so Tab cannot reach them. The runner clicks instead.
- **No persona behaviour yet.** Reading speed, patience and retries are not simulated. Every visitor follows the steps directly.
- **A chose-to-leave visit ends with reason `left`.** Every other visit ends with `completed`. This choice is the runner's, based on the planned role.
- **One session at a time.** Sessions run in order, one by one. A full run takes about 1 minute.
