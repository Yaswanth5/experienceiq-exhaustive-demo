# Simulation plans

A **plan** lists every session a run will have: which scenario, which persona, which device, and whether a fault is planted. Plans are hidden data. Agents never see them.

The code is in `backend/simulation/`. The real-browser smoke runner is in `backend/simulation/runner.py`; see `docs/smoke_runner.md`.

**Status today:** the smoke runner (`backend/simulation/runner.py`, see `smoke_runner.md`) can play the 20-session test plan in a real browser. It has been run end to end against a temporary database only, not the real one. The 500-session main plan cannot run yet: most of its pages do not exist.

## 1. The files

| File | Holds | Agents receive it? |
|---|---|---|
| `data/personas/personas_v1.json` | 12 personas | **Never** |
| `data/scenarios/families_v1.json` | 16 journey families | **Never** |
| `data/scenarios/scenarios_v1.json` | 112 scenarios | **Never** |
| `data/hidden/roles_v1.json` | Which scenarios can carry a fault, and the 10 faults | **Never** |

- **Nothing from these files reaches an agent.** No personas, goals, journey steps, scenario codes, run codes, family assignments or roles. Agents learn only from events and from the three session fields in section 7.
- **The source files are in Git.** So people who can read the repository can read them. Agents will be kept away by limits on what they can run (M5, section 8), not by hiding the files. Those limits are not built yet.
- **Generated files stay out of Git.** In `data/hidden/`, only `roles_v1.json` is tracked. Anything else saved there, such as a plan, is ignored.

## 2. Seeds

- **Master seed.** Every real run gets a new one: 128 random bits. It is the only random input.
- **It never shows its value.** Printing or logging it shows only `MasterSeed(hidden)`. It cannot be saved to JSON, pickled or copied.
- **It cannot be changed.** Where a seed came from (its **origin**) is fixed when it is made:

| Origin | Made by | Can create a real run? |
|---|---|---|
| `generated` | `MasterSeed.generate()`: new random bits | **Yes**, once |
| `test` | `MasterSeed.for_tests(n)`: a fixed seed anyone can rebuild | Never |
| `replay` | `MasterSeed.from_recorded_hex()`: read back from the answer key | Never. It can only rebuild an old plan. |

So nobody can take a test seed's value, read it back in, and use it as a real seed.

- **Derived seeds.** Every other random choice uses a seed made from the master seed with a keyed hash (HMAC-SHA256). Each kind of choice has its own **stream**:

| Stream | Decides |
|---|---|
| `assign` | Which scenario each pair and single visit uses |
| `devices` | Which pairs and single visits are mobile |
| `personas` | Which persona gets which visit |
| `codes` | This run's scenario codes |
| `order` | Run order |
| `pair`, number N | The behaviour seed of pair N |
| `solo`, number N | The behaviour seed of single visit N |

- **Purpose is part of every derived seed.** So a test run, tuning run, main run and reserve run never share choices.
- **Python's `random` module is never used.** Its methods can change between Python versions. Our streams use SHA-256, so old plans can always be rebuilt.

### Choices during a visit

Each choice a simulated visitor makes gets its own random number. The number comes from the behaviour seed plus:

- the step's position in the scenario,
- a fixed choice name, such as `read` or `retry`,
- how many times that choice was already made in that step.

No shared list of random numbers gets used up. So if the fault half of a pair retries three times, every other choice still gets the same number in both halves.

### Seed-use rules

| Rule | Status |
|---|---|
| A master seed creates **one** real run only, whatever its purpose | Tested in memory |
| A run has **one** master seed only: a second seed for a recorded run ID is refused | Tested in memory |
| Only `generated` seeds create runs; `test` and `replay` seeds are refused | Tested in memory |
| A new ledger line needs a plan version approved for its purpose, a valid run ID and a time zone | Tested in memory |
| Lines from earlier runs are checked for shape when loaded, so an old tuning seed is still refused later | Tested in memory |
| The ledger stores a fingerprint of the seed, never the seed | Tested in memory |
| The answer key enforces both rules with unique fingerprint and run ID columns, reserved inside one transaction | **Planned.** Not built yet, and not part of the smoke runner. No migration yet. |

No tuning or reserve plan version is approved yet. So no tuning or reserve run can be recorded.

## 3. Plan hash and execution record

| | Plan hash | Execution record |
|---|---|---|
| Made when | The plan is built | A run is created |
| Depends on | Master seed, plan version, catalogue files, roles file | The plan hash, plus the run ID, session IDs and time |
| Changes if | Any input or assignment changes | Every run |

- **The plan version fixes the purpose.** For example, `standard-500-v3` always means a main run. The purpose is not a separate choice, but it is stored in the plan, so the plan hash covers it.
- **The plan never contains a run ID, session ID or time.** So creating a run can never change the plan hash.
- **Input hashes match what was checked.** The catalogue and roles hashes come from the same text that was validated. They use the parsed content, so line endings don't change them.
- **A stored plan is refused if its files change.** Checking a plan compares its stored input hashes with the current files. A plan built from other files fails.
- **Same inputs, same plan.** The same master seed, plan version, catalogue and roles always give exactly the same plan and hash.
- **New rules need a new plan version.** Tests pin the hashes of fixed test plans, so any change to how plans are built fails until a new version is made.

### Plan versions

| Version | Purpose | Status |
|---|---|---|
| `smoke-20-v1`, `standard-500-v1` | Test run, main run | **Retired.** Balanced personas only in total. Never used for a run; can no longer be built. |
| `smoke-20-v2`, `standard-500-v2` | Test run, main run | **Retired.** Balanced within each role, but some personas got almost no mobile visits. Never used for a run; can no longer be built. |
| `smoke-20-v3` | 20-session J03 test run | Current |
| `standard-500-v3` | 500-session main run | Current |

## 4. Run codes

- **Fresh for every run.** Each run gives each scenario a new code: the scenario's family code (such as `J03-`), then four random characters from the `codes` stream.
- **Same inputs, same codes.** No extra hidden input is involved.
- **No repeats within a run.** No two scenarios share a code, and no run code repeats a catalogue code. Codes from *different* runs can repeat by chance.
- **No look-alike letters.** The four random characters never include S, F, P or J, so they cannot look like `S6`, `F03` or `P10`. The family part in front (such as `J03-`) does contain a J.
- **Agents never see run codes.** They are for people and the evaluator.

## 5. Roles and pairs

| Role | Meaning |
|---|---|
| `fault` | The planted fault is on |
| `control` | The same visit with the fault off |
| `look_alike` | Harmless behaviour that can look like a fault |
| `chose_to_leave` | The visitor stops by choice |
| `baseline` | An ordinary visit |

- **A pair** is one `fault` session and one `control` session. They share the scenario, run code, persona, device, goal and behaviour seed. They differ only in the planted fault.
- **Strength** is always `medium`, and only fault sessions have it. No other level exists.

## 6. The two plans

### Personas: balanced within each role

Personas are handed out one kind of visit at a time: pairs, then look-alikes, then chose-to-leave visits, then baselines.

- **Equal shares.** For each kind, every persona that can use the device gets the same number of visits, give or take one.
- **Spare visits.** When visits don't divide evenly, the spares go to the personas with the fewest sessions so far. So totals stay even too.
- **Device rules.** P10 only gets mobile visits.
- **Fair device shares.** P10 takes its mobile visits first. The other mobile visits of that kind are shared among the 11 personas that use both devices, in proportion to how many visits each has. A share that isn't a whole number is rounded down or up. Round-ups go first to the personas with the lowest mobile share so far, so totals stay even too.
- **Checked, not just built.** Within each role, each of the 11 personas must be within one visit of its fair mobile share. A plan that breaks this is refused.

This stops a persona's habits, such as reading speed, from lining up with fault or control, or with device. Version 2 missed the device part: P01 got almost no mobile visits, so it almost never met F08, which only appears on mobile.

### 20-session J03 test run (`smoke-20-v3`)

| Part | Sessions | Scenarios |
|---|---:|---|
| Fault/control pairs | 12 (6 pairs) | All 5 fault scenarios, plus one chosen by the seed |
| Look-alike | 3 | J03's look-alike scenario |
| Chose to leave | 2 | J03's chose-to-leave scenario |
| Baseline | 3 | 3 different fault scenarios, with the fault off and no pair |

- **Devices:** 9 mobile (3 pairs and 3 single visits) and 11 desktop.
- **Personas:**
  - P06 is always in a desktop pair.
  - No persona appears twice in one role. Spare visits go to unused personas first.
  - P10 only gets mobile visits. So P10 is sometimes left out: 11 personas are used instead of 12. This happened in 2 of 200 test seeds. The rule requires at least 8.
  - P06 is never on mobile in this run. Its desktop pair is usually its only visit, because spare visits go to personas with fewer sessions. This is a side effect of the P06 rule, and applies only to this 20-session run.

### 500-session main plan (`standard-500-v3`)

| Part | Sessions | How |
|---|---:|---|
| Fault | 200 | 10 faults x 5 scenarios x 4 pairs |
| Control | 200 | The other half of each pair |
| Look-alike | 30 | 10 scenarios x 3 |
| Chose to leave | 20 | 10 scenarios x 2 |
| Baseline | 50 | 42 scenarios once, plus 8 chosen by the seed run twice |

**Mobile sessions:**

| | Pairs | Sessions |
|---|---:|---:|
| 9 faults x 8 mobile pairs | 72 | 144 |
| F08 (mobile only): all 20 pairs | 20 | 40 |
| **Mobile pairs** | **92** | **184** |
| Mobile single visits: 12 look-alike + 8 chose to leave + 20 baseline | | 40 |
| **All mobile** | | **224** |
| **All desktop** (108 pairs = 216, plus 60 single visits) | | **276** |

- **Personas.** Each persona gets 16 or 17 pairs, 2 or 3 look-alikes, 1 or 2 chose-to-leave visits, and 4 or 5 baselines. That is 41 or 42 sessions each; the rule requires at least 25.
- **Devices.** Each persona except P10 has about 40% of its sessions on mobile (38% to 43% in 30 test seeds). P10 has 100%.
- **The plan is checked as a whole.** Every rule is checked at once, and every problem is listed. Bad input files also give a list of problems, not a crash.
- **Building is not running.** 105 of the main plan's scenarios need pages that don't exist yet. The plan is built only to prove the counts. `runnable_problems()` lists those scenarios, and the runner must refuse any plan with problems listed.

## 7. What agents may see

**The rule: only three fields per session: session ID, run ID, device.**

- **The rule is written down in code, but nothing enforces it on agents yet.** `backend/simulation/visible.py` builds records with exactly these three fields. The agent runtime and the evidence reader that would hold agents to them come in M5 and are not built. No agent runs today, and nothing yet stops a program from reading other data.
- **Built in its own module.** `backend/simulation/visible.py` imports nothing hidden. Each record is made from three plain values, never by trimming a hidden object.
- **Order gives nothing away.** Records are sorted by session ID, and session IDs are 26 random characters.
- **Pairs look identical.** Both halves of a pair give identical records, apart from their session IDs.

**Event times and arrival order may show when sessions ran.** The plan's run order is a random shuffle, and agents never see slot numbers. The smoke runner exists and has been tested, but no test yet checks for such patterns. Real runs might still show patterns, for example in timing, that hint at role, pair, scenario or persona. Test for them before trusting this.

## 8. Keeping hidden data away from agents

There are two kinds of control:

- **Static guards** are tests that read the repository's code today. They find accidental references to hidden data. They are **not** a security barrier: they do nothing while code runs.
- **Runtime restrictions** limit what agents can do while they run. They come with the agents in M5 and are not built yet. Agents do not count as isolated until these are built and tested.

### Static guards (tested now)

| Guard | Files it checks |
|---|---|
| Only the hidden modules (`seeds.py`, `roles.py`, `plan.py`, `catalogue.py`, `runner.py`) and code in `backend/evaluation/` may import `seeds`, `roles`, `plan`, `catalogue` or `runner`. `visible.py`, `__init__.py` and every other backend file may not. | Backend Python files |
| Only `seeds.py` uses the names that read a seed's value: its export, its key, its hidden slots or its state | Backend Python files |
| Only `roles.py` names the roles file | Backend Python files, and every file in `frontend/site/src` |
| Only `catalogue.py` names the persona and scenario files | Backend Python files, and every file in `frontend/site/src` |
| The existing answer-key guard, the test helpers it uses (`tests/event_helpers.py`), and every file in `backend/evaluation/` are pinned by content. Any change or new file fails a test. | Those named files |

These guards read files as text. They catch mistakes in our own code. They do not check tests, scripts or docs. They cannot stop code written to get around them, and they cannot stop a running program from opening a file.

### Runtime restrictions (M5, not built yet)

| Restriction | Where |
|---|---|
| Agents have no built-in tools: no shell, file, web or code tools | `agent_specifications.md` |
| Agents run in an empty folder, ignore local settings, and are denied anything not allowed | M5 |
| The agent worker starts with a small fixed set of settings: no `EIQ_EVAL_*`, no answer-key or repository paths | M5, tested then |
| The agents' evidence reader opens only the main database, read-only | M5 |

Everything runs as one Windows user. Once built, the runtime restrictions are meant to stop agents reaching hidden data. Neither kind of control stops a person who controls the computer.

## 9. Known limits

### Uneven family exposure

In the main plan, each family with a fault gets 45 sessions. Each family without one gets about 8. Page visits in the events show this.

- **Session counts are not evidence.** Agents must not treat the number of sessions in a journey as a sign of a fault. Their instructions (M5) will say so, and metrics are compared as rates, not counts.
- **No unbiased real-world claim.** Every evaluation report must say the results come from a designed simulation with uneven exposure.
- **Not evidence about real customers.** Simulated sessions say nothing about real customers.

### Pairs can be matched from events (accepted)

The two halves of a pair share persona, device, scenario and behaviour seed. So their events show near-identical paths and pauses, until the fault changes something. An agent could find the two halves and compare them. That makes a fault easier to find than it would be with real visitors.

- **Accepted on purpose.** Pairs are what make a fault's effect measurable. No timing noise is added.
- **Every evaluation report must say so.** Detection results may be better than they would be with real visitors.

### Smaller limits

- **Python cannot truly hide data.** Any code that imports `seeds.py` could read a seed. The real barrier is that agents get no code tools (M5).
- **Hashes are not keyed.** The plan hash catches accidental changes, not deliberate ones.
- **Pair numbers follow family order.** `PAIR-001` to `PAIR-020` are all J01. This matters only if pair IDs leak, and they are stored only in the answer key.
