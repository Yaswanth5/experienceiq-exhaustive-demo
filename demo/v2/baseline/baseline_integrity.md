# D0 baseline integrity record

Recorded: 2026-12-06T00:05:15Z (UTC)

## Git

- Started from branch `main` at `c21122e0cd85d141c199ae1c048d7a218a81ae1f`; `origin/main` at `c21122e0cd85d141c199ae1c048d7a218a81ae1f`.
- Private `master` at `01e4e2a8f6509763ef5eae79a83d1c351e64d518` (never modified or pushed).
- Work happens on the local branch `demo-v2`, created from `main`. Nothing is pushed.
- Untracked at start: `demo/precomputed_outputs/RUN-XTG2WNKJVYT5R7R5N2LHGVIYYO/` (empty local store, left untouched).

## Protected V1 demo

- 64 protected paths match commit c21122e byte for byte (`tests/test_demo_integrity.py`).
- All 7 stored invocations carry the live instruction, output-schema and validator hashes.
- `verify` reports "Store intact"; `replay` gives `awaiting_review`, 1 issue, 7 calls; no database module is imported and the store is unchanged.
- pydantic 2.14.4 and pydantic-core 2.50.5, equal to `requirements.lock`.

## Backup

- `<home>/eiq-backups/nasdaq-experienceiq-20261205T211131Z/`: 14,439 files, 0 changed, 0 missing, 0 new against its SHA-256 manifest.

## Local databases (file bytes hashed only; never opened)

```
8a0df65ae8a2a8279d2f5d6b01e147436f66d5b2f87eb365bf9f1059ff47d775 *data/experienceiq.sqlite
fd4c9fda9cd3f9ae7c962b0ddf37232294d55580e1aa165aa06129b8549389eb *data/experienceiq.sqlite-shm
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 *data/experienceiq.sqlite-wal
aa223b064cd7f63979be373621cfbdad48f27a075a0522a7fa87a8f7d1d486b2 *data/m4d_synthetic_v1.sqlite
dded2d50e36189b220c7ecee93b3bc47f34238289f3a5103faa6c66ad5e12a6e *data/m4d_synthetic_v1.sqlite-shm
ce96e9347d3af1d1b74a58dd15deffe8f3ca707e8a25631fcb3364324dcc872f *data/m4d_synthetic_v1.sqlite-wal
aa223b064cd7f63979be373621cfbdad48f27a075a0522a7fa87a8f7d1d486b2 *data/m4d_synthetic_v2.sqlite
fd714a1a14e686427b8c3e3598f76ff0d18d699a1226ad16f867fe3262f35f8a *data/m4d_synthetic_v2.sqlite-shm
bc8651607dbe398f5e5b1198b483531d9511b60a263e190b31e5b491db623eb6 *data/m4d_synthetic_v2.sqlite-wal
39deaa6b39c2b5474238d1f19f460650146d75e3019de4376af7ba66f911ef85 *data/smoke_copy.sqlite
fd4c9fda9cd3f9ae7c962b0ddf37232294d55580e1aa165aa06129b8549389eb *data/smoke_copy.sqlite-shm
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 *data/smoke_copy.sqlite-wal
9cc91f7fd5864520766ff645363364bcac43f4a259c6a62c7b638d042e20e72e *data/backups/experienceiq_pre_m1.sqlite
fd4c9fda9cd3f9ae7c962b0ddf37232294d55580e1aa165aa06129b8549389eb *data/backups/experienceiq_pre_m1.sqlite-shm
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 *data/backups/experienceiq_pre_m1.sqlite-wal
8cf05fd33002fd8f65a1b34c42c7c2111eb0e4da57d235b75f786c64d9d2d4e8 *data/backups/experienceiq_pre_m2.sqlite
fd4c9fda9cd3f9ae7c962b0ddf37232294d55580e1aa165aa06129b8549389eb *data/backups/experienceiq_pre_m2.sqlite-shm
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 *data/backups/experienceiq_pre_m2.sqlite-wal
```
