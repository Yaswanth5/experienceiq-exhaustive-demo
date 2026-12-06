"""M4c orchestration: plain, typed Python that will run the four specialist agents.

Phase 1b holds only the contracts (contracts.py), the agent interface (agents.py) and the
per-call evidence tools (tools.py). There is no workflow, no validator and no model call yet.

Boundary:
- The orchestrator is trusted code and may use backend.analysis.access.EvidenceAccess.
- Agents never receive EvidenceAccess, the pack, the database or the filesystem. They receive
  only their task and an EvidenceTools facade limited to their role, run and view.
- Nothing here calls a model, reads an API key or opens a network connection. M4c has zero
  API billing: every agent in tests is a fake.
- Nothing here can approve a recommendation. Approval belongs to a separate, later service.
"""
