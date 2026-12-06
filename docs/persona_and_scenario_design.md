# 7. Persona and Scenario Design

These are invented test characters, not research about real people.

## 7.1 Test site

**Veridane Markets** is the working site name. Its design is original. Invented tickers include a digit, such as `AVL7`, to look clearly artificial. All prices come from a seeded generator. Every page says **Fictional data — simulation only**.

Before release, check the site, company, and ticker names for conflicts.

## 7.2 Twelve personas

Skill and patience range from 0 to 1. These are starting settings.

| ID | Persona | Main goal | Skill | Patience | Style |
|---|---|---|---:|---:|---|
| P01 | New investor | Understand a company | .20 | .60 | Reads and asks for help |
| P02 | Busy price checker | Get one price | .65 | .20 | Fast and direct |
| P03 | Active chart user | Study price movement | .95 | .45 | Many quick actions |
| P04 | Dividend planner | Plan income | .55 | .75 | Careful |
| P05 | Finance student | Learn and export data | .45 | .70 | Explores |
| P06 | Professional analyst | Compare statements | .95 | .55 | Keyboard and tabs |
| P07 | News reader | Follow events | .55 | .40 | Skims |
| P08 | Screener user | Find matching stocks | .80 | .60 | Tries many filters |
| P09 | Cautious account creator | Join safely | .40 | .50 | Checks each field |
| P10 | Mobile commuter | Finish quickly | .60 | .25 | Small screen, interruptions |
| P11 | Accessibility-focused visitor | Read and act comfortably | .65 | .65 | Keyboard, large text, less motion |
| P12 | Returning organizer | Manage saved items | .75 | .55 | Expects saved work |

Each persona also has typing speed, reading speed, retry chance, help chance, and a leave threshold. P11 is one set of preferences, **not** a model of all disabled people.

## 7.3 Families and 112 scenarios

There are 16 families × 7 scenarios = **112**. An ID combines both, such as `J03-S2`. Changing only a persona, device, or seed does not make a new scenario.

In friction families:

- Scenarios 1–5 can have friction.
- Scenario 6 is a harmless look-alike, called a **decoy**.
- Scenario 7 ends because the visitor chooses to stop.

In other families, all seven are baselines.

The Financials page opens on the income statement. So every J03 scenario starts by choosing a **different** statement tab, with a pointer, a tap, or Tab then Enter. The site also lets arrow keys move between tabs, but a scenario's first choice may not use them.

| ID | Family | Friction | Seven scenarios |
|---|---|---|---|
| J01 | Quote lookup | F01 | **1** ticker from home; **2** company name from home; **3** header search on inner page; **4** misspelled ticker; **5** one of two similar tickers; **6** slowly compare suggestions; **7** stop after seeing price |
| J02 | Company research | F02 | **1** full company name; **2** short brand name; **3** old company name; **4** ticker then name; **5** industry phrase; **6** open many profiles; **7** stop after summary |
| J03 | Financial statements | F03 | **1** balance sheet, then back to income statement; **2** balance sheet; **3** cash flow; **4** balance sheet, yearly to quarterly; **5** cash flow, compare periods; **6** switch tabs fast on purpose; **7** stop after one figure |
| J04 | Chart analysis | F04 | **1** one-day to one-year; **2** add comparison line; **3** change style; **4** custom dates; **5** inspect price drop; **6** zoom often on purpose; **7** stop after glance |
| J05 | Stock screener | F05 | **1** sector plus size; **2** dividend plus price; **3** five filters; **4** open result and go back; **5** edit saved screen; **6** try filters on purpose; **7** stop when few match |
| J06 | Watchlist | F06 | **1** add from quote signed out; **2** add from search; **3** create named list; **4** add three companies; **5** sign in during add; **6** sort and remove items; **7** decide not to save |
| J07 | Price alert | F07 | **1** price above; **2** price below; **3** percent change; **4** edit alert; **5** alert from watchlist; **6** try values on purpose; **7** decide not to create |
| J08 | Company comparison | – | **1** two peers; **2** three peers; **3** five peers; **4** different sectors; **5** change measures; **6** remove company; **7** start from company page |
| J09 | News discovery | F08 | **1** top story; **2** company story; **3** topic filter; **4** story list then article; **5** article to company; **6** skim many stories; **7** leave after headline |
| J10 | Event calendar | – | **1** today's earnings; **2** next week's earnings; **3** new listings; **4** one company's date; **5** filter by sector; **6** past month; **7** event to company |
| J11 | Dividend research | – | **1** next payment; **2** payment history; **3** highest yield; **4** company calendar; **5** compare yields; **6** filter by month; **7** open definition |
| J12 | Registration | F09 | **1** simple account; **2** from watchlist; **3** from alert; **4** existing email; **5** weak first password; **6** carefully correct entries; **7** decide not to join |
| J13 | Market overview | – | **1** main index; **2** top movers; **3** sector view; **4** index to company; **5** compare indexes; **6** market hours; **7** market news |
| J14 | Data download | F10 | **1** one-year prices; **2** custom dates; **3** two companies; **4** financial table; **5** screen results; **6** repeat on purpose; **7** cancel on purpose |
| J15 | Learning | – | **1** term from search; **2** term from page; **3** beginner guide; **4** next lesson; **5** compare terms; **6** guide to screener; **7** printable guide |
| J16 | Support | – | **1** search answer; **2** browse topics; **3** contact form; **4** sign-in help; **5** download help; **6** report data concern; **7** return to prior page |

## 7.4 Ten friction conditions

| Code | Family | Planted condition | Cause category | Other possible explanation |
|---|---|---|---|---|
| F01 | J01 | Suggestions arrive 3.5–6 s late | `performance` | Slow reader |
| F02 | J02 | Name search finds nothing; ticker works | `search_matching` | Wrong name |
| F03 | J03 | First tab click is ignored | `control_response` | Fast repeated use |
| F04 | J04 | Controls move as chart loads | `layout_stability` | Mis-click |
| F05 | J05 | Filters reset after going back | `state_retention` | Intentional reset |
| F06 | J06 | Late sign-in loses chosen company | `state_retention` | Visitor refuses sign-in |
| F07 | J07 | Error does not name the bad value | `form_guidance` | Visitor changes mind |
| F08 | J09 | Mobile banner covers "next" button | `screen_obstruction` | Natural skimming |
| F09 | J12 | Password rules appear only after failure | `form_guidance` | Weak password habit |
| F10 | J14 | First two downloads silently fail | `task_failure` | Repeating by choice |

Intensity is low, medium, or high. The standard run uses medium. Each friction session has one planted condition. Every eligible scenario must reach the affected control; test this before the pilot.

## 7.5 The 500-session plan

| Group | How built | Sessions |
|---|---|---:|
| Friction | 10 conditions × 5 scenarios × 4 seeds | 200 |
| Matched control | Same scenario, persona, device, seed; friction off | 200 |
| Decoy | 10 scenario-6 types × 3 | 30 |
| Own-choice exit | 10 scenario-7 types × 2 | 20 |
| Baseline | 42 scenarios, plus a second run of 8 | 50 |
| **Total** | All 112 scenarios appear | **500** |

| Device | How built | Sessions |
|---|---|---:|
| Mobile | (9 conditions × 8 pairs × 2) + (F08's 20 pairs × 2) + 40 others | 224 |
| Desktop | Everything else | 276 |

Each persona gets at least 25 sessions. Persona and device match within each pair. Shuffle run order so time does not reveal friction. P10 is mobile-only.

## 7.6 Success and failure

Outcomes are not scripted. A friction visit may succeed, and a control may fail. The answer key records the true result.

Before the main run, a pilot must have:

- At least 20% success and 20% failure among friction visits.
- At least one natural failure among controls.

If not, adjust behaviour using tuning data only.

## 7.7 What 20 pairs can show

Twenty pairs can reveal large changes, such as success falling from about 90% to 50%. They cannot measure small changes well. More simulated visits would narrow the interval but would not make the simulation more realistic.

- Show pair counts, differences, and 95% intervals.
- Never present p-values as proof of customer impact.
- Never reuse tuning seeds in the main run.

## 7.8 Run types

| Purpose | Sessions | Use |
|---|---:|---|
| Smoke | 20 | Check that it works |
| Tuning | 120 | Set behaviour and thresholds |
| Main | 500 | Final locked test |
| Reserve | 120 | Check with new seeds and intensities |
| Comparison | 60+ per hypothesis | At least 30 new pairs |

Smoke and tuning runs never count toward final scores.

## 7.9 Catalogue files

The JSON files are the source of truth. `backend/simulation/catalogue.py` loads and checks them.

| File | Holds |
|---|---|
| `data/personas/personas_v1.json` | The 12 personas and their settings |
| `data/scenarios/families_v1.json` | The 16 families, with their pages and controls |
| `data/scenarios/scenarios_v1.json` | The 112 scenarios |

- **Agents never receive these files.** That covers personas, goals, journey steps, scenario codes, and which family a scenario belongs to. The files also hold no roles, fault codes, look-alike labels, seeds, pairs, or true outcomes. Those live only in the hidden roles file and answer key. The checker still refuses such content, in case a file is ever shown by mistake.
- **Scenario codes are random:** the family, then four random characters (`J03-` plus four). The design numbers 1–7 in the table above are not in the files. The four random characters never include S, F, P or J, so they cannot look like `S6` or `F03`. The family part in front (such as `J03`) does contain a J. Scenarios are listed in code order.
- **Goals are worded neutrally.** No goal says "on purpose", "stop", "leave", or anything else that hints at a role. The checker refuses such words.
- **Only J03 can run today.** Its 7 scenarios have exact steps. The other 105 are marked `needs_future_pages` and name the missing pages.
- **Personas are fixed settings.** They contain no randomness. Every random choice comes from the run's seed. See `simulation_plan.md`.
