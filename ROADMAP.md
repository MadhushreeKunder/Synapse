# Synapse roadmap

1. **Foundation.** Establish typed contracts, lifecycle rules, offline provider
   mocks, DAG scheduling, and repeatable quality checks.
2. **Execution pipeline.** Connect planner, static routing, context selection,
   and artifact-producing workers. Begin with mock and read-only workflows.
3. **Sandbox and verification.** Introduce scoped Docker execution before
   running generated code. Tie independent tests, feature mappings, statechart
   checks, and applicable browser tests to candidate artifacts. Add human
   approval for persistent corrections. The text verifier now returns evidence
   for required in-process checks. Persisted evidence and sandboxed checks
   follow in later increments.
4. **Persistence and recovery.** Store runs, attempts, architectural decisions,
   and artifact references in SQLite. Add checkpoint recovery, retries,
   escalation, and revalidation of replanned work.
5. **Adaptive routing and observability.** Add real provider adapters and
   model selection informed by capabilities, cost, and measured performance.
   Start collecting trace, usage, and verification data as each component lands.
6. **Evaluation.** Run comparable software tasks across the configurations below.

## Evaluation design

Compare a single powerful model, a single smaller model, static hierarchical
orchestration, adaptive hierarchical orchestration, and adaptive orchestration
with deterministic verification and persistent correction.

Use the same starting repositories, task specifications, and held-out tests
for each configuration. Record model versions, run budgets, routing policy,
and environment. Repeat runs where feasible and keep correction development
separate from held-out evaluation. Report task success, independent test pass
rate, inference cost, token usage, latency, retries, escalations, and
architectural violations. Publish measured outcomes and limitations when
results are available.
