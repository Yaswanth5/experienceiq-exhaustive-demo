# 9. Dashboard Specification

## 9.1 Always visible

A top banner says **SIMULATED DATA — not real customer data**. It also shows run name, seed, live or replay mode, and valid session count. Exports carry the same label.

## 9.2 Screens

| Screen | Question | Main parts |
|---|---|---|
| Overview | What needs attention? | Run health, top issues, funnel, review count |
| Runs | What ran? | Start, progress, settings, failures |
| Funnel | Where do visits stop? | Steps, device filter, count, interval |
| Issues | What patterns were found? | Severity, reach, signals, evidence |
| Journey Explorer | What happened? | Timeline, ordered playback, contrasts |
| Root Cause | What might explain it? | Alternatives, evidence for and against |
| Recommendations | What should we consider? | Rank, uncertainty, risk, test |
| Approval Queue | What needs a decision? | Evidence checklist, choices, reason |
| Evaluation | What did the system get right? | Hits, misses, false alarms, decoys |
| Audit | How was this made? | Models, prompts, costs, history |

Journey playback is an event list with diagrams, **not** a screen recording.

## 9.3 Key metrics

| Metric | Formula |
|---|---|
| Visible completion | Valid sessions with `goal_visible` ÷ valid sessions with an observable goal |
| Funnel step rate | Sessions reaching next step ÷ sessions reaching prior step |
| Friction signal rate | Sessions with a medium or high signal ÷ valid sessions |
| Recovery rate | Struggling sessions that later show success ÷ struggling sessions with an observable goal |
| Time to goal | Median time to `goal_visible`, completed sessions only |
| Data completeness | Valid sessions ÷ planned sessions |

A struggling session has a medium or high signal.

Show counts beside every rate. If fewer than 20 valid sessions remain, hide the percentage and say "too few sessions." Show the middle 50% range beside a median.

Some goals, such as reading a price, leave no certain success event. Mark these `unknown`, not failed. True success appears only on Evaluation.

## 9.4 Example funnels

| Goal | Steps |
|---|---|
| Watchlist | Company → Add → Sign in if needed → Choose list → Saved |
| Alert | Form → Enter rule → Submit → Saved |
| Registration | Open → Start → Submit → Created |
| Download | Open → Choose → Attempt → Completed |
| Screener | Open → Filter → Results → Company |

Optional steps do not count as drop-off when they are not needed.

## 9.5 Recommendation ranking

```text
score = reach × impact × confidence ÷ effort
```

| Part | Source | Scale |
|---|---|---|
| Reach | Affected valid sessions ÷ valid sessions in that family | 0–1 |
| Impact | Agent suggestion; human can revise | 1–5 |
| Confidence | Current cause status | `hypothesis` .3; `inconclusive` .2; `supported` .6; `verified` .9 |
| Effort | Rough UX effort; human can revise | 1–5 |

**Example:** .35 × 4 × .6 ÷ 2 = **.42**. The highest possible score is 4.5.

`weakened` and `refuted` causes do not enter the ranked queue. Ties sort by reach, then ID. A person may change the order by recording a reason.

This is a planning score, not business value. Reach depends on our chosen session mix, so it does not show real-world reach.

## 9.6 Approval states

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> pending_review: check and submit
  pending_review --> approved: approve
  pending_review --> rejected: reject
  pending_review --> changes_requested: request changes
  changes_requested --> superseded: new version
  approved --> withdrawn: withdraw
  approved --> superseded: new version
```

A new version begins at `draft`. Agent drafts are submitted automatically only if all checks pass. Rejected, withdrawn, and superseded versions are final. Every human decision needs a reason.

**Approved means accepted for planning.** It does not mean built or released.

A person cannot approve their own version. Two demo accounts can test this rule, but do not prove that two people took part.

## 9.7 Design rules

- Put the conclusion first and details one click away.
- Use text and an icon with every status colour.
- Show loading, empty, partial, error, and outdated states.
- Support keyboard use, clear focus, and 200% zoom.
- Give each chart a plain title and table view.
- Show agent failures and rejected claims.
- Use an original look, with no third-party logos or copied layout.
