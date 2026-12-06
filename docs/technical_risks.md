# 14. Technical Risks

H = high. M = medium. L = low.

| ID | Risk | Chance | Harm | Plan | Warning sign |
|---|---|---|---|---|---|
| R01 | We build both problem and detector | H | H | Hidden answers, decoys, reserve run, clear limits | Nearly perfect scores |
| R02 | Agents sound sure without proof | H | H | Status gate, evidence, human checks | Strong words, weak sources |
| R03 | A real citation does not support the claim | M | H | Manual claim review | Many partial matches |
| R04 | Hidden clues reveal answers | M | H | Isolation tests, random IDs, shuffled order | One field predicts friction |
| R05 | Too few pairs to see small effects | H | M | Wide intervals; claim only large effects | Interval crosses limit |
| R06 | Tracker misses or changes behaviour | M | H | Gap checks; tracker on/off test | Missing events |
| R07 | Browser timing varies | H | M | Repeat plans, not exact times | Failures under load |
| R08 | Windows event loop conflicts with SDK | M | M | Separate workers; early test | `NotImplementedError` |
| R09 | SQLite write lock | M | M | One event writer, WAL, short writes | Many busy retries |
| R10 | Model or SDK changes | M | M | Lock versions; output tests; replay | Output shape changes |
| R11 | Cost exceeds plan | M | M | Limits, alert, small first run | Over US$0.40 per call |
| R12 | Data gives agents hidden instructions | M | H | Limited text; no write or web tools | Output follows event text |
| R13 | Git captures secrets or `.venv` | H | H | Ignore rules first; scan staged files | Huge first commit |
| R14 | Scope is too large | H | H | Thin path first; cut optional work | M2 takes over 8 days |
| R15 | Name or design causes confusion | M | H | Generic public name (ExperienceIQ); original design; labels | Viewer thinks it belongs to a real company |
| R16 | Replay looks live | M | M | Permanent mode label | Missing label in screenshot |
| R17 | Personas create stereotypes | M | M | Use behaviour settings; review wording | Claims about a whole group |
| R18 | Pandas 3 differs from older examples | M | M | Build for installed version; fixed examples | Data type or copy warnings |
| R19 | Spaces or long Windows paths break tools | M | L | `pathlib`, quoted commands, path test | Works only in another folder |
| R20 | Agent input becomes too large | M | M | Summaries, 100-event pages, samples | Turns or cost rise |

## 14.1 First checks

1. Run the Agent SDK from a Windows worker with no built-in tools.
2. Run 50 short Playwright visits. Measure time, memory, and lost events.
3. Try to predict friction from agent-visible IDs and metadata. It should fail.
4. Compare visits with tracking on and off.
5. Work through one issue by hand before building agents.

## 14.2 Open questions

| Question | Default until answered |
|---|---|
| May public work use a real company's name? | Decided: no. The public name is ExperienceIQ, with no third-party names |
| What are the deadline and team size? | One person; 49–64 days |
| Is a Claude credential and US$20 run budget approved? | No live calls; use fake calls in tests |
| Is a Python orchestrator acceptable? | Yes; exactly four model agents |
| Is demo-level answer isolation enough? | Yes; local use only |
| Who will be the independent approver? | Two labelled demo accounts |
| Which Git branch is primary? | Do not rename until agreed |
| Must real users review results? | No; that needs a separate study |
