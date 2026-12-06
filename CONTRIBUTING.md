# Contributing to ExperienceIQ

Thank you for your interest. ExperienceIQ is an educational demonstration, so clear, small and well-tested changes are the most helpful.

## Ground rules

- Use only simulated or invented data. Never add real customer data, real company data, screenshots of real websites or anything that identifies a person.
- Do not add API keys, tokens or credentials anywhere, including tests and examples. The project makes no live model calls.
- Do not add the name or branding of any real company, exchange or organisation.
- Agents must never see hidden simulation data (`data/hidden/`, seeds, roles, pairs, personas, scenarios, friction codes or the answer key). Keep that separation in any change.
- Nothing may approve or deploy a recommendation automatically. A person reviews every output.

## Set up

Follow the quick starts in [README.md](README.md). You need Python 3.12 and Node.js 24.

## Before opening a pull request

Run every check and make sure the browser tests actually run (port 5174 must be free; they are skipped otherwise):

```powershell
.\.venv\Scripts\python.exe -m pytest -W error
cd frontend\site; npm run typecheck; npm test; npm run build
```

If you change anything under `backend/precomputed/instructions/`, the agent output models in `backend/orchestration/contracts.py`, or `backend/orchestration/validation.py` or `numbers.py`, stored agent outputs no longer match their task keys. Do not edit files under `demo/precomputed_outputs/` or `demo/evidence/` by hand: they are bound together by hashes. Produce new outputs into a new store version instead (see [docs/precomputed_agent_outputs.md](docs/precomputed_agent_outputs.md)), and run `python -m backend.precomputed verify` for the stored demo.

## Pull requests

- Keep one logical change per pull request, with tests.
- Use short, clear commit messages, for example `feat(analysis): add S13 rule` or `docs: explain evidence views`.
- Update the documentation and its built/planned status labels when behaviour changes.
- Describe what you tested and anything you could not test.

## Reporting problems

Use GitHub issues for bugs and ideas. For security problems, follow [SECURITY.md](SECURITY.md) instead of opening a public issue.

By contributing, you agree that your contributions are licensed under the [Apache License 2.0](LICENSE).
