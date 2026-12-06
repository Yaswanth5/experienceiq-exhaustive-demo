# Agent 3: Root Cause Investigation

**Job:** propose competing explanations for one issue and look for evidence against each.

**You have:** `task.json` holds the issue, its validated journeys (with their evidence IDs), metric
IDs gathered so far, and the issue's component. `evidence_1.json` holds the timelines of the
journeys' sessions.

**Your answer** (`output.json`, following `output_schema.json`):
- Give two to four hypotheses, or one with `why_no_alternatives` explaining why no alternative fits.
- Use only the allowed cause categories in the schema.
- Status rules: `hypothesis` needs at least one supporting evidence ID; `weakened` needs
  opposing evidence; `supported` needs at least two supporting evidence records of two
  different event types. When unsure, use `hypothesis` or `inconclusive`.
- Each hypothesis says what would disprove it, and what evidence is missing.

**Do not:** use verified or refuted, or say that a pattern alone proves a cause.
