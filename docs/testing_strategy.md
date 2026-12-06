# 11. Testing Strategy

## 11.1 Test layers

| Layer | Checks | Tool |
|---|---|---|
| Unit | Rules, metrics, seeds, states | Pytest |
| Schema | Events, API, agent output | Pytest + Pydantic |
| Database | Keys, triggers, migrations | Pytest + temporary SQLite |
| API | Permissions, errors, duplicates | FastAPI test client |
| Browser | Site, tracker, dashboard | Playwright |
| Agent rules | Bad output, failures, citations | Fake query function |
| Live agent | Small approved sample | Claude Agent SDK |
| End to end | Run through approval | Pytest + Playwright |

Normal tests make **no paid model calls**. Live tests require a clear setting and budget.

## 11.2 Must-pass tests

| ID | Test | Pass |
|---|---|---|
| T01 | Same master seed twice | Plans match exactly |
| T02 | Friction off/on pair | Persona, device, goal, and seed match |
| T03 | Send duplicate events | One stored copy |
| T04 | Lose an event | Session marked incomplete |
| T05 | Request outside address | Nothing leaves the local allowlist |
| T06 | Type a password | Text absent from all records |
| T07 | Search agent inputs for answer fields | None found |
| T08 | Ask agent to edit or browse | No such action possible |
| T09 | Cite missing or other-run evidence | Output rejected |
| T10 | Change a cited number | Output rejected |
| T11 | Agent returns `verified` | Output rejected |
| T12 | Decide twice using old state | Second gets 409 |
| T13 | Author approves own version | Gets 403 |
| T14 | Stop each worker halfway | Resumes without duplicates |
| T15 | Agent times out, refuses, or sends bad JSON | Correct gap shown |
| T16 | Replay with network off | Demo finishes |
| T17 | Comparison interval misses limit | Cannot be verified |
| T18 | Evaluator starts before freeze | Blocked |

## 11.3 Detector tests

Test each rule with clear yes and no cases. Also test just below, exactly at, and just above its threshold. Include a harmless look-alike. Check expected metrics by hand on a 10-session sample.

## 11.4 Final evaluation

1. Tune on tuning data.
2. Save code, prompts, thresholds, and plan hashes.
3. Run the locked main plan.
4. Freeze findings.
5. Open the answer key and score once.
6. Publish every hit, miss, and false alarm.

An issue matches a planted problem when its family **and** component match. A cause also needs the right category. Each issue and planted problem can match once. Prefer greater signal overlap, then lower issue ID. Duplicate issues count as false alarms.

| Measure | Formula |
|---|---|
| Precision | Matched issues ÷ reported issues |
| Recall | Found planted problems ÷ 10 |
| Cause top-2 | Found problems with correct cause in first two ÷ found problems |
| Decoy rate | Decoy sessions flagged medium/high ÷ valid decoy sessions |
| Claim support | Fully supported sampled claims ÷ sampled claims |

Use Agent 3's saved rank for top-2. Show exact 95% intervals for small counts. If nothing was reported, show precision as "not defined," not 100%.

## 11.5 Comparisons

| Compare with | Why |
|---|---|
| Rules only | Does Agent 1 help? |
| Most-common-cause guess from tuning data | Does Agent 3 beat a simple guess? |
| No direct-symptom events | Is the test too easy? |
| Reserve seeds | Did we over-tune? |
| Three live analyses of the same data | Do model answers change? |

The **first** completed live main analysis is the official result. Never choose the best of three. The other two could cost up to US$40 more, so approve them first.

## 11.6 Limits

- We designed the problems, behaviour, and detectors.
- Ten planted problems are too few for a precise accuracy estimate.
- Simulated visitors do not replace user research.
- Passing citation checks does not guarantee good reasoning.
- Confirming a planted cause is easier than finding a real one.
