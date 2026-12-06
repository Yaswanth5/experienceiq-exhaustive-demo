# Execution summary: demo V2

Branch `demo-v2` (local only; nothing pushed or published). Base `c21122e` (= `origin/main`).
Private `master` untouched. Every step is in `demo/v2/EXECUTION_LOG.md`.

## Milestones

| Milestone | Status | Evidence |
|---|---|---|
| D0 integrity guard | done | `f48aa20`; `tests/test_demo_integrity.py` (64 protected paths, 7 bindings, frozen V1 store) |
| D1 site, events, inventory, catalogue | done | `a0b59df`; 32 inventory items, 40 catalogue classes |
| D2 plan, runner, smoke | done | `2115804`; smoke run `RUN-LEAIKENSIL7OWQA3B76FQQ6J5R` 14/14 valid |
| D3 release 1.0 run and score | done | `e8a665d`; `RUN-YGXW4TC32GOAXT2MD7KPHTXWNS` 70/70 completed; 6/6 planted problems reproduced 4/4; 0 normal and 0/10 baseline hits; L3 look-alike fired S12 (reported) |
| D4 four-agent analysis | done (store version 4) | `17cd3fb`; 5 issues, all four stages, 13 proposed recommendations; versions 1-3 kept unchanged |
| D5 review dashboard | done; **human review pending** | `backend/demo_v2/dashboard.py`; no decision recorded |
| D6 release 1.1 and comparison | **not run: waits for human approval** | comparison code and tests ready |
| D7 report, video, tooling | done for release 1.0 | `20e63b2`; PDF, WebM video, `scripts/demo.ps1`, `docs/demo_guide.md`; full gate: pytest 1975 passed, 0 skipped; vitest 255 passed; typecheck and build OK |

## Agent execution and billing

- Authentication: `claude auth status` = `authMethod: claude.ai`, `apiProvider: firstParty`,
  `subscriptionType: pro`. No `ANTHROPIC_*` variable, API key or `apiKeyHelper` at any time.
- Separately billed API calls: none. Paid services: none.
- Genuine agent sessions: 32 recorded in `demo/v2/agents/sessions.jsonl` (42.6 minutes), plus 2
  earlier probe sessions that only wrote a test file. Model `claude-opus-5-5`.
- Usage limit: hit once (Claude Pro 5-hour limit during store version 3); the loop stopped itself.
- The loop was also stopped once by Claude Code for low system memory (store version 2).
- `notional_cost_usd_not_billed` in the session log sums to 22.54: Claude Code's own estimate,
  not a charge.

| Store version | Operator prompt | Accepted | Rejected | Outcome |
|---|---|---|---|---|
| 1 | plain | 0 | 2 | failed: number word "one" |
| 2 | + number-word rule | 1 | 7 | stopped (low memory); journeys broke the shared-pattern rule |
| 3 | + shared-pattern rule | 1 | 3 | stopped (usage limit); restricted words "income", "matched"; text over 500 characters |
| 4 | + full restricted vocabulary, limits, citation rules; correction diagnosis | 16 | 1 | complete, `awaiting_review` |

The validator, schemas, instructions and evidence pack were never changed. A validator-accepted
output is not independently verified.

## Agent-level result (offline, against the hidden plan)

Planted problems found: P1, P3, P4, P5, P6. Missed: P2 (the detection agent dismissed the cluster
that mixes P2 with the L2 look-alike). No false issue. 475 evidence IDs cited, none missing from
the pack.

## Artefacts

- Report: `demo/v2/submission/ExperienceIQ_Comprehensive_Demo_Report.pdf` (+ `.md`, `.html`)
- Narrated video (main): `demo/v2/submission/ExperienceIQ_End_to_End_Demo_Narrated.mp4`, 320.9 s,
  1280x720 H.264 + AAC narration (Windows' built-in "Microsoft Mark" voice and Windows' built-in
  media composition; nothing installed, no paid service). Verified by reading it back: speech in all
  16 scene windows, no narration over another screen, complete ending.
- Original silent video (unchanged): `demo/v2/submission/ExperienceIQ_End_to_End_Demo.webm`,
  139.8 s, WebM/VP8. Both scripts: `Demo_Video_Script.md`
- Inventory `demo/v2/inventory/`, catalogue `demo/v2/catalogue/`, plan and runs
  `demo/v2/simulation/`, evidence `demo/v2/evidence/`, scores `demo/v2/evaluation/`, agent stores
  `demo/v2/precomputed_outputs/`, workflow result `demo/v2/review/workflow_result.json`

## Not done

- Human review of the 13 recommendations (only a person can do it).
- Release 1.1 run, before/after comparison, and the final report and video update that follow it.
