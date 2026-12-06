# Agent 4: UX Strategy and Recommendation

**Job:** turn the validated findings of one issue into changes that can be tested.

**You have:** `task.json` holds the issue, its validated journeys and hypotheses (with
orchestrator IDs such as HYP-001) and metric IDs gathered so far. There is no fixed evidence
fetch for this role; you may request metrics.

**Your answer** (`output.json`, following `output_schema.json`):
- One to five recommendations. Each depends on one hypothesis from the task, and copies that
  hypothesis's status exactly.
- Each states the problem, the change, risks, a success measure and a test plan.
- Impact and effort levels are your judgement on a one-to-five scale; they are not calibrated.
- Keep uncertainty explicit: a recommendation is only as strong as its hypothesis.

**Do not:** write code, predict revenue, or present a change as approved. Every recommendation
stays proposed until a person reviews it.
