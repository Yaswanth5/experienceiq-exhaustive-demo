# Test and integrity summary

Executed 2026-12-06 22:50-23:00 IST on revision `cba7fb2` (Windows, Python 3.12, Node 24, headless Chromium). Every result is copied from the tool's own summary line.

| Suite | Command | Result |
|---|---|---|
| Python (pytest -W error, full suite incl. Chromium browser tests) | `python -m pytest -W error` | 1981 passed, 1 failed, 0 skipped. The failure, test_ten_visits_behave_the_same, is a pre-existing intermittent race (request_end recorded before page_view on a fast load); it also failed 1 of 6 runs with the site source from before the T1-T4 changes, and passed 2 of 3 isolated reruns. Not fixed, not hidden. |
| Frontend unit tests (vitest) | `npx vitest run` | 258 passed (7 files) |
| Type check | `npx tsc --noEmit` | exit 0 |
| Production build | `npm run build` | built; 304.5 kB JS, 6.0 kB CSS |
| Release 1.1 browser tests (T1-T4) | `pytest tests/test_site_demo_v2.py` | 16 passed (5 new for T1, T2, T4) |
| Agent store integrity | `python -m backend.precomputed verify (v1-v4)` | all four store versions intact |
| Preserved historical artefacts | `sha256sum -c preserved_artifacts_sha256.txt` | 152 of 152 unchanged |
| Decision log | `review.read_log() + independent chain recomputation` | 13 entries, chain intact, T1-T4 only |

The one Python failure (`tests/test_site_first_click.py::test_ten_visits_behave_the_same`) is intermittent: on a fast load the statements request can end before `page_view` is recorded, so two of ten visits list the same events in a different order. It failed 1 of 6 runs with the site source from before the T1-T4 changes, so it is not caused by them. The test was not edited or skipped.
