# Demo V2 limitations

- Every visitor is a scripted synthetic browser with seeded variation. Reactions such as waiting
  longer when a loading notice is visible are modelled assumptions, not observed human behaviour.
- Four matched pairs per planted problem; no statistical significance is claimed.
- The evidence pack records the component as `unknown`, so different causes on the same page and
  rule share a cluster (the P2 ignored first click and the L2 re-click both land in
  `CL-financials-unknown-S02`).
- S08 cannot tell why a visit ended; requests left unfinished are recorded with status 0.
- Not observable with the current events: keyboard and focus problems, unknown addresses (broken
  links), redirects, state lost on reload, and whether content is clear.
- Network conditions are simulated with browser routes on one computer; Chromium only.
- Agent outputs were written in Claude Code sessions (subscription login, no API key) and are
  replayed; validation checks structure and references, not the quality of the reasoning.
- The candidate changes were prepared in code before review. They stay off for every visitor and
  are switched on only in a release 1.1 run, and only when a person has approved them.
- The planted problems and the candidate changes were designed by the same authors, so the
  before/after comparison tests the method, not independent product changes.
