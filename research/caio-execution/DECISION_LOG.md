# Wysh AI — CAIO Decision Log

Autonomous engineering decisions made under delegated authority. Updated after each meaningful decision boundary.

Current integration branch: `feat/p0-p8-consolidation` @ `89ff150`

## DL-001 — Work on integration baseline `feat/p0-p8-consolidation` @ `89ff150`

Decision: Execute all P0–P20 work from the `feat/p0-p8-consolidation` integration baseline (current HEAD `89ff150`), not `master` or divergent feature branches.

Reasoning: The workloop designates `feat/p0-p8-consolidation` as the current integration baseline. `89ff150` is the verified latest commit. Divergent training branches (feat/p5-*, feat/p6-*, feat/p8-*, feat/system-one-*, feat/agentic-*) must not be blindly merged; useful implementations are selectively integrated.

Evidence: `git log origin/feat/p0-p8-consolidation -1` = `89ff150`; local CI green (449 tests, objective gate PASS_WITH_BOUNDARIES, bridge gates PASS).

## DL-002 — Stash unrelated working-tree changes

Decision: Stashed uncommitted test edits on `phase1-dataset-foundation` (`apps/api/tests/test_system_one_e2e.py`) before switching to the integration baseline, to avoid conflating workstreams.

Reasoning: Preserve existing verified capabilities; do not carry uncommitted work from a divergent branch into the integration baseline. The stash can be reapplied or reviewed separately.

## DL-003 — P9 MedGemma treated as EXTERNALLY_BLOCKED; no fallback inference

Decision: Do not fabricate MedGemma inference evidence. The live gate (`run_r7d_live_medgemma_gate.py`) returns `BLOCKED` (exit 2) when no Ollama/model is available, which CI tolerates. The gate enforces explicit non-latest model + SHA-256 digest, runtime identity verification before/after inference, and no fallback.

Reasoning: Workloop P9 acceptance requires real runtime evidence; mock responses and synthetic arithmetic are not substitutes. Without weights/compute, record `EXTERNALLY_BLOCKED` and continue P10+.

Evidence: `tests/test_p9_runtime_identity.py`, `scripts/run_r7d_live_medgemma_gate.py`, `docs/R7D_REAL_LOCAL_MEDGEMMA.md`.

## DL-004 — Persistent execution register established

Decision: Create `research/caio-execution/` with MASTER_PHASE_REGISTER.md, task-register.json, BLOCKER_REGISTER.md, DECISION_LOG.md, EVIDENCE_INDEX.md, ARCHITECTURE_MAP.md, RELEASE_READINESS.md.

Reasoning: Workloop section 11 requires a persistent execution register updated after each meaningful batch. Reuse equivalent existing documents where present.

Evidence: This directory.

## DL-005 — Baseline verified green before new work

Decision: Confirmed `89ff150` CI state locally: 449 tests pass, objective gate `PASS_WITH_BOUNDARIES`, all four bridge/WyshCare contract gates PASS, MedGemma gate `BLOCKED` (expected, externally blocked).

Reasoning: Workloop start requires verifying CI for `89ff150` before correcting regressions. No regressions found; baseline is green.

Evidence: Local pytest run; `scripts/run_objective_gate.py`; `scripts/run_bridge_contract_gate.py`, `run_wyshcare_emulator_lane.py`, `run_wyshcare_authorization_parity_gate.py`, `run_worldclass_synthetic_e2e.py`.

## DL-006 — P12 reliability infrastructure implemented (rate limiting, circuit breakers, concurrency)

Decision: Implemented `app/reliability.py` with per-tenant token-bucket rate limiting, fail-closed circuit breaker (closed/open/half-open), and in-flight concurrency limiter, wired into `create_app()` via `application.state.reliability` and exposed through `/v1/reliability/status`. Defaults are permissive (rate limiting disabled) so existing behavior is unchanged.

Reasoning: P12 (Reliability, scalability and MLOps) was `NOT_STARTED` with no external blocker, making it the highest-priority executable task. The smallest complete architectural change was a dependency-free reliability controller addressing rate limiting, circuit breakers, concurrency controls, and fail-closed failure recovery. 14 tests added; all 463 tests pass; flake8 clean; all regression gates (objective, bridge, emulator, auth parity, world-class E2E) remain green.

Evidence: `app/reliability.py`, `tests/test_reliability.py`, `app/main.py` (controller state + status endpoint). Full suite: 463 passed.

## Pending decisions

- Whether to apply the stashed `phase1-dataset-foundation` test edits (review separately; do not merge blindly).
- P9: obtain MedGemma weights + Ollama compute authorization to convert BLK-001 to executable.
- P10: obtain LIDC-IDRI ingestion authorization.
- P11: obtain WyshCare repo access for cross-repository verification.
