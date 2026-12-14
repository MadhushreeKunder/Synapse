import pytest

from synapse.domain import Accepted, Failed, TaskOutcome, TaskSpec, TaskState
from synapse.providers import Message, ModelRequest, ModelResponse, ScriptedProvider
from synapse.scheduling import Scheduler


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

    async def runner(task: TaskSpec) -> TaskOutcome:
        response = await provider.generate(
            ModelRequest(
                model="local-test", messages=(Message(role="user", content=task.description),)
            )
        )
        if response.text not in task.acceptance_criteria:
            return Failed(error="Output did not match the expected token")
        return Accepted(output=response.text)

    report = await Scheduler(max_concurrency=2).run(plan, runner)
    assert report.results["finish"].state == expected
    prompts = [call.messages[0].content for call in provider.calls]
    assert prompts == (["Prepare", "Finish"] if expected == TaskState.ACCEPTED else ["Prepare"])
