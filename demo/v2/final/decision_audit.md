# Decision audit (human review, 2026-12-06)

Recorded by the project owner's written instruction through `review.append_decision` (script `demo/v2/review/record_decisions_2026-12-06.py`); the same validated, append-only, hash-chained path the dashboard uses.

- Log: `demo/v2/review/decisions.jsonl`, 13 entries; hash chain recomputed independently: intact.
- Workflow result: `demo/v2/review/workflow_result.json`, sha256 `bb930cd9f4543d1ecbb700f7495fc578803adaa6cc2a37aeb2daf0c5a7ae59bd`.
- Approved prepared changes: T2 keep_selection, T1 loading_feedback, T3 name_search, T4 notice_in_flow. No other change can be switched on.
- Reject and needs-more-evidence decisions name no change (enforced by `append_decision`).

| Seq | Rank | Recommendation | Hypothesis status | Decision | Prepared change | Reason | Line hash |
|---|---|---|---|---|---|---|---|
| 1 | 1 | REC-001: Keep the notice banner clear of the home financials call-to-action | supported | approve | T4 | Viewport-cover and banner-click events appear across the primary visits. Moving the notice into the page flow (T4) is a reasonable controlled change, but the banner and call-to-action bounds and the click coordinates are still missing. Validate with overlap measurements and click and transition records. | `94b3f1ed333f14b0` |
| 2 | 2 | REC-006: Return close company results for longer or reworded home searches | supported | approve | T3 | Repeated searches followed by a result and an opened result support investigating search matching (T3). Query text and catalogue matching are missing, so test the matching change and the relevance of results rather than assuming every empty result was a defect. | `e53d8b8e139b92bd` |
| 3 | 3 | REC-016: Keep chosen financials filters across in-app navigation | supported | approve | T2 | Several visits show statement-choice changes followed by state_loss and further choice changes. Keeping the choices (T2) is a reasonable change. Validate restoration across in-app navigation, company changes and fresh visits. | `cd44fde3670f3619` |
| 4 | 7 | REC-021: Show a clear wait state and a retry path for the financials data request | hypothesis | approve | T1 | The statements request ends without success in the struggling visits, while contrast visits show success and later goal events. Loading feedback (T1) is reasonable to test, but request duration and the actual screen state remain unknown. | `702deb86d55209a0` |
| 5 | 4 | REC-003: Record banner state changes before acting on intent | inconclusive | needs_evidence | - | Banner state transitions are not recorded; first determine whether the repeated clicks are intended behaviour. | `153fbe83ffa97a64` |
| 6 | 5 | REC-011: Investigate and stabilise the export route on the financials page | supported | needs_evidence | - | Server-side export logs and error details are missing. This is an investigation and instrumentation item, not a prepared change. | `aeda3feac79701ac` |
| 7 | 6 | REC-017: Define and signal filter behaviour when a company is reopened from search | hypothesis | needs_evidence | - | The intended statement-choice behaviour after reopening the company from search is not defined yet. | `07d3a1fb471174ed` |
| 8 | 8 | REC-002: Give the notice banner a clear, responsive dismiss control | inconclusive | needs_evidence | - | The existing banner response and dismiss behaviour need to be inspected first. | `52011f7790559d98` |
| 9 | 9 | REC-008: Record query text before acting on the series of searches | inconclusive | needs_evidence | - | Query text is not available; any query logging would first need a privacy review. | `40d859ff93989ff8` |
| 10 | 10 | REC-012: Show a clear message and retry option after a failed export | hypothesis | needs_evidence | - | The existing export error feedback must be inspected before adding another message. | `d8a02212deaa66ad` |
| 11 | 11 | REC-022: Record why the financials data request ends, to separate exit aborts from failures | hypothesis | needs_evidence | - | Request aborts need to be distinguished from server failures and intentional exits. | `62f0bdeb6cd4f5c4` |
| 12 | 12 | REC-007: Show a clear searching state on the home search (low priority) | weakened | reject | - | The slow-search hypothesis is weakened by the existing search-result and UI-response events, which show small recorded delays. | `5f3bf303a750b8c9` |
| 13 | 13 | REC-018: Add response logging for the financials nav link on the help page | weakened | reject | - | Existing navigation-response and statements-request evidence weakens the hypothesis that the help-page navigation link fails to respond. | `16218cd2ca468e57` |
