# Synapse

Synapse is a research project on adaptive, verification-driven LLM orchestration
for software development. It asks whether a stronger model can plan and
supervise work performed by smaller coding models while deterministic checks
preserve correctness and maintainability at lower inference cost.

The foundation provides typed task and provider contracts, a scripted offline
provider, and an asynchronous DAG scheduler. The scheduler limits concurrency,
requires accepted prerequisites, and lets independent branches finish after a
failure. The caller supplies the runner and makes acceptance decisions.

## Quick start

With Python 3.12 or newer installed:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m ruff check .
python -m mypy src tests
python -m pytest
git diff --check
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`. Installing
dependencies typically requires network access. The test suite and example run
without API credentials or paid service calls.

## Run a two-task plan

```python
import asyncio

from synapse.domain import Accepted, TaskOutcome, TaskSpec
from synapse.scheduling import Scheduler


async def run_task(task: TaskSpec) -> TaskOutcome:
    # Stand-in for a worker whose result passed the caller's quality gates.
    return Accepted(output=task.description)


plan = [
    TaskSpec(
        id="design",
        description="Define the parser interface",
        acceptance_criteria=("Document supported inputs",),
    ),
    TaskSpec(
        id="implement",
        description="Implement the parser",
        acceptance_criteria=("Pass the parser unit tests",),
        dependencies=("design",),
    ),
]
report = asyncio.run(Scheduler(max_concurrency=2).run(plan, run_task))
print(report.results["implement"].state.value)  # accepted
```

The [architecture](ARCHITECTURE.md) explains module boundaries and lifecycle
semantics. The [roadmap](ROADMAP.md) covers verification, sandboxed execution,
adaptive routing, and the comparative experiments. Synapse has no benchmark
results yet.
