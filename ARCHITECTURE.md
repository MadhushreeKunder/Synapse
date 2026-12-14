# Synapse architecture

## System design

The application layer will own the sequence of operations. Each decision that
can be computed from validated inputs belongs in ordinary code. Models supply
proposed plans, changes, and reviews through typed boundaries.

| Component | Responsibility and handoff |
| --- | --- |
| Planner | Turn requirements into task specs with dependencies and explicit acceptance criteria. Validate the plan before scheduling it. |
| Scheduler | Admit tasks in dependency order, enforce concurrency, and record structured outcomes. |
| Router | Score eligible models using capabilities, complexity, estimated cost, and historical results. Record the choice and policy version. |
| Context manager | Select relevant, provenance-tagged inputs within a token budget. Reuse file and artifact references across tasks. |
| Worker | Use a selected provider and authorized tools to produce a candidate artifact and an execution record. |
| Verifier | Run required checks against the candidate and return a decision with evidence tied to that artifact. |
| Shared state | Persist task status, decisions, artifact references, history, and checkpoints using SQLite in a future milestone. |
| Provider adapters | Translate neutral requests, responses, capabilities, and token usage into and out of OpenAI, Anthropic, Gemini, or local model protocols. |
| Resource manager | Reserve and account for costs, tokens, execution time, concurrency, and retry budgets. |
| Recovery engine | Use recorded outcomes and remaining budgets to retry, escalate, replan, or restore from a checkpoint. |
| Tool registry | Authorize typed filesystem, Git, and test requests against an isolated workspace and an explicit permission policy. |
| Observability | Capture routing decisions, latency, token usage, estimated costs, outcomes, and verification evidence with redaction. |

The intended flow is planner → scheduler → router → worker → verifier. Context
and budgets constrain each attempt. The verifier reports its decision to the
application, which updates shared state and invokes recovery when appropriate.
Accepted prerequisites release downstream work.

## Foundation contracts

- `synapse.domain` owns immutable Pydantic task specifications, outcomes, and
  legal lifecycle transitions. It has no dependencies on other Synapse modules.
- `synapse.providers` owns the async `ModelProvider.generate(request)` protocol,
  provider-neutral records, and the scripted mock. The mock consumes one response
  per invocation in call order and records all requests, including exhausted calls.
- `synapse.scheduling` depends on the domain. Its
  `Scheduler.run(tasks, runner)` consumes an iterable of task specs and an async
  callable that accepts a spec and returns `Accepted` or `Failed`. The runner
  owns execution and the acceptance decision. Inputs such as prior artifacts can
  live in the caller's runner until an artifact store is introduced.
- `synapse.verification` depends on the domain. The caller registers named
  `RequiredCheck` functions and invokes `Verifier.verify(task, candidate)` from
  its runner. The verifier returns the runner outcome and a report containing
  the task ID, the SHA-256 of the candidate's UTF-8 bytes, and ordered check
  evidence. The scheduler's runner interface stays the same.

The initial report contains results keyed by task ID and an ordered transition
log. Sequence numbers are local to one run. When multiple completions are observed
together, the scheduler records them in plan order. Completion order across
separate batches still depends on execution timing.

Duplicate IDs, repeated dependencies, unknown dependencies, self-dependencies,
and cycles are rejected before any runner call. The scheduler uses
`graphlib.TopologicalSorter` to track settled predecessors and inspects their
outcomes before admitting successors. Once a task's predecessors settle, any
nonaccepted predecessor blocks it. A blocked task propagates that outcome along
its dependent paths. Ordinary runner exceptions become failed outcomes with
bounded single-line diagnostics. A runner that cancels itself becomes
`CANCELLED`. Cancelling the whole run cancels and waits for active runners,
then propagates cancellation to the caller.

The application layer will compose the scheduler and provider adapters. SDKs,
SQLite, and tool implementations belong at the edges. The architecture test
checks static import direction and bans direct vendor SDK imports from all
foundation modules.

## Task lifecycle

```mermaid
stateDiagram-v2
    [*] --> PLANNED
    PLANNED --> READY
    PLANNED --> BLOCKED
    READY --> RUNNING
    RUNNING --> VERIFYING
    RUNNING --> FAILED
    VERIFYING --> ACCEPTED
    VERIFYING --> FAILED
    RUNNING --> RETRY_PENDING
    RUNNING --> ESCALATED
    RUNNING --> REPLAN_PENDING
    VERIFYING --> RETRY_PENDING
    VERIFYING --> ESCALATED
    VERIFYING --> REPLAN_PENDING
    RETRY_PENDING --> READY
    ESCALATED --> READY
    ESCALATED --> REPLAN_PENDING
    REPLAN_PENDING --> PLANNED
    RETRY_PENDING --> FAILED
    ESCALATED --> FAILED
    REPLAN_PENDING --> FAILED
```

Every nonterminal state may transition to `CANCELLED`. The terminal states are
`ACCEPTED`, `FAILED`, `BLOCKED`, and `CANCELLED`. The scheduler records
`VERIFYING` immediately before `ACCEPTED` when the runner reports acceptance.
These events record the runner's decision, with both emitted at completion.
A runner's failure is recorded from `RUNNING` because the initial interface
cannot distinguish worker failure from verifier rejection.

In the recovery milestone, a retry requeues the same task for a new attempt
within its budget. An escalation changes model or capabilities before
requeueing. A replan submits a revised graph for validation and then schedules
its pending tasks. The affected task remains pending until a recovery decision
resolves it or the budget forces a terminal failure. Checkpoints will reference
completed attempts and accepted artifacts so restored work can validate them
before resuming.

## Verification and trust boundaries

The initial verifier runs a nonempty set of short, trusted, in-process checks
in configuration order. A check may report pass or fail and add a diagnostic.
An exception or invalid result records an error, and the remaining checks still
run. Acceptance requires every check to pass. The runner supplies the mapping
from task criteria to checks and owns the report's lifetime. Checks should
treat the candidate as text data.

Use independent tests, lint, strict typing, and architecture rules as baseline
gates. Map each feature's acceptance criteria to executable checks and use
statecharts for behavior involving sequences of events. Add runtime checks and
browser tests for applicable UI features. A model review can surface additional
concerns, but acceptance relies on evidence appropriate to the feature.

Treat repository content, model responses, patches, and tool output as untrusted
data. A worker's inputs cannot grant tool permissions. Before enabling generated
code execution, isolate workers from host files, credentials, and network
access, and constrain time and other resources. Apply and verify changes within
that environment before admitting them to shared state. Runner diagnostics and
artifact references are untrusted. Hosted integrations must redact configured
secrets before persisting or exporting telemetry.

For persistent correction, record recurring failure patterns and propose a
regression test or enforceable architectural rule. Human approval is required
before a proposal changes project policy or quality gates.

Design references include Lauren Tan's
[All Code Is Slop (Except Mine)](https://www.youtube.com/watch?v=O_zcc6Xl12g)
and [pstack](https://github.com/cursor/plugins/tree/main/pstack).
