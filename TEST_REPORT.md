# EMBER v0.3.0 — verification status

- Prior v0.2.0 source had 22 passing backend tests and JavaScript syntax checks; this does not establish that the new runner works.
- New unit tests cover single-active-job enforcement, persistence, cancellation, restart interruption, fail-closed Docker checks, protocol gating, score aggregation and failure handling. Mocked grader outcomes are not benchmark results.
- The current development environment has no Docker daemon and cannot reach GitHub/model endpoints from its shell. A real model run, actual isolated grading and clean installation have not been validated.
- No measured model score is claimed. The first real run should use a small task limit on a dedicated Linux machine.
- Direct evaluation uses an externally managed model server; local GPU model loading and three agent benchmark adapters remain disabled. Docker and model server resource limits need independent validation.
