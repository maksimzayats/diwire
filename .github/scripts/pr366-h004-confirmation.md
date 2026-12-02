# PR 366 H004 confirmation

Recorded before dispatch on 2026-12-02 UTC. This is one attempt.

- Base: `6cdb1353e05c6760f4848bd0ff4a465bcba01b92`.
- Candidate: `315d4f2edd02940b247446dc868e03d5c1aa85a4`.
- Runner: one GitHub-hosted Ubuntu 24.04 x86_64 VM, one process at a time, with the process pinned to the highest initially available logical CPU to keep it off CPU 0 when another CPU is available. Record host, original CPU affinity and selected CPU.
- Runtime and workload: GIL-enabled CPython 3.14.10 with the shared locked dependencies, the pinned #322 proof harness, 32 reverse-registered consumers, 16 independent resource registrations per measured round, and the original setup, teardown, iterations, warmups and rounds.
- Calibration: three alternating identical-source process pairs. Absolute paired median throughput effect must be at most 3%.
- Confirmation: exactly seven fresh-process alternating base/candidate pairs. The minimum median throughput gain is 5%. At least six of seven pairs must improve, the paired bootstrap 95% lower bound must be above zero, and every primary process must have a raw-round coefficient of variation of at most 10%. The existing broader H004 compile screen must also pass its 5% regression bound.
- The complete 57-cell canonical comparison for these exact inputs is retained in run 46933032401. It passed its 5% regression bound with a worst DIWire paired median of -3.91%. This confirmation does not replace it.
- Retain all results, including the previous failed stability gate and all raw rounds from this attempt. A failed threshold, setup failure or missing result blocks the merge. There is no further attempt under this plan. Fresh standard PR CI on the current head and base is a separate gate.

Previous run and evidence: https://github.com/maksimzayats/diwire/actions/runs/46933032401
