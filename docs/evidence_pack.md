# Evidence pack (M4a)

The evidence pack is a read-only, repeatable summary of one stored run: data quality, metrics, rule-made signals and the stored events behind each of them. It is built for the four agents, which are planned and do not exist yet.

Code: `backend/analysis/`. Tests: `tests/test_analysis_*.py`.

## 1. Build one

```powershell
python -m backend.analysis.pack RUN-ID
```

- **Database:** the configured one (`EIQ_DATABASE_PATH`, or `data/experienceiq.sqlite`).
- **Output:** `output/evidence/<RUN-ID>-<UTC time>.json`. The `output/` folder is ignored by Git.
- **Never overwrites.** It refuses to write over an existing file, and refuses any other folder.
- **Refuses bad input:** a malformed run ID, an unknown run, or a missing database file. It never creates a database.

## 2. Read-only

- **Read-only connection.** The database is opened with SQLite's read-only mode and `query_only`, so SQLite itself refuses any write. Attaching other database files is blocked.
- **One snapshot.** All reads happen in one read transaction, so a run that is still receiving events gives a consistent pack.
- **Side files.** To read a database in WAL mode, SQLite may create the empty `-wal` and `-shm` side files it needs. No data is written: the database file and every record stay the same, and tests check this.
- **No hidden code.** The analysis imports nothing from `backend.simulation`, `backend.evaluation` or `backend.api`.
- **Refused databases.** Every path is resolved against the project folder, as the API settings do, and then checked by `check_database_path` in `backend/analysis/reader.py`. It refuses:
  - any file whose name contains "answer key" in any spelling, such as `answer_key`, `Answer-Key` or `answerkey`;
  - the evaluation database `evaluation.sqlite`;
  - the answer-key path set in `EIQ_EVAL_ANSWER_KEY_PATH` or `.env.evaluation`, whatever it is called. Only that one setting is read.

  The check runs inside `read_only_engine`, so neither a direct caller nor `analyse(database=...)` can skip it. Ordinary names such as `answers.sqlite` or `smoke_copy.sqlite` are allowed.

  **This is defence in depth, not a security boundary.** A renamed copy of the answer key, not named in any setting, would pass. The check stops mistakes, not someone with access to the files.

## 3. What is in a pack

| Part | Holds |
|---|---|
| `pack_sha256` | Hash of the pack without `generated_at`. The same stored data always gives the same hash. |
| `run` | Run ID, data class, issued, stored and no-event sessions, events, devices |
| `limitations` | Fixed sentences on what the data cannot show |
| `rules` | S01-S12: source text, the exact implementation, and every assumption |
| `quality` | Valid, incomplete and invalid counts; no-event sessions; gaps, dropped, duplicates, rejections, timeouts; one row per session |
| `views` | Three views, each with metrics, signal clusters and per-session severity |
| `evidence` | One entry per referenced event |

**Evidence IDs** have the form `EV:<session_id>:<seq>`, for example `EV:SES-ABC123:000007`. Each points at exactly one stored event, and the entry repeats its `event_id`. Every metric and every signal result lists the evidence IDs behind it.

**Metric IDs** are fixed names, such as `MET-SEARCH-ZERO-RESULT-RATE`.

## 4. The three views

| View | Sessions | Events |
|---|---|---|
| `all_observed` | All stored sessions | All stored events |
| `without_direct_symptoms` | All stored sessions | All except `state_loss` and `viewport_cover`, which show a symptom directly (`event_dictionary.md` section 5.6) |
| `valid_only` | Only sessions whose quality is valid | All their events. A comparison view. |

Quality sits outside the views. It always uses every stored event, because removing events would create false gaps.

## 5. Which sessions count

| Metric kind | Rule |
|---|---|
| Descriptive counts | Every observed event. Marked `lower_bound` when some counted session could be missing events. |
| Values the tracker measured (load, delay, latency, duration, shift score) | Every observed value. Median and middle 50%, with n. |
| Follow-up shares (click response, result open, form start to submit) | A starting event counts only if the rest of its session is fully observed up to a recorded end. Others are listed as excluded. |
| Sessions with X (goals) | A session counts as "no" only if it is fully observed. Otherwise it is `unknown` and left out of the denominator. |
| Journeys | Only fully observed sessions. Others are counted as unknown. |
| End reasons | As recorded. No `session_end` is `unknown`, not failed. Issued sessions with no events are `unknown_no_events`. |

**Fully observed** means: a session start, a recorded session end, and no possible loss between them. A possible loss is any of:
- a missing sequence number (the tracker gives a dropped event a number, so drops show as gaps);
- a sequence conflict;
- an event refused for a bad sequence number;
- conflict details that were cut short;
- the clock going backwards.

Statuses:
- `observed`: there was data to measure.
- `not_observed`: no qualifying events at all.
- `unknown`: there were events, but none could be used.

Values from fewer than 20 sessions are marked `small_sample`. There are no confidence or certainty scores.

## 6. Signal rules

The rules come from `component_architecture.md` section 3.4. The pack's `rules` section repeats each rule's source text, the exact implementation and its assumptions.

- **Hit or not assessable.** A rule that needs something to be absent reports `not_assessable` when the stored data could hide it. A not-assessable result is never counted as a hit.
- **A missing end blocks some rules.** For S01 and S02, evidence can be recorded after the pattern, so a session without a recorded end can never give a hit.

**Assumptions where the source text is not specific:**

| Rule | Assumption |
|---|---|
| All | "Within N s" includes N; "over N" excludes it. |
| S01 | Same page and same element. Only a linked `content_change` or `navigation` response is a useful change; a page view or reload alone is not. |
| S02 | A response counts if it is linked to the click with `delay_ms` ≤ 1500. A request counts if it started (`mono_ms - duration_ms`) within 1500 ms of the click, even if it ended later. |
| S03 | Three searches in total, each differing from the previous one in token or length. |
| S05 | "Interactions" are click, tab change, filter change, search submit, result open, form start, form submit and download attempt. Scrolling is not an interaction. |
| S06 | Three complete round trips (A, B, A, B, A, B, A), with the six moves inside 3 minutes. |
| S08 | The wait is timed at the event that reports it. |
| S09 | 300 px applies to accumulated same-direction scroll segments, because samples are throttled. Both segments around a change must be over 300 px. |
| S10 | Includes repeated request failures (status 0 or ≥ 400) on the same route. |
| S11 | The list of "errors" is the pack's own. A not-assessable dead click cannot trigger it. |
| S12 | "After navigation or sign-in" is not checked: no event records a sign-in. |

**Clusters** group results by page, component and rule (`agent_specifications.md` section 8.2).
- `component` is taken only from an approved event field. No rule uses such a field today, so it is `unknown`.
- The element IDs are listed in each cluster, with their counts.
- S06 involves two pages: its `page_id` is `multiple`, and `pages` lists both.

## 7. Severity

Severity follows the table in `component_architecture.md` section 3.4, applied per session. It counts only rule types with at least one hit.

| Severity | When |
|---|---|
| none | No hits |
| low | One type, or only S05 and S09 |
| medium | Two types, except S05 and S09 alone |
| high | Three or more types |

**The unmet-goal condition can't be judged.** "Two types followed by an unmet visible goal" would also be high, but it needs the visitor's intended goal, which is not available. It is always listed as unassessed.

`severity_status` is `partial` when:
- a session has two types, so the unmet-goal condition is unassessed;
- or any rule was not assessable in that session.

Severity is a warning level, not proof of harm.

## 8. Limits

- **Many events aren't sent yet.** The Veridane site sends no search, form, download, request, layout-shift, cover or lost-choice events. Those metrics show `not_observed` on real runs; tests cover them with stored test events.
- **Symptoms, not causes.** Signals describe observed patterns. Nothing in the pack measures cause and effect.
- **Nothing is inferred** about visitor intent, emotion, persona or scenario. `goal_visible` means visible, not understood or successful. `left` is how a visit ended, not why.
- **Thresholds are untuned.** They are the starting values from the source, not tuned on a separate run.
- **No API or interface.** There is no API endpoint or dashboard for packs yet, and no agent reads them yet.
