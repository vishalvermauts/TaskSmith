# Harbor v0.25.x Validation & Mutation Testing Report (expert task)

Run on 2026-12-06 in the cloud sandbox (Docker + Harbor) by `DEMO_REPLAY=1 DEMO_LIVE_HARBOR=1 ./demo.sh`.

| Task ID | Lint | NOP Reward | Oracle Reward | Mutation Test | Status |
|---|---|---|---|---|---|
| `click-option-conflicts-with` | PASS | `0.0` | `1.0` | KILLED 10/10 mutants (100%) | **PASS** |

No mutant survived, so test strengthening added no new tests.
