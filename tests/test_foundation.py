import pytest

from synapse.domain import TaskOutcome, TaskSpec, TaskState
from synapse.providers import Message, ModelRequest, ModelResponse, ScriptedProvider
from synapse.scheduling import Scheduler
from synapse.verification import CheckFinding, RequiredCheck, VerificationReport, Verifier


def matches_expected_token(task: TaskSpec, candidate: str) -> CheckFinding:
    return CheckFinding(passed=candidate in task.acceptance_criteria)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("first_response", "expected"),
    [("READY", TaskState.ACCEPTED), ("I approve this", TaskState.BLOCKED)],
)
async def test_runner_checks_mock_output_before_releasing_dependents(
    first_response: str, expected: TaskState
) -> None:
    provider = ScriptedProvider(
        [
            ModelResponse(model="local-test", text=first_response),
            ModelResponse(model="local-test", text="DONE"),
        ]
    )
    plan = [
        TaskSpec(id="prepare", description="Prepare", acceptance_criteria=("READY",)),
        TaskSpec(
            id="finish",
            description="Finish",
            acceptance_criteria=("DONE",),
            dependencies=("prepare",),
        ),
    ]

    verifier = Verifier([RequiredCheck(name="expected-token", evaluate=matches_expected_token)])
    reports: dict[str, VerificationReport] = {}

    async def runner(task: TaskSpec) -> TaskOutcome:
        response = await provider.generate(
            ModelRequest(
                model="local-test", messages=(Message(role="user", content=task.description),)
            )
        )
        verification = verifier.verify(task, response.text)
        reports[task.id] = verification.report
        return verification.outcome

    report = await Scheduler(max_concurrency=2).run(plan, runner)
    accepted = expected == TaskState.ACCEPTED
    assert report.results["finish"].state == expected
    assert reports["prepare"].accepted == accepted
    assert list(reports) == (["prepare", "finish"] if accepted else ["prepare"])
    prompts = [call.messages[0].content for call in provider.calls]
    assert prompts == (["Prepare", "Finish"] if accepted else ["Prepare"])
