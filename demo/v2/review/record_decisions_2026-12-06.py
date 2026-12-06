"""Records the reviewer's 13 decisions (given in writing by the project owner on 2026-12-06).

The owner chose to have these recorded programmatically instead of through the dashboard. Each line
goes through backend.demo_v2.review.append_decision, the same validated, append-only, hash-chained
path the dashboard uses; the JSONL file is never edited directly. Run once:

    python demo/v2/review/record_decisions_2026-12-06.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from backend.demo_v2 import review  # noqa: E402

DECISIONS = [
    ("REC-001", "approve", "notice_in_flow",
     "Viewport-cover and banner-click events appear across the primary visits. Moving the notice into the page flow (T4) is a "
     "reasonable controlled change, but the banner and call-to-action bounds and the click coordinates are still missing. "
     "Validate with overlap measurements and click and transition records."),
    ("REC-006", "approve", "name_search",
     "Repeated searches followed by a result and an opened result support investigating search matching (T3). Query text and "
     "catalogue matching are missing, so test the matching change and the relevance of results rather than assuming every "
     "empty result was a defect."),
    ("REC-016", "approve", "keep_selection",
     "Several visits show statement-choice changes followed by state_loss and further choice changes. Keeping the choices (T2) "
     "is a reasonable change. Validate restoration across in-app navigation, company changes and fresh visits."),
    ("REC-021", "approve", "loading_feedback",
     "The statements request ends without success in the struggling visits, while contrast visits show success and later goal "
     "events. Loading feedback (T1) is reasonable to test, but request duration and the actual screen state remain unknown."),
    ("REC-003", "needs_evidence", None, "Banner state transitions are not recorded; first determine whether the repeated clicks are intended behaviour."),
    ("REC-011", "needs_evidence", None, "Server-side export logs and error details are missing. This is an investigation and instrumentation item, not a prepared change."),
    ("REC-017", "needs_evidence", None, "The intended statement-choice behaviour after reopening the company from search is not defined yet."),
    ("REC-002", "needs_evidence", None, "The existing banner response and dismiss behaviour need to be inspected first."),
    ("REC-008", "needs_evidence", None, "Query text is not available; any query logging would first need a privacy review."),
    ("REC-012", "needs_evidence", None, "The existing export error feedback must be inspected before adding another message."),
    ("REC-022", "needs_evidence", None, "Request aborts need to be distinguished from server failures and intentional exits."),
    ("REC-007", "reject", None, "The slow-search hypothesis is weakened by the existing search-result and UI-response events, which show small recorded delays."),
    ("REC-018", "reject", None, "Existing navigation-response and statements-request evidence weakens the hypothesis that the help-page navigation link fails to respond."),
]  # fmt: skip


def main() -> int:
    if review.DECISIONS.exists() and review.read_log():
        print("The decision log already has entries; refusing to record the same decisions twice.")
        return 1
    flow = json.loads(review.WORKFLOW.read_text(encoding="utf-8"))
    workflow_sha256 = review.sha256_bytes(review.WORKFLOW.read_bytes())
    recs = {p["recommendation_id"]: p["recommendation"] for r in flow["issues"] for p in r["recommendations"]}
    if set(recs) != {d[0] for d in DECISIONS} or len(DECISIONS) != 13:
        print("The decisions do not cover exactly the 13 recommendations of the current workflow result.")
        return 1
    for rec_id, decision, improvement, note in DECISIONS:
        entry = review.append_decision(workflow_sha256=workflow_sha256, recommendation_id=rec_id, recommendation=recs[rec_id],
                                       decision=decision, improvement=improvement, note=note)  # fmt: skip
        print(f"{entry['seq']:>2} {rec_id} {decision:15} {improvement or '-':17} {entry['line_sha256'][:12]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
