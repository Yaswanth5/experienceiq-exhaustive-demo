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
