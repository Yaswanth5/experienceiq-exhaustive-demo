# 3. Component Architecture

## 3.1 Who does what

| Component | Does | Must not |
|---|---|---|
| Test site | Fictional pages and actions | Copy any real website's design or data |
| Friction switchboard | Turns conditions on or off | Put friction codes in events |
| Tracker | Captures browser events | Capture passwords or raw key presses |
| Session planner | Chooses scenario, persona, device, seed | Decide what detectors will find |
| Playwright runner | Performs planned actions | Visit non-local addresses |
| Answer-key writer | Saves planted condition and true result | Write them to the main database |
| Event intake | Checks, orders, removes duplicates | Discard bad data silently |
| Metrics engine | Counts, rates, intervals | Use a model |
| Signal detector | Finds rule-based warning signs | Claim causes |
| Orchestrator | Controls agent order, limits, retries | Make product judgements |
| Evidence service | Creates evidence IDs and hashes | Change saved evidence |
| Validators | Check format, citations, status, numbers | Guess corrections |
| Comparison service | Tests a hypothesis with paired sessions | Run without a human request |
| Approval service | Enforces states and history | Deploy changes |
| Evaluator | Scores frozen findings | Send scores back to agents |

## 3.2 Simulator

The simulator has these parts. The plan builder and the smoke runner exist today; visitor behaviour does not.

| Part | Status | Does |
|---|---|---|
| Plan builder | **Built** (`backend/simulation/`, plan version 3) | Decides every session: scenario, persona, device, role, fault and behaviour seed. Runs nothing. |
| Browser smoke runner | **Built and tested** (`backend/simulation/runner.py`, see `smoke_runner.md`) | Plays the 20-session test plan in a real browser and checks what each page shows |
| Visitor behaviour | **Planned** | Acts like each persona and reacts to the page: reading speed, patience, retries |

### Seeds today (plan builder)

Each run has one **master seed**: 128 random bits. Every other random value comes from it with HMAC-SHA256. The key is the master seed. The message holds the plan version, the purpose, a stream name and a number. So a test run and a main run never share random choices, even with the same master seed.

| Stream | Decides |
|---|---|
| `assign` | Which scenario each pair and single visit uses |
| `devices` | Which pairs and single visits are mobile |
| `personas` | Which persona gets which visit |
| `codes` | This run's scenario codes |
| `order` | Run order |
| `pair`, number N | The behaviour seed of pair N, shared by both halves |
| `solo`, number N | The behaviour seed of single visit N |

Each choice a visitor makes gets its own number from the behaviour seed (HMAC-SHA256 again). The message holds the step's position, a fixed choice name such as `read` or `retry`, and how many times that choice was already made in that step. So one extra retry in the fault half of a pair does not change any other choice. Full details: `simulation_plan.md` section 2.

**Repeatable means the plan repeats.** The plan builder is deterministic: the same master seed, plan version and input files always give the same plan. The real-browser smoke runner is built and tested end to end. Replaying a plan may still give different timestamps, and reactions that depend on the page, such as waiting for something to load, may differ too.

### Visitor behaviour (planned)

The simulator never says "make a rage click." It reacts to the page:

```text
patience left = starting patience - wait cost - error cost - no-response cost
if goal reached:        finish
if patience is gone:    leave
if page did not react:  retry, look elsewhere, or seek help
otherwise:              take the next planned step
```

This reduces circular testing but does not remove it. We still wrote both the behaviour rules and the detectors.

## 3.3 Tracker

- Send after 20 events or 2 seconds, whichever comes first.
- Use `fetch` with `keepalive` when the page hides, with under 64 KB waiting in total.
- Use a steady clock for durations and UTC for display.
- Hold at most 500 events. If full, count dropped events and report them.
- Name elements with approved `data-track-id` values, not page text.
- Store search text only as a code from the invented phrase list. Store anything else as `unlisted` plus its length.

## 3.4 Detection rules

These thresholds are set before seeing results. Tune them only on a separate tuning run.

| ID | Signal | Starting rule |
|---|---|---|
| S01 | Rage click | 3+ clicks on one target in 2 s, with no useful page change |
| S02 | Dead click | No visible response or request within 1.5 s |
| S03 | Repeated search | 3+ edited searches in 60 s without opening a result |
| S04 | Zero results | Search returns 0 results |
| S05 | Quick return | Returns within 8 s, with under 2 interactions |
| S06 | Path loop | Moves back and forth between one page pair 3+ times in 3 min |
| S07 | Form error loop | Same field fails 2+ times |
| S08 | Long-wait exit | Session ends within 10 s after a wait over 4 s |
| S09 | Scroll thrash | 4+ direction changes in 5 s, each over 300 px |
| S10 | Repeated failed action | Same action fails 2+ times |
| S11 | Help escape | Opens help within 15 s after an error or dead click |
| S12 | Lost work | Choices disappear after navigation or sign-in |

| Severity | Rule |
|---|---|
| Low | One signal type, or only S05 and S09 |
| Medium | Two signal types, except S05 + S09 alone |
| High | Three signal types, or two followed by an unmet visible goal |

Use the highest rule that fits, except that S05 and S09 alone always stay low. Severity is a warning level, not proof of harm. S05 and S09 can be normal browsing.

## 3.5 Orchestrator

The orchestrator is plain Python. It handles at most 12 issues and lists any left out. At most two issue pipelines run at once. Database writes stay short and go through one writer.

Maximum planned calls: 1 detection + 12 x 3 issue calls = **37**, before retries.

**Precomputed outputs (M4d, built):** this demo runs no live model. The four agents are one
`StoredOutputAgent` (`backend/precomputed/`) that returns outputs an operator wrote earlier in
interactive Claude Code sessions, replayed through the same orchestrator and validators as a
`not_metered` run (null cost, never zero). A missing output is reported as pending, not as a
failure; a mismatch of stored identity or evidence is a distinct integrity failure. See
`precomputed_agent_outputs.md`.

## 3.6 Comparison service

**Planned, not built yet.** None of this service exists today.

A person chooses a frozen hypothesis and clicks **Run comparison**.

1. Match its cause and component to one site setting. If none clearly fits, return `not_testable`.
2. Plan at least 30 **new** same-seed pairs, with the setting on and off. (Planned design. The plan builder makes no comparison pairs today.)
3. Fix the outcome and smallest meaningful change before running.
4. Calculate the paired difference and its bootstrap 95% interval.
5. Save results, exclusions, and analysis version.
6. Ask an approver to confirm or decline.

This service can read friction switches. It runs separately from agents.

## 3.7 When something fails

**Failure handling: implemented and planned behaviour.** Three rows, in event delivery, data quality and storage, are partly built. The two agent rows are built in the M4c orchestrator (`backend/orchestration/`), which runs test fakes or precomputed outputs (M4d), not live agents. The browser smoke runner does not retry after a browser crash: it marks the session failed. Automatic retry and resuming a stopped worker are planned.

| Failure | Status | What happens |
|---|---|---|
| Browser crash | **Planned** | Retry once with the same seed, then mark the session invalid. |
| Event batch fails | **Partly built** | **Built:** the tracker (`frontend/site/src/tracker/sender.ts`) tries again after a temporary failure, up to 3 times after the first try, waiting 500 ms, then 1 s, then 2 s. It keeps the events queued until a complete reply accounts for every event. If all retries fail, it pauses for 10 seconds before trying again. Event intake (`backend/tracking/intake.py`) handles duplicate events safely. |
| Sequence number missing | **Partly built** | **Built:** a gap marks the session incomplete (`backend/tracking/quality.py`); metrics that count it are flagged `lower_bound`; the `valid_only` evidence view leaves it out; rules that need the missing part report `not_assessable`. **Planned, not built:** removing an incomplete session only from the metrics it actually affects. |
| SQLite busy | **Partly built** | **Built:** `backend/database/engine.py` makes each connection wait up to 5 seconds for a busy database. **Planned, not built:** retrying with longer and longer waits. |
| Agent output invalid | **Built** (M4c, `backend/orchestration/workflow.py`) | Every reply is validated. A rejected reply gets one correction with the rejection codes. If that is rejected too, the stage records an `agent_failed` gap, the later stages of that issue are skipped (`upstream_failed`), validated work is kept and other issues continue. A failed detection fails the run. |
| Agent budget reached | **Built** (M4c, `backend/orchestration/budget.py`, `workflow.py`) | At most 37 agent calls per run. Issues that do not fit are listed as `left_out`; a step that cannot get a call records a `call_budget_exhausted` gap. In synthetic-cost runs, an exhausted or unknown cost stops new calls only. Validated work is kept. |
| Worker stops | **Planned** | Job leases, lease expiry and resuming after the last finished step do not exist yet. |
