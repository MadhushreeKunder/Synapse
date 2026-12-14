"""Validate a DAG and execute it with bounded concurrency."""

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Iterable
from graphlib import CycleError, TopologicalSorter
from typing import Literal

from pydantic import BaseModel, ConfigDict

from synapse.domain import Accepted, Failed, TaskOutcome, TaskSpec, TaskState, TransitionEvent

type Runner = Callable[[TaskSpec], Awaitable[TaskOutcome]]
type TerminalState = Literal[
    TaskState.ACCEPTED, TaskState.FAILED, TaskState.BLOCKED, TaskState.CANCELLED
]


class InvalidPlanError(ValueError):
    """The submitted tasks do not form a valid DAG."""


class TaskResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    state: TerminalState
    output: str | None = None
    error: str | None = None
    blocked_by: tuple[str, ...] = ()


class ScheduleReport(BaseModel):
    results: dict[str, TaskResult]
    events: tuple[TransitionEvent, ...]


def _prepare(tasks: Iterable[TaskSpec]) -> tuple[dict[str, TaskSpec], TopologicalSorter[str]]:
    specs: dict[str, TaskSpec] = {}
    for task in tasks:
        if task.id in specs:
            raise InvalidPlanError(f"Duplicate task ID: {task.id!r}")
        specs[task.id] = task

    graph: TopologicalSorter[str] = TopologicalSorter()
    for task in specs.values():
        if task.id in task.dependencies:
            raise InvalidPlanError(f"Task {task.id!r} depends on itself")
        if len(task.dependencies) != len(set(task.dependencies)):
            raise InvalidPlanError(f"Task {task.id!r} has duplicate dependencies")
        for dependency in task.dependencies:
            if dependency not in specs:
                raise InvalidPlanError(f"Unknown dependency {dependency!r} for task {task.id!r}")
        graph.add(task.id, *task.dependencies)
    try:
        graph.prepare()
    except CycleError as exc:
        cycle = " -> ".join(exc.args[1])
        raise InvalidPlanError(f"Dependency cycle: {cycle}") from exc
    return specs, graph


async def _invoke(runner: Runner, spec: TaskSpec) -> TaskOutcome:
    try:
        outcome = await runner(spec)
        if not isinstance(outcome, (Accepted, Failed)):
            raise TypeError("Runner must return Accepted or Failed")
    except Exception as exc:
        message = " ".join(str(exc).split())[:500]
        return Failed(error=f"{type(exc).__name__}: {message}" if message else type(exc).__name__)
    return outcome


class Scheduler:
    """Run each task at most once, releasing only accepted dependencies."""

    def __init__(self, *, max_concurrency: int = 1) -> None:
        if isinstance(max_concurrency, bool) or not isinstance(max_concurrency, int):
            raise ValueError("max_concurrency must be a positive integer")
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be a positive integer")
        self._max_concurrency = max_concurrency

    async def run(self, tasks: Iterable[TaskSpec], runner: Runner) -> ScheduleReport:
        specs, graph = _prepare(tasks)
        positions = {task_id: index for index, task_id in enumerate(specs)}
        states = dict.fromkeys(specs, TaskState.PLANNED)
        ready: deque[str] = deque()
        active: dict[asyncio.Task[TaskOutcome], str] = {}
        results: dict[str, TaskResult] = {}
        events: list[TransitionEvent] = []

        def transition(task_id: str, state: TaskState) -> None:
            events.append(
                TransitionEvent(
                    sequence=len(events) + 1,
                    task_id=task_id,
                    previous=states[task_id],
                    current=state,
                )
            )
            states[task_id] = state

        def settle(task_id: str, result: TaskResult) -> None:
            transition(task_id, result.state)
            results[task_id] = result
            graph.done(task_id)

        def admit_ready_tasks() -> None:
            # graphlib releases successors of all settled tasks, including blocked ones.
            # Drain newly blocked chains even when no worker completion is pending.
            while batch := graph.get_ready():
                for task_id in sorted(batch, key=positions.__getitem__):
                    blockers = tuple(
                        dep
                        for dep in specs[task_id].dependencies
                        if results[dep].state != TaskState.ACCEPTED
                    )
                    if blockers:
                        settle(task_id, TaskResult(state=TaskState.BLOCKED, blocked_by=blockers))
                    else:
                        transition(task_id, TaskState.READY)
                        ready.append(task_id)

        async with asyncio.TaskGroup() as workers:
            while graph.is_active():
                admit_ready_tasks()
                while ready and len(active) < self._max_concurrency:
                    task_id = ready.popleft()
                    transition(task_id, TaskState.RUNNING)
                    active[workers.create_task(_invoke(runner, specs[task_id]))] = task_id
                if not active:
                    break  # All remaining nodes were blocked during admission.

                completed, _ = await asyncio.wait(active, return_when=asyncio.FIRST_COMPLETED)
                for future in sorted(completed, key=lambda item: positions[active[item]]):
                    task_id = active.pop(future)
                    if future.cancelled():
                        result = TaskResult(state=TaskState.CANCELLED)
                    else:
                        outcome = future.result()
                        if isinstance(outcome, Accepted):
                            # The runner reports acceptance after its own checks finish.
                            transition(task_id, TaskState.VERIFYING)
                            result = TaskResult(state=TaskState.ACCEPTED, output=outcome.output)
                        else:
                            result = TaskResult(state=TaskState.FAILED, error=outcome.error)
                    settle(task_id, result)

        return ScheduleReport(
            results={task_id: results[task_id] for task_id in specs},
            events=tuple(events),
        )
