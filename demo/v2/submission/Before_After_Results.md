# Before / after: release-1.0 vs release-1.1

Same plan, units and seeds in both runs. Results hold only for the modelled synthetic visitors, not real people.

Changes switched on after review: keep_selection, loading_feedback, name_search, notice_in_flow.

| Problem | Change | Rule | Problem visits with rule (before -> after) | Normal visits with rule | Goal reached (problem) | Pairs | Verdict | Why |
|---|---|---|---|---|---|---|---|---|
| P1 Slow statements, no loading feedback | loading_feedback | S08 | 4/4 -> 0/4 | 0/4 -> 0/4 | 0/4 -> 4/4 | 4 | **improved** | signal at most half as often, normal visits not worse, cause applied, goal not lower |
| P2 First tab click ignored | none | S02 | 4/4 -> 4/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **persisted** | the signal fell by less than half |
| P3 Statement choices lost after visiting Support | keep_selection | S12 | 4/4 -> 0/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **improved** | signal at most half as often, normal visits not worse, cause applied, goal not lower |
| P4 Search by company name finds nothing | name_search | S04 | 4/4 -> 0/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **improved** | signal at most half as often, normal visits not worse, cause applied, goal not lower |
| P4 Search by company name finds nothing | name_search | S03 | 4/4 -> 0/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **improved** | signal at most half as often, normal visits not worse, cause applied, goal not lower |
| P5 Notice layer covers the main button on phones | notice_in_flow | S02 | 4/4 -> 0/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **improved** | signal at most half as often, normal visits not worse, cause applied, goal not lower |
| P5 Notice layer covers the main button on phones | notice_in_flow | S01 | 4/4 -> 0/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **improved** | signal at most half as often, normal visits not worse, cause applied, goal not lower |
| P6 CSV export fails silently | none | S10 | 4/4 -> 4/4 | 0/4 -> 0/4 | 4/4 -> 4/4 | 4 | **persisted** | the signal fell by less than half |

## Regressions (normal, look-alike and baseline visits)

None: no rule fired after the change where it had not fired before.

Data quality before {'valid': 70, 'incomplete': 0, 'invalid': 0, 'no_events': 0}, after {'valid': 70, 'incomplete': 0, 'invalid': 0, 'no_events': 0}. End reasons {'before': {'completed': 62, 'left': 8}, 'after': {'completed': 66, 'left': 4}}.


Counts over the same plan units in both runs; synthetic visitors only; no significance claimed.

Before `RUN-YGXW4TC32GOAXT2MD7KPHTXWNS` (1106 events in the pack); after `RUN-5FOFQBPFX4UVD3PUW6F4DG6EA2` (1052 events); changes on after review: keep_selection, loading_feedback, name_search, notice_in_flow.

| Change | Measure | Visits | Before | After | Change | Relative |
|---|---|---|---|---|---|---|
| T4 notice (P5 problem visits) | viewport_cover events over the main button | 4 | 4 | 0 | -4 | -100% |
| T4 notice (P5 problem visits) | clicks caught by the notice layer | 4 | 12 | 0 | -12 | -100% |
| T4 notice (P5 problem visits) | clicks that reached the main button | 4 | 0 | 4 | +4 | n/a |
| T4 notice (P5 problem visits) | visits that reached Financials | 4 | 4 | 4 | +0 | +0% |
| T3 search (P4 problem visits) | searches submitted | 4 | 16 | 4 | -12 | -75% |
| T3 search (P4 problem visits) | searches with no result | 4 | 12 | 0 | -12 | -100% |
| T3 search (P4 problem visits) | searches with a result | 4 | 4 | 4 | +0 | +0% |
| T3 search (P4 problem visits) | results opened | 4 | 4 | 4 | +0 | +0% |
| T2 choices (P3 problem visits) | state_loss events | 4 | 4 | 0 | -4 | -100% |
| T2 choices (P3 problem visits) | statement or period changes | 4 | 16 | 8 | -8 | -50% |
| T1 loading (P1 problem visits) | statements requests that succeeded (200) | 4 | 0 | 4 | +4 | n/a |
| T1 loading (P1 problem visits) | statements requests ended without success | 4 | 4 | 0 | -4 | -100% |
| T1 loading (P1 problem visits) | visits that saw the loading notice (runner) | 4 | 0 | 4 | +4 | n/a |
| T1 loading (P1 problem visits) | visits that gave up waiting (runner) | 4 | 4 | 0 | -4 | -100% |

## Goal reached and visits completed, by role

| Role | Visits | Goal before | Goal after | Completed before | Completed after |
|---|---|---|---|---|---|
| problem | 24 | 20 | 24 | 20 | 24 |
| normal | 24 | 24 | 24 | 24 | 24 |
| lookalike | 12 | 0 | 0 | 8 | 8 |
| baseline | 10 | 0 | 0 | 10 | 10 |

## Regressions

None.
