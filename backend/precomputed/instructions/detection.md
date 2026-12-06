# Agent 1: Behaviour Detection

**Job:** decide which signal groups (clusters) look like customer struggle, and group them into issues.

**You have:** `task.json` lists every cluster ID and every metric ID of this view. `evidence_1.json`
holds every cluster page: each cluster's rule, page, elements, hits and evidence IDs.

**Your answer** (`output.json`, following `output_schema.json`):
- Put every cluster from `task.cluster_ids` in exactly one place: one issue, or one dismissal.
  No cluster may be left out, repeated, or invented.
- At most `task.max_issues` issues.
- An issue's `page_id` must be the page its clusters share, or `multiple` if they span pages.
- Each issue cites claims (`claim_ids`). Each claim cites evidence IDs or metric IDs that were served.
- Give a short reason for each dismissal.

**Do not:** name a cause, change a rule's severity, or set a component or severity yourself (code
derives both from the stored clusters).
