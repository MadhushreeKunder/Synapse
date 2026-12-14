import asyncio

import pytest

from synapse.domain import Accepted, Failed, TaskOutcome, TaskSpec, TaskState
from synapse.scheduling import InvalidPlanError, Scheduler, ScheduleReport


def task(task_id: str, *dependencies: str) -> TaskSpec:
    return TaskSpec(
        id=task_id,
        description=f"Implement {task_id}",
        acceptance_criteria=("Pass independent tests",),
        dependencies=dependencies,
    )


@pytest.mark.asyncio
async def test_linear_dependencies_use_acceptance_order() -> None:
    called: list[str] = []

    async def runner(spec: TaskSpec) -> TaskOutcome:
        called.append(spec.id)
        return Accepted(output=f"{spec.id}.py")

    plan = [task("build", "design"), task("design"), task("docs", "build")]
    report = await Scheduler().run(iter(plan), runner)
    assert called == ["design", "build", "docs"]
    assert list(report.results) == ["build", "design", "docs"]
    assert report.results["docs"].output == "docs.py"
    assert [event.sequence for event in report.events] == list(range(1, 13))
    assert [(event.task_id, event.current) for event in report.events[:5]] == [
        ("design", TaskState.READY),
        ("design", TaskState.RUNNING),
        ("design", TaskState.VERIFYING),
        ("design", TaskState.ACCEPTED),
        ("build", TaskState.READY),
    ]
    assert ScheduleReport.model_validate_json(report.model_dump_json()) == report


@pytest.mark.asyncio
async def test_fan_out_runs_in_parallel_and_fan_in_waits_for_both() -> None:
    completed: set[str] = set()
    right_started = asyncio.Event()

    async def runner(spec: TaskSpec) -> TaskOutcome:
        assert set(spec.dependencies) <= completed
        if spec.id == "left":
            await right_started.wait()
        if spec.id == "right":
            right_started.set()
        completed.add(spec.id)
        return Accepted()

    plan = [
        task("root"),
        task("left", "root"),
        task("right", "root"),
        task("join", "left", "right"),
    ]
    async with asyncio.timeout(5):
        report = await Scheduler(max_concurrency=2).run(plan, runner)
    assert completed == {"root", "left", "right", "join"}
    assert all(result.state == TaskState.ACCEPTED for result in report.results.values())


@pytest.mark.asyncio
async def test_concurrency_limit_and_ready_order() -> None:
    called: list[str] = []
    running = peak = 0
    two_started = asyncio.Event()
    release = asyncio.Event()

    async def runner(spec: TaskSpec) -> TaskOutcome:
        nonlocal running, peak
        called.append(spec.id)
        running += 1
        peak = max(peak, running)
        if running == 2:
            two_started.set()
        await release.wait()
        running -= 1
        return Accepted()

    plan = [task(f"task-{n}") for n in range(5)]
    async with asyncio.timeout(5), asyncio.TaskGroup() as group:
        schedule = group.create_task(Scheduler(max_concurrency=2).run(plan, runner))
        await two_started.wait()
        assert called == ["task-0", "task-1"]
        release.set()
    assert peak == 2
    assert called == [spec.id for spec in plan]
    assert len(schedule.result().results) == 5


@pytest.mark.parametrize("limit", [0, -2, True])
def test_invalid_concurrency(limit: int) -> None:
    with pytest.raises(ValueError, match="positive integer"):
        Scheduler(max_concurrency=limit)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("plan", "message"),
    [
        ([task("unrelated"), task("a"), task("a")], "Duplicate task ID"),
        ([task("unrelated"), task("a", "b")], "Unknown dependency"),
        ([task("unrelated"), task("a", "a")], "depends on itself"),
        ([task("a"), task("b", "a", "a")], "duplicate dependencies"),
        ([task("unrelated"), task("a", "b"), task("b", "a")], "Dependency cycle"),
    ],
)
async def test_invalid_plan_invokes_no_runners(plan: list[TaskSpec], message: str) -> None:
    async def runner(spec: TaskSpec) -> TaskOutcome:
        pytest.fail(f"Runner called for invalid plan: {spec.id}")

    with pytest.raises(InvalidPlanError, match=message):
        await Scheduler(max_concurrency=2).run(plan, runner)


@pytest.mark.asyncio
async def test_empty_plan_produces_empty_report() -> None:
    async def runner(spec: TaskSpec) -> TaskOutcome:
        pytest.fail(f"Runner called for empty plan: {spec.id}")

    report = await Scheduler().run([], runner)
    assert report.results == {}
    assert report.events == ()


@pytest.mark.asyncio
async def test_failure_blocks_transitively_and_independent_branch_finishes() -> None:
    called: set[str] = set()

    async def runner(spec: TaskSpec) -> TaskOutcome:
        called.add(spec.id)
        if spec.id == "reject":
            return Failed(error="Independent test failed")
        if spec.id == "crash":
            raise RuntimeError("worker\n crashed")
        return Accepted()

    plan = [
        task("reject"),
        task("crash"),
        task("blocked", "reject", "crash", "independent"),
        task("transitive", "blocked"),
        task("independent"),
        task("independent-child", "independent"),
    ]
    report = await Scheduler(max_concurrency=2).run(plan, runner)
    assert called == {"reject", "crash", "independent", "independent-child"}
    assert report.results["reject"].state == TaskState.FAILED
    assert report.results["reject"].error == "Independent test failed"
    assert report.results["crash"].state == TaskState.FAILED
    assert report.results["crash"].error == "RuntimeError: worker crashed"
    assert report.results["blocked"].state == TaskState.BLOCKED
    assert report.results["blocked"].blocked_by == ("reject", "crash")
    assert report.results["transitive"].state == TaskState.BLOCKED
    assert report.results["transitive"].blocked_by == ("blocked",)
    assert report.results["independent-child"].state == TaskState.ACCEPTED
    assert [event.current for event in report.events if event.task_id == "blocked"] == [
        TaskState.BLOCKED
    ]


@pytest.mark.asyncio
async def test_runner_cancellation_blocks_dependents() -> None:
    async def runner(spec: TaskSpec) -> TaskOutcome:
        if spec.id == "cancel":
            raise asyncio.CancelledError
        return Accepted()

    plan = [task("cancel"), task("blocked", "cancel"), task("independent")]
    report = await Scheduler(max_concurrency=2).run(plan, runner)
    assert report.results["cancel"].state == TaskState.CANCELLED
    assert report.results["blocked"].state == TaskState.BLOCKED
    assert report.results["independent"].state == TaskState.ACCEPTED


@pytest.mark.asyncio
async def test_run_cancellation_waits_for_running_tasks_to_clean_up() -> None:
    started = asyncio.Event()
    cleaned_up = asyncio.Event()
    called: list[str] = []

    async def runner(spec: TaskSpec) -> TaskOutcome:
        called.append(spec.id)
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0)
            cleaned_up.set()
        return Accepted()

    async with asyncio.timeout(5):
        schedule = asyncio.create_task(Scheduler().run([task("running"), task("queued")], runner))
        await started.wait()
        schedule.cancel()
        with pytest.raises(asyncio.CancelledError):
            await schedule
    assert cleaned_up.is_set()
    assert called == ["running"]
